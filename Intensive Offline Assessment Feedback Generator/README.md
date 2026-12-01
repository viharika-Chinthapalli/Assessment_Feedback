# Intensive Offline Assessment Feedback Generator

Streamlit app: campus / batch|month / week → per-student **HTML feedback** pages (`?r=<uuid>`).

**Data:** BigQuery (`y_intensive_offline_users_topin_question_attempt_details`) via service account.

## Setup

```powershell
cd "Assessment_Feedback"
pip install -r requirements.txt
cd "Intensive Offline Assessment Feedback Generator"
```

(`requirements.txt` lives at the **repo root** so Streamlit Cloud can install it — folder names with spaces break Cloud’s installer.)

Copy `.env.example` → `.env` and set BigQuery (`BQ_KEY_PATH`, `BQ_PROJECT_ID`, …).  
Never commit the SA JSON (see `.gitignore` / `secrets/`).

LLM keys are entered in the Streamlit UI (Cursor / Claude / OpenRouter / Groq).

## Run (UI)

```powershell
python -m streamlit run app.py
```

1. Enter LLM API key  
2. Campus + Batch/Month + Week → find assessments  
3. Generate → preview table + optional “first 2 HTML” ZIP  
4. Open a student page: `http://localhost:8501/?r=<uuid>`

## Deploy (Streamlit Community Cloud)

- Repo main file: `Intensive Offline Assessment Feedback Generator/app.py`  
- Paste BigQuery secrets from `.streamlit/secrets.toml.example` (use `[gcp_service_account]`)

## Google auth (optional / future)

Kept in the repo for Docs or Sheets when you need them later:

| File | Role |
|------|------|
| `google_auth.py` | OAuth token for Sheets + Docs + Drive |
| `setup_google_oauth.py` | One-time browser sign-in |
| `docs_client.py` / `styled_doc.py` | Create Google Docs |
| `sheets_client.py` | Read/write Google Sheets |
| `main.py` | CLI that can still write Docs / sheet index |

```powershell
python setup_google_oauth.py
python main.py --source bigquery --limit 2
```

## Core modules (UI path)

| Module | Role |
|--------|------|
| `app.py` | Streamlit UI + `?r=` routing |
| `week_feedback_service.py` | Tag lookup, generate, cache |
| `html_report.py` | Per-student HTML |
| `bigquery_client.py` | SA BigQuery reads |
| `analyzer.py` / `llm_client.py` | Coaching text |
| `processor.py` / `topics.py` / `feedback_builder.py` | Scores + report content |
