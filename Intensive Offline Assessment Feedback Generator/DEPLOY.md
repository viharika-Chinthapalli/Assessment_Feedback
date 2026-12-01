# Deploy — Intensive Offline Feedback (Streamlit Community Cloud)

## 1. Push this folder to GitHub

Repo: `https://github.com/viharika-Chinthapalli/Assessment_Feedback`  
Entrypoint: `Intensive Offline Assessment Feedback Generator/app.py`

## 2. Create the app

1. Open [share.streamlit.io](https://share.streamlit.io) and sign in with GitHub.
2. **Create app** → select repo `Assessment_Feedback`, branch `main`.
3. Main file path:

   `Intensive Offline Assessment Feedback Generator/app.py`

4. Optional: set a short App URL (e.g. `intensive-offline-feedback`).

## 3. Secrets (Advanced settings)

Paste TOML like `.streamlit/secrets.toml.example`, filled from `secrets/bq-sa-key.json`:

```toml
DATA_SOURCE = "bigquery"
BQ_PROJECT_ID = "kossip-helpers"
BQ_DATASET_ID = "topintech_reverse_etl_bases"
BQ_TABLE_ID = "y_intensive_offline_users_topin_question_attempt_details"

[gcp_service_account]
type = "service_account"
project_id = "kossip-helpers"
private_key_id = "..."
private_key = """-----BEGIN PRIVATE KEY-----
...
-----END PRIVATE KEY-----
"""
client_email = "reverse-etl-topin-content-team@kossip-helpers.iam.gserviceaccount.com"
client_id = "..."
auth_uri = "https://accounts.google.com/o/oauth2/auth"
token_uri = "https://oauth2.googleapis.com/token"
auth_provider_x509_cert_url = "https://www.googleapis.com/oauth2/v1/certs"
client_x509_cert_url = "..."
universe_domain = "googleapis.com"
```

Do **not** put LLM keys in secrets — each user enters their own key in the UI.

## 4. Share

After deploy, copy the `*.streamlit.app` URL. Anyone with the link can open the app; they still need a paid LLM API key to generate new feedbacks.
