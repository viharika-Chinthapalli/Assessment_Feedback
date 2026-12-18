# Academy Offline Assessment Feedback Generator

Streamlit app for **NxtWave Academy Offline** competency attempts (BigQuery table
`y_academy_competency_offline_users_topin_question_attempt_details`).

## Frontend assessment pattern

| Section | Duration | Questions | Max marks |
|---------|----------|-----------|-----------|
| HTML & CSS MCQs | 15 min | 15 | 15 |
| JavaScript MCQs | 15 min | 15 | 15 |
| JavaScript Coding | 40 min | 2 | 20 |
| React MCQs | 15 min | 15 | 15 |
| React IDE Coding | 90 min | 1 | 40 |
| Production Ready MCQs | 10 min | 10 | 10 |

`specific_tag` format: `AcademyCompetency_{skill}_{MAIN|MOCK}_OFFLINE_A{n}`

React IDE `question_content` often embeds a `<video>` demo (webm). The app extracts those URLs into coaching context.

## Local run

```bash
cd "Academy Offline Assessment Feedback Generator"
pip install -r ../requirements.txt
# .env already points at the Academy BQ table + SA key path
python -m streamlit run app.py
```

### Example tags (reference)

| Skill | Example `specific_tag` | Notes |
|-------|------------------------|--------|
| DSA | `AcademyCompetency_Programming-with-Problem-Solving(DSA)_MAIN_OFFLINE_A1` | Coding (5) + MCQ (10) |
| Frontend | `AcademyCompetency_Frontend-Development_MAIN_OFFLINE_A1` | 6-section pattern (current app focus) |
| SE Fundamentals | `AcademyCompetency_Software-Engineering-Fundamentals_MAIN_OFFLINE_A1` | MCQ 45 + 30 + Coding 2 + MCQ 30 + SQL Coding 2 |
| Backend | `AcademyCompetency_Backend-Development_MAIN_OFFLINE_A1` | MCQ 40 + 15 + IDE Coding 2 |
| Gen-AI | `AcademyCompetency_Gen-AI_MAIN_OFFLINE_A3` | **Not in BQ yet** (no rows) |

Search examples: `Frontend-Development`, `DSA`, `Backend-Development`, `Software-Engineering`

## Streamlit Cloud

- Entrypoint: `Academy Offline Assessment Feedback Generator/app.py`
- Dependencies: repo-root `requirements.txt` only
- Secrets: same `[gcp_service_account]` as EDGE/Intensive, with  
  `BQ_TABLE_ID = "y_academy_competency_offline_users_topin_question_attempt_details"`
