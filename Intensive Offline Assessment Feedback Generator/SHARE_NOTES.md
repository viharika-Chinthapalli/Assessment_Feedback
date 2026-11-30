# Setup notes — Intensive Offline Assessment Feedback Generator

Paste-ready for a teammate who already knows the Edge generator.

## What this is

Same pipeline as **Assessment Feedback Generator** (Edge), adapted for a **different schema**:

- Sections from **Question Type**: MCQs / Coding / Web Coding  
- Feedback from **Question Content**, **Question Correct Answer Actual Score**, **Question Attempt Evaluation Result**, **Question Type**  
- Max marks derived from question actual scores (not fixed 190)

## One-time setup

```powershell
cd "Intensive Offline Assessment Feedback Generator"
pip install -r requirements.txt
```

### Google OAuth

- Reuse Edge’s `oauth-client.json` + `google-oauth-token.json` (already copied if you scaffolded from Edge), **or**
- Run `python setup_google_oauth.py` once and sign in with a Google account that can open the sheet.

### LLM key (Cursor Pro)

```
LLM_PROVIDER=cursor
CURSOR_API_KEY=crsr_...   # https://cursor.com/dashboard/api (copy full key once)
CURSOR_MODEL=composer-2.5
GOOGLE_AUTO_OAUTH_RELOGIN=true
```

Or Groq: `LLM_PROVIDER=groq` + `GROQ_API_KEY` (+ optional `GROQ_API_KEY_2`).

Optional:

```
CUTOFF_MCQ=
CUTOFF_CODING=
CUTOFF_WEB_CODING=
CUTOFF_OVERALL=
GOOGLE_OUTPUT_FOLDER_ID=
```

## Run

```powershell
python main.py --sheet-url "SHEET_URL" --sheet-name "TAB_NAME"
```

Smoke test:

```powershell
python main.py --sheet-url "SHEET_URL" --sheet-name "TAB_NAME" --limit 1
```

Index only (no Docs):

```powershell
python main.py --sheet-url "SHEET_URL" --sheet-name "TAB_NAME" --skip-docs
```

## Output

- New tab `Feedback_<source>` with scores + `google_doc_url` (source untouched)  
- One Google Doc per learner (title uses Assessment Title when present)

## Schema reminders

Learner name is **not** in this extract — reports show `Learner (<user_id prefix>…)`.  
Unmapped `Question Type` values are flagged on the student and skipped for scoring.
