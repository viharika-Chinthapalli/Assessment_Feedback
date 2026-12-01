# Intensive Offline Assessment Feedback Generator

Personalized student feedback for assessments with **MCQs**, **Coding**, and **Web Coding** (from `question_type`).

**Default data source:** BigQuery table shared by the DA team (service account). Google Sheets remains available as a fallback. Feedback Docs still use Google OAuth.

## BigQuery submissions table

| Item | Value |
|------|--------|
| Table | `y_intensive_offline_users_topin_question_attempt_details` |
| Access | Service account JSON key (read-only) |

| Field | Role |
|-------|------|
| `user_id` | Group submissions per learner |
| `organisation_assessment_id` | Assessment instance id |
| `assessment_title` | Report branding |
| `specific_tag` | Intensive Offline tag on report |
| `question_id` | Dedup / tracking |
| `questionattempt_user_score` | Per-question score |
| `question_attempt_evaluation_result` | `CORRECT` / `INCORRECT` / `PARTIALLY_CORRECT` |
| `question_type` | Maps to MCQ / Coding / Web Coding |
| `section_attempt_id` | Section score grouping |
| `user_section_score` | Preferred section total |
| `section_attempt_start_datetime` | Assessment date |
| `question_attempt_start_datetime` | Question start (coding) |
| `question_content` | Topic inference + coaching |

## Setup

```powershell
cd "Intensive Offline Assessment Feedback Generator"
pip install -r requirements.txt
python setup_google_oauth.py
```

Copy `.env.example` → `.env` and set:

```
DATA_SOURCE=bigquery
BQ_KEY_PATH=C:\secure\partner-sa-key.json
BQ_PROJECT_ID=<PROJECT_ID>
BQ_DATASET_ID=<DATASET_ID>
BQ_TABLE_ID=y_intensive_offline_users_topin_question_attempt_details
```

Never commit the service account JSON. Keep it outside the repo (or rely on `.gitignore`).

### LLM

```
LLM_PROVIDER=cursor
CURSOR_API_KEY=crsr_...
CURSOR_MODEL=composer-2.5
```

Or Groq / Gemini as in `.env.example`.

## Run (CLI)

```powershell
# Inspect shared table
python main.py --list-tables
python main.py --preview

# Generate feedback from BigQuery
python main.py --source bigquery --limit 2
python main.py --source bigquery --assessment-id "ORG_ASSESSMENT_ID"
python main.py --source bigquery --where "specific_tag = 'IO26_INTENSIVE_OFFLINE'" --limit 5

# Optional: also write index tab to a Google Sheet
python main.py --source bigquery --output-sheet-url "SHEET_URL"

# Legacy sheet source
python main.py --source sheet --sheet-url "SHEET_URL" --sheet-name "Sheet1"
```

## Run (UI — batch / week → Excel)

```powershell
pip install -r requirements.txt
streamlit run app.py
```

1. Set **LLM API** in the UI (**Cursor** / **Claude** / **OpenRouter** / **Groq**)
2. Choose **Campus** (Madhapur uses **Batch**, Kukatpally uses **Month**) + **Week**
3. **Generate HTML reports** (local files — no Google Drive quota)
4. **Download HTML ZIP**; saved under `feedback_cache/` for reuse without regenerating


Index CSV is always written under `outputs/`. Google Docs still need OAuth (`setup_google_oauth.py`).

## Scoring

1. Prefer unique **`user_section_score`** per section attempt  
2. Else sum of **`questionattempt_user_score`**  
3. Else count of `CORRECT` evaluations  
4. Per-question max marks are not in this BigQuery table — MCQ-style items fall back to 1 mark when deriving section max

## Architecture

| Module | Role |
|--------|------|
| `bigquery_client.py` | Service-account read of submissions |
| `processor.py` | Group by user + question type, derive scores |
| `topics.py` | Topic / subtopic from FINAL catalog |
| `analyzer.py` | LLM coaching |
| `feedback_builder.py` / `styled_doc.py` | Report + Doc |
| `main.py` | CLI |
