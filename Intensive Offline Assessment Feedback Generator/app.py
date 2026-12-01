"""
Streamlit UI — Campus / Batch|Month / Week → HTML feedback reports (+ optional API keys).

Run:
  python -m streamlit run app.py
"""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _apply_streamlit_secrets() -> None:
    """Map Streamlit Cloud / local secrets.toml into env vars (never overwrite set values)."""
    try:
        secrets = st.secrets
    except Exception:  # noqa: BLE001
        return

    for key in (
        "BQ_PROJECT_ID",
        "BQ_DATASET_ID",
        "BQ_TABLE_ID",
        "BQ_KEY_PATH",
        "BQ_SERVICE_ACCOUNT_JSON",
        "DATA_SOURCE",
    ):
        if key in secrets and not os.environ.get(key):
            os.environ[key] = str(secrets[key]).strip()

    if "BQ_SERVICE_ACCOUNT_JSON" not in os.environ and "gcp_service_account" in secrets:
        import json

        os.environ["BQ_SERVICE_ACCOUNT_JSON"] = json.dumps(dict(secrets["gcp_service_account"]))

    if not os.environ.get("BQ_PROJECT_ID") and "gcp_service_account" in secrets:
        project = dict(secrets["gcp_service_account"]).get("project_id")
        if project:
            os.environ["BQ_PROJECT_ID"] = str(project)


_apply_streamlit_secrets()

from week_feedback_service import (  # noqa: E402
    CAMPUS_KUKATPALLY,
    CAMPUS_MADHAPUR,
    apply_llm_settings,
    build_tag_pattern,
    find_matching_tags,
    generate_feedback_rows,
    get_cached_feedback,
    list_cached_feedbacks,
    readable_feedback_label,
    save_cached_feedback,
)

PROVIDERS = {
    "cursor": {
        "label": "Cursor",
        "key_label": "Cursor API key",
        "supports_key2": False,
        "default_model": "composer-2.5",
    },
    "claude": {
        "label": "Claude",
        "key_label": "Anthropic (Claude) API key",
        "supports_key2": False,
        "default_model": "claude-sonnet-4-5",
    },
    "openrouter": {
        "label": "OpenRouter",
        "key_label": "OpenRouter API key",
        "supports_key2": False,
        "default_model": "anthropic/claude-sonnet-4",
    },
    "groq": {
        "label": "Groq",
        "key_label": "Groq API key",
        "supports_key2": True,
        "default_model": "openai/gpt-oss-120b",
    },
}


def _html_count(rows: list[dict]) -> int:
    return sum(1 for r in rows if (r.get("html_report_path") or "").strip())


st.set_page_config(
    page_title="Intensive Offline Feedback",
    page_icon="📄",
    layout="centered",
)

st.title("Intensive Offline Feedback")

# --- LLM settings (so other teams can plug their own keys) ---
with st.expander("LLM API settings (required for new generates)", expanded=True):
    st.markdown(
        "You can use **Cursor**, **Claude**, **OpenRouter**, or **Groq** to create feedbacks. "
        "Choose a provider below and enter its API key."
    )
    provider = st.selectbox(
        "Provider",
        options=list(PROVIDERS.keys()),
        format_func=lambda k: PROVIDERS[k]["label"],
        index=0,
        key="llm_provider",
    )
    meta = PROVIDERS[provider]
    api_key = st.text_input(
        meta["key_label"],
        value="",
        type="password",
        help="Enter your paid API key here. Not saved to the repo.",
        key=f"api_key_{provider}",
    )
    api_key_2 = ""
    if meta["supports_key2"]:
        api_key_2 = st.text_input(
            "Groq API key #2 (optional failover)",
            value="",
            type="password",
            key="api_key_groq_2",
        )
    model = st.text_input("Model (optional)", value=meta["default_model"])

with st.sidebar:
    st.header("Saved weeks")
    cached_list = list_cached_feedbacks()
    if not cached_list:
        st.write("No saved feedbacks yet.")
    else:
        for item in cached_list:
            tag = item["specific_tag"]
            label = item.get("display_name") or readable_feedback_label(
                tag, item.get("campus") or ""
            )
            st.markdown(f"**{label}**")
            st.caption(
                f"{item.get('student_count', 0)} students · {item.get('generated_at') or ''}"
            )
            if st.button("Load HTML zip", key=f"load_{tag}"):
                cached = get_cached_feedback(tag)
                if cached and cached.get("zip_bytes"):
                    st.session_state["result_rows"] = cached["preview_rows"]
                    st.session_state["zip_bytes"] = cached["zip_bytes"]
                    st.session_state["zip_name"] = cached["zip_name"]
                    st.session_state["from_cache"] = True
                    st.session_state["active_tag"] = label
                    st.success("Loaded saved HTML reports.")
                elif cached:
                    st.warning("Cache exists but no HTML files were found. Regenerate.")
                else:
                    st.error("Cache missing.")

campus = st.selectbox(
    "Campus",
    [CAMPUS_MADHAPUR, CAMPUS_KUKATPALLY],
    index=0,
    key="campus_select",
)

with st.form("week_form"):
    c1, c2, c3 = st.columns(3)
    with c1:
        if campus == CAMPUS_KUKATPALLY:
            batch = st.text_input(
                "Month",
                value="M2",
                help="Kukatpally month code, e.g. M2 or A1 (maps to …_M2_W4 tags)",
            )
        else:
            batch = st.text_input(
                "Batch",
                value="22",
                help="Madhapur batch, e.g. 22 or B22",
            )
    with c2:
        week = st.text_input("Week", value="15", help="e.g. 15 or W15")
    with c3:
        kind = st.selectbox("Assessment type", ["MAIN", "MOCK", "ALL"], index=0)

    limit = st.number_input(
        "Limit students on new generate (0 = all)",
        min_value=0,
        value=0,
        step=1,
    )
    submitted = st.form_submit_button("Find matching assessments", type="primary")

