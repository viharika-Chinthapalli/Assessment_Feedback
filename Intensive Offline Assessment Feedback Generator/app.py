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
        # Newer Streamlit raises StreamlitSecretNotFoundError on __contains__/get
        # when no secrets.toml exists — keep the whole block guarded.
        for key in (
            "BQ_PROJECT_ID",
            "BQ_DATASET_ID",
            "BQ_TABLE_ID",
            "BQ_KEY_PATH",
            "BQ_SERVICE_ACCOUNT_JSON",
            "DATA_SOURCE",
            "APP_PUBLIC_URL",
        ):
            if key in secrets and not os.environ.get(key):
                os.environ[key] = str(secrets[key]).strip()

        if "BQ_SERVICE_ACCOUNT_JSON" not in os.environ and "gcp_service_account" in secrets:
            import json

            os.environ["BQ_SERVICE_ACCOUNT_JSON"] = json.dumps(
                dict(secrets["gcp_service_account"])
            )

        if not os.environ.get("BQ_PROJECT_ID") and "gcp_service_account" in secrets:
            project = dict(secrets["gcp_service_account"]).get("project_id")
            if project:
                os.environ["BQ_PROJECT_ID"] = str(project)
    except Exception:  # noqa: BLE001
        return


_apply_streamlit_secrets()

