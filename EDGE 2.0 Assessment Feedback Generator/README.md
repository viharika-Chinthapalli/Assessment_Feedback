# EDGE 2.0 Assessment Feedback Generator

Streamlit app that reads **NXTWAVE EDGE** attempt rows from BigQuery (`y_nxtwave_edge_users_topin_question_attempt_details`), builds per-student HTML feedback (UUID link `?r=<uuid>`), and caches results locally.

## Local run

```bash
cd "EDGE 2.0 Assessment Feedback Generator"
pip install -r requirements.txt
# Copy .env.example → .env and set BQ_KEY_PATH (or use Streamlit secrets on Cloud)
python -m streamlit run app.py
```

## Streamlit Cloud

- **Entrypoint:** `EDGE 2.0 Assessment Feedback Generator/app.py` (repo root is `Assessment_Feedback`)
- Prefer a root `requirements.txt` if the folder path with spaces breaks Cloud installs
- Set `[gcp_service_account]` and `BQ_TABLE_ID=y_nxtwave_edge_users_topin_question_attempt_details` in app secrets (see `.streamlit/secrets.toml.example`)

## Data notes

- `specific_tag` is the **college / university** name, not batch/week
- `question_type`: `MULTIPLE_CHOICE`, `CODING`, `SQL_CODING` → DSA / SQL / CS sections