if submitted:
    try:
        fragment = build_tag_pattern(batch, week, campus)
        matches = find_matching_tags(batch, week, kind, campus)
        st.session_state["campus"] = campus
        st.session_state["fragment"] = fragment
        st.session_state["matches"] = matches
        st.session_state["limit"] = None if limit == 0 else int(limit)
        st.session_state["llm_cfg"] = {
            "provider": provider,
            "api_key": api_key,
            "api_key_2": api_key_2,
            "model": model,
        }
        st.session_state.pop("from_cache", None)
    except Exception as exc:  # noqa: BLE001
        st.error(str(exc))
        st.stop()

matches = st.session_state.get("matches")
if matches is not None:
    fragment = st.session_state.get("fragment", "")
    campus_label = st.session_state.get("campus", "")
    st.subheader(f"{campus_label} matches for `{fragment}`")
    if not matches:
        st.warning("No assessments found for that campus/batch-or-month/week.")
    else:
        campus_for_label = str(st.session_state.get("campus") or "")
        tag_options: list[str] = []
        label_by_tag: dict[str, str] = {}
        for m in matches:
            tag = str(m.get("specific_tag") or "")
            nice = readable_feedback_label(tag, campus_for_label)
            tag_options.append(tag)
            label_by_tag[tag] = nice
            cached = get_cached_feedback(tag)
            if cached and cached.get("html_count"):
                cache_note = (
                    f" · saved {cached['generated_at']} "
                    f"({cached['student_count']} students, {cached['html_count']} HTML)"
                )
            elif cached:
                cache_note = f" · saved {cached['generated_at']} (no HTML yet)"
            else:
                cache_note = " · not saved yet"
            st.write(
                f"**{nice}** — {m.get('assessment_title') or '—'} "
                f"({int(m.get('users') or 0)} students)"
                f"{cache_note}"
            )

        selected = st.selectbox(
            "Select assessment",
            tag_options,
            format_func=lambda t: label_by_tag.get(t, t),
            key="selected_tag",
        )
        cached = get_cached_feedback(selected)

        if cached and cached.get("zip_bytes"):
            st.success(
                f"Saved HTML reports found ({cached.get('html_count', 0)} files, "
                f"{cached['generated_at']}). Download without regenerating."
            )
            st.session_state["result_rows"] = cached["preview_rows"]
            st.session_state["zip_bytes"] = cached["zip_bytes"]
            st.session_state["zip_name"] = cached["zip_name"]
            st.session_state["from_cache"] = True
            st.session_state["active_tag"] = selected

        gen_label = "Regenerate HTML reports" if cached else "Generate HTML reports"
        do_generate = st.button(gen_label, type="primary" if not cached else "secondary")
        st.caption("Writes one HTML file per student under feedback_cache/ (no Google Drive).")

        if do_generate:
            cfg = st.session_state.get("llm_cfg") or {
                "provider": provider,
                "api_key": api_key,
                "api_key_2": api_key_2,
                "model": model,
            }
            if not (cfg.get("api_key") or "").strip():
                st.error("Enter your API key in LLM API settings before generating.")
                st.stop()

            apply_llm_settings(
                provider=cfg["provider"],
                api_key=cfg["api_key"],
                api_key_2=cfg.get("api_key_2") or "",
                model=cfg.get("model") or "",
            )

            progress = st.progress(0.0, text="Starting…")
            status = st.empty()

            def on_progress(i: int, total: int, user_id: str) -> None:
                progress.progress(i / max(total, 1), text=f"Student {i}/{total}")
                status.caption(f"Writing HTML for `{user_id}`")

            try:
                rows = generate_feedback_rows(
                    selected,
                    create_html=True,
                    limit=st.session_state.get("limit"),
                    progress_cb=on_progress,
                )
                saved = save_cached_feedback(
                    selected,
                    rows,
                    create_html=True,
                    campus=str(st.session_state.get("campus") or ""),
                )
                st.session_state["result_rows"] = saved["preview_rows"]
                st.session_state["zip_bytes"] = saved.get("zip_bytes")
                st.session_state["zip_name"] = saved.get("zip_name")
                st.session_state["from_cache"] = False
                st.session_state["active_tag"] = selected
                progress.progress(1.0, text="Done")
                status.success(
                    f"Created {saved.get('html_count', 0)} HTML report(s) for "
                    f"{len(rows)} student(s). Download the zip below."
                )
            except Exception as exc:  # noqa: BLE001
                st.exception(exc)

if st.session_state.get("zip_bytes"):
    st.divider()
    source = "saved" if st.session_state.get("from_cache") else "just generated"
    rows = st.session_state.get("result_rows") or []
    st.subheader(f"HTML reports ({source}) — {_html_count(rows)} file(s)")
    st.download_button(
        label="Download HTML reports (ZIP)",
        data=st.session_state["zip_bytes"],
        file_name=st.session_state.get("zip_name") or "Feedback_HTML.zip",
        mime="application/zip",
        type="primary",
    )
    st.caption("Unzip and open any .html file in a browser. Nothing is uploaded to Google Drive.")
    st.dataframe(
        [
            {
                "user_id": r.get("user_id"),
                "user_name": r.get("user_name"),
                "overall_score": r.get("overall_score"),
                "overall_max": r.get("overall_max"),
                "html_report_path": r.get("html_report_path"),
            }
            for r in rows[:50]
        ],
        use_container_width=True,
    )