from week_feedback_service import (  # noqa: E402
    CAMPUS_KUKATPALLY,
    CAMPUS_MADHAPUR,
    apply_llm_settings,
    build_tag_pattern,
    delete_all_cached_feedbacks,
    delete_cached_feedback,
    find_matching_tags,
    generate_feedback_rows,
    get_cached_feedback,
    list_cached_feedbacks,
    load_report_html_by_uuid,
    public_report_url,
    readable_feedback_label,
    save_cached_feedback,
    zip_html_reports_from_rows,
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
    return sum(
        1
        for r in rows
        if (r.get("feedback_uuid") or r.get("html_report_path") or "").strip()
    )


def _app_base_url() -> str:
    """Auto base for UUID links: APP_PUBLIC_URL secret/env, else request host, else localhost."""
    env = (os.environ.get("APP_PUBLIC_URL") or "").strip().rstrip("/")
    if env:
        return env
    try:
        headers = getattr(st, "context", None)
        if headers is not None:
            h = headers.headers
            origin = (h.get("origin") or "").strip().rstrip("/")
            if origin.startswith("http"):
                return origin
            host = (h.get("x-forwarded-host") or h.get("host") or "").strip()
            if host:
                proto = (h.get("x-forwarded-proto") or "https").split(",")[0].strip()
                if host.startswith("localhost") or host.startswith("127.0.0.1"):
                    proto = "http"
                return f"{proto}://{host}".rstrip("/")
    except Exception:  # noqa: BLE001
        pass
    return "http://localhost:8501"


st.set_page_config(
    page_title="Intensive Offline Feedback",
    page_icon="📄",
    layout="centered",
)

# Public student route: /?r=<uuid> → HTML feedback page only
_report_id = (st.query_params.get("r") or "").strip()
if _report_id:
    _html = load_report_html_by_uuid(_report_id)
    if _html:
        import streamlit.components.v1 as components

        components.html(_html, height=1100, scrolling=True)
        st.caption(f"Report id: `{_report_id}`")
        st.stop()
    st.error("Feedback page not found for this link. Ask your mentor to regenerate reports.")
    st.stop()

st.title("Intensive Offline Feedback")
st.caption(
    "Each student gets an HTML feedback page via a UUID link (`?r=<uuid>`)."
)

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
            pending_key = f"pending_delete_{tag}"
            c_load, c_del = st.columns(2)
            with c_load:
                if st.button("Load", key=f"load_{tag}"):
                    cached = get_cached_feedback(tag)
                    if cached and cached.get("preview_rows"):
                        st.session_state["result_rows"] = cached["preview_rows"]
                        st.session_state["zip_bytes"] = cached.get("zip_bytes")
                        st.session_state["zip_name"] = cached.get("zip_name")
                        st.session_state["from_cache"] = True
                        st.session_state["active_tag"] = label
                        st.success("Loaded saved reports.")
                    elif cached:
                        st.warning("Cache exists but no reports found. Regenerate.")
                    else:
                        st.error("Cache missing.")
            with c_del:
                if st.button("Delete", key=f"del_{tag}"):
                    st.session_state[pending_key] = True
            if st.session_state.get(pending_key):
                st.warning(f"Delete saved feedback for **{label}**?")
                yc, nc = st.columns(2)
                with yc:
                    if st.button("Yes, delete", key=f"confirm_del_{tag}"):
                        if delete_cached_feedback(tag):
                            if st.session_state.get("active_tag") == label:
                                st.session_state.pop("result_rows", None)
                                st.session_state.pop("zip_bytes", None)
                                st.session_state.pop("zip_name", None)
                                st.session_state.pop("from_cache", None)
                                st.session_state.pop("active_tag", None)
                            st.session_state.pop(pending_key, None)
                            st.success(f"Deleted: {label}")
                            st.rerun()
                        else:
                            st.error("Could not delete this cache.")
                with nc:
                    if st.button("Cancel", key=f"cancel_del_{tag}"):
                        st.session_state.pop(pending_key, None)
                        st.rerun()
        st.divider()
        if st.button("Delete all saved weeks", key="delete_all_weeks"):
            st.session_state["pending_delete_all"] = True
        if st.session_state.get("pending_delete_all"):
            st.warning("Delete ALL saved week feedbacks?")
            ya, na = st.columns(2)
            with ya:
                if st.button("Yes, delete all", key="confirm_delete_all_weeks"):
                    n = delete_all_cached_feedbacks()
                    st.session_state.pop("result_rows", None)
                    st.session_state.pop("zip_bytes", None)
                    st.session_state.pop("zip_name", None)
                    st.session_state.pop("from_cache", None)
                    st.session_state.pop("active_tag", None)
                    st.session_state.pop("pending_delete_all", None)
                    st.success(f"Deleted {n} saved week(s).")
                    st.rerun()
            with na:
                if st.button("Cancel", key="cancel_delete_all_weeks"):
                    st.session_state.pop("pending_delete_all", None)
                    st.rerun()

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

        if cached and cached.get("preview_rows"):
            st.success(
                f"Saved reports found ({cached.get('html_count', 0)} HTML pages, "
                f"{cached['generated_at']}). Open links below without regenerating."
            )
            st.session_state["result_rows"] = cached["preview_rows"]
            st.session_state["zip_bytes"] = cached.get("zip_bytes")
            st.session_state["zip_name"] = cached.get("zip_name")
            st.session_state["from_cache"] = True
            st.session_state["active_tag"] = selected

        gen_label = "Regenerate feedbacks" if cached else "Generate feedbacks"
        do_generate = st.button(gen_label, type="primary" if not cached else "secondary")
        st.caption("Creates one HTML page per student (UUID route).")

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
            base = _app_base_url()

            def on_progress(i: int, total: int, user_id: str) -> None:
                progress.progress(i / max(total, 1), text=f"Student {i}/{total}")
                status.caption(f"Writing HTML for `{user_id}`")

            try:
                rows = generate_feedback_rows(
                    selected,
                    create_html=True,
                    limit=st.session_state.get("limit"),
                    progress_cb=on_progress,
                    base_url=base,
                )
                saved = save_cached_feedback(
                    selected,
                    rows,
                    create_html=True,
                    campus=str(st.session_state.get("campus") or ""),
                    base_url=base,
                )
                st.session_state["result_rows"] = saved["preview_rows"]
                st.session_state["zip_bytes"] = saved.get("zip_bytes")
                st.session_state["zip_name"] = saved.get("zip_name")
                st.session_state["from_cache"] = False
                st.session_state["active_tag"] = selected
                progress.progress(1.0, text="Done")
                status.success(
                    f"Created {saved.get('html_count', 0)} HTML page(s)."
                )
            except Exception as exc:  # noqa: BLE001
                st.exception(exc)

rows = st.session_state.get("result_rows") or []
if rows:
    st.divider()
    source = "saved" if st.session_state.get("from_cache") else "just generated"
    st.subheader(f"Student feedbacks ({source}) — {_html_count(rows)} page(s)")

    base = _app_base_url()
    link_rows = []
    for r in rows:
        uid = (r.get("feedback_uuid") or "").strip()
        url = (r.get("feedback_url") or "").strip()
        if not url and uid:
            url = public_report_url(uid, base)
        link_rows.append(
            {
                "user_name": r.get("user_name"),
                "user_id": r.get("user_id"),
                "overall_score": r.get("overall_score"),
                "overall_max": r.get("overall_max"),
                "feedback_uuid": uid,
                "html_link": url,
            }
        )
    st.dataframe(link_rows, use_container_width=True)

    sample_zip = zip_html_reports_from_rows(rows, limit=2)
    if sample_zip:
        st.download_button(
            label="Download first 2 HTML feedbacks (ZIP)",
            data=sample_zip,
            file_name="Feedback_HTML_first_2.zip",
            mime="application/zip",
            help="Downloads only the first 2 student HTML pages for a quick check.",
        )
