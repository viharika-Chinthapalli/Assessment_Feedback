"""
Streamlit UI — Academy Offline competency tag search → HTML feedback reports.

Run from this folder:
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
    """Map Streamlit secrets into env. No-op when secrets.toml is absent (local .env)."""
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
            # LLM keys are entered in the UI (not loaded from secrets into env).
            "LLM_PROVIDER",
            "CURSOR_MODEL",
            "OPENAI_MODEL",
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
    apply_llm_settings,
    delete_all_cached_feedbacks,
    delete_cached_feedback,
    find_matching_tags,
    generate_feedback_rows,
    get_cached_feedback,
    list_cached_feedbacks,
    list_competency_skills,
    list_distinct_assessment_titles,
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


def _cursor_sdk_available() -> bool:
    try:
        import cursor_sdk  # noqa: F401

        return True
    except ImportError:
        return False


def _provider_options() -> list[str]:
    # Always list Cursor; Cloud installs cursor-sdk via root requirements.txt.
    return list(PROVIDERS.keys())


def _default_provider_index(options: list[str]) -> int:
    preferred = (os.environ.get("LLM_PROVIDER") or "cursor").strip().lower()
    if preferred in options:
        return options.index(preferred)
    return 0


def _html_count(rows: list[dict]) -> int:
    return sum(
        1
        for r in rows
        if (r.get("feedback_uuid") or r.get("html_report_path") or "").strip()
    )


def _app_base_url() -> str:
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
    page_title="Academy Offline Assessment Feedback",
    page_icon="📄",
    layout="centered",
)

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

st.title("Academy Offline Assessment Feedback")

with st.expander("LLM API settings (required for new generates)", expanded=True):
    provider_options = _provider_options()
    st.markdown(
        "Use **Cursor**, **Claude**, **OpenRouter**, or **Groq** to generate narrative feedback."
    )
    if not _cursor_sdk_available():
        st.caption(
            "cursor-sdk is not installed in this environment yet — pick Claude/OpenRouter/Groq "
            "or wait for Cloud to finish installing dependencies."
        )
    provider = st.selectbox(
        "Provider",
        options=provider_options,
        format_func=lambda k: PROVIDERS[k]["label"],
        index=_default_provider_index(provider_options),
        key="llm_provider",
    )
    meta = PROVIDERS[provider]
    api_key = st.text_input(
        meta["key_label"],
        value="",
        type="password",
        help="Paste your key each session. Not saved to the repo.",
        key=f"api_key_paste_{provider}",
    )
    api_key_2 = ""
    if meta["supports_key2"]:
        api_key_2 = st.text_input(
            "Groq API key #2 (optional failover)",
            value="",
            type="password",
            key="api_key_paste_groq_2",
        )
    model = st.text_input("Model (optional)", value=meta["default_model"])

with st.sidebar:
    st.header("Saved tags")
    cached_list = list_cached_feedbacks()
    if not cached_list:
        st.write("No saved feedbacks yet.")
    else:
        for item in cached_list:
            tag = item["specific_tag"]
            label = item.get("display_name") or readable_feedback_label(tag)
            st.markdown(f"**{label}**")
            st.caption(
                f"{item.get('student_count', 0)} students · {item.get('generated_at') or ''}"
            )
            title_key = (item.get("assessment_title") or "").strip()
            cache_key = (item.get("cache_key") or "").strip()
            id_suffix = (cache_key or f"{tag}_{title_key}")[:60]
            pending_key = f"pending_delete_{id_suffix}"
            c_load, c_del = st.columns(2)
            with c_load:
                if st.button("Load", key=f"load_{id_suffix}"):
                    cached = get_cached_feedback(
                        tag, assessment_title=title_key or None
                    )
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
                if st.button("Delete", key=f"del_{id_suffix}"):
                    st.session_state[pending_key] = True
            if st.session_state.get(pending_key):
                st.warning(f"Delete saved feedback for **{label}**?")
                yc, nc = st.columns(2)
                with yc:
                    if st.button("Yes, delete", key=f"confirm_del_{id_suffix}"):
                        ok = delete_cached_feedback(
                            tag,
                            assessment_title=title_key or None,
                            cache_key=cache_key or None,
                        )
                        if ok:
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
                    if st.button("Cancel", key=f"cancel_del_{id_suffix}"):
                        st.session_state.pop(pending_key, None)
                        st.rerun()
        st.divider()
        if st.button("Delete all saved tags", key="delete_all_tags"):
            st.session_state["pending_delete_all"] = True
        if st.session_state.get("pending_delete_all"):
            st.warning("Delete ALL saved feedbacks?")
            ya, na = st.columns(2)
            with ya:
                if st.button("Yes, delete all", key="confirm_delete_all_tags"):
                    n = delete_all_cached_feedbacks()
                    st.session_state.pop("result_rows", None)
                    st.session_state.pop("zip_bytes", None)
                    st.session_state.pop("zip_name", None)
                    st.session_state.pop("from_cache", None)
                    st.session_state.pop("active_tag", None)
                    st.session_state.pop("pending_delete_all", None)
                    st.success(f"Deleted {n} saved set(s).")
                    st.rerun()
            with na:
                if st.button("Cancel", key="cancel_delete_all_tags"):
                    st.session_state.pop("pending_delete_all", None)
                    st.rerun()

@st.cache_data(ttl=3600, show_spinner="Loading competencies…")
def _load_competencies() -> list[dict]:
    return list_competency_skills()


try:
    _competencies = _load_competencies()
except Exception as exc:  # noqa: BLE001
    st.warning(f"Could not load competency list from BigQuery ({exc}). Using defaults.")
    _competencies = [
        {"skill": s, "label": lab, "users": 0, "tag_count": 0}
        for s, lab in (
            ("Frontend-Development", "Frontend Development"),
            ("Programming-with-Problem-Solving(DSA)", "Programming with Problem Solving (DSA)"),
            ("Software-Engineering-Fundamentals", "Software Engineering Fundamentals"),
            ("Backend-Development", "Backend Development"),
            ("Gen-AI", "Gen AI"),
        )
    ]

_skill_keys = [c["skill"] for c in _competencies]
_skill_labels = {
    c["skill"]: (
        f"{c['label']}"
        + (f" ({c['users']} learners)" if c.get("users") else " (no data yet)")
    )
    for c in _competencies
}
_default_skill = (
    "Frontend-Development"
    if "Frontend-Development" in _skill_keys
    else (_skill_keys[0] if _skill_keys else "")
)

with st.form("tag_form"):
    competency = st.selectbox(
        "Competency",
        options=_skill_keys,
        index=_skill_keys.index(_default_skill) if _default_skill in _skill_keys else 0,
        format_func=lambda s: _skill_labels.get(s, s),
        help="Academy competency skill (from specific_tag).",
    )
    tag_extra = st.text_input(
        "Assessment Round",
        value="",
        placeholder="e.g. A1",
        help="For Assessment 1 use A1, for Assessment 2 use A2, and so on. Leave blank for all rounds.",
    )
    limit = st.number_input(
        "Limit students on new generate (0 = all)",
        min_value=0,
        value=0,
        step=1,
    )
    submitted = st.form_submit_button("Find matching tags", type="primary")

if submitted:
    try:
        extra = (tag_extra or "").strip()
        matches = find_matching_tags(competency)
        if extra:
            extra_u = extra.upper()
            matches = [
                m
                for m in matches
                if extra_u in str(m.get("specific_tag") or "").upper()
            ]
        st.session_state["college_search"] = competency
        st.session_state["competency"] = competency
        st.session_state["tag_extra"] = extra
        st.session_state["matches"] = matches
        st.session_state.pop("title_filter", None)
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
    search_label = st.session_state.get("competency") or st.session_state.get(
        "college_search", ""
    )
    extra_note = st.session_state.get("tag_extra") or ""
    header = f"Matches for `{search_label}`"
    if extra_note:
        header += f" · filter `{extra_note}`"
    st.subheader(header)
    if not matches:
        st.warning("No competency tags found for that search.")
    else:
        tag_options: list[str] = []
        label_by_tag: dict[str, str] = {}
        for m in matches:
            tag = str(m.get("specific_tag") or "")
            nice = readable_feedback_label(tag)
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
            "Select competency tag (specific_tag)",
            tag_options,
            format_func=lambda t: label_by_tag.get(t, t),
            key="selected_tag",
        )

        titles = list_distinct_assessment_titles(selected)
        assessment_title_pick: str | None = None
        if len(titles) > 1:
            assessment_title_pick = st.selectbox(
                "Assessment title",
                titles,
                key="assessment_title_pick",
            )
        elif len(titles) == 1:
            assessment_title_pick = titles[0]
            st.caption(f"Assessment: {titles[0]}")

        cached = get_cached_feedback(selected, assessment_title=assessment_title_pick)

        if cached and cached.get("preview_rows"):
            st.success(
                f"Saved reports found ({cached.get('html_count', 0)} HTML pages, "
                f"{cached['generated_at']}). Open links below without regenerating."
            )
            st.session_state["result_rows"] = cached["preview_rows"]
            st.session_state["zip_bytes"] = cached.get("zip_bytes")
            st.session_state["zip_name"] = cached.get("zip_name")
            st.session_state["from_cache"] = True
            st.session_state["active_tag"] = label_by_tag.get(selected, selected)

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
                    assessment_title=assessment_title_pick,
                )
                saved = save_cached_feedback(
                    selected,
                    rows,
                    create_html=True,
                    base_url=base,
                    assessment_title=assessment_title_pick,
                )
                st.session_state["result_rows"] = saved["preview_rows"]
                st.session_state["zip_bytes"] = saved.get("zip_bytes")
                st.session_state["zip_name"] = saved.get("zip_name")
                st.session_state["from_cache"] = False
                st.session_state["active_tag"] = label_by_tag.get(selected, selected)
                progress.progress(1.0, text="Done")
                status.success(f"Created {saved.get('html_count', 0)} HTML page(s).")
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