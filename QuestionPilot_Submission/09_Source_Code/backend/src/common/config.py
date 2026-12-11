"""Environment-based configuration shared by all functions."""
import os

REGION = os.environ.get("AWS_REGION", "us-east-1")


def env(name, default=""):
    return os.environ.get(name, default)


T_USERS = lambda: env("USERS_TABLE")  # noqa: E731
T_QUESTIONNAIRES = lambda: env("QUESTIONNAIRES_TABLE")  # noqa: E731
T_QUESTIONS = lambda: env("QUESTIONS_TABLE")  # noqa: E731
T_TASKS = lambda: env("TASKS_TABLE")  # noqa: E731
T_SETTINGS = lambda: env("SETTINGS_TABLE")  # noqa: E731

DEFAULT_SETTINGS = {
    "auto_approve_threshold": 0.8,
    "reuse_similarity": 0.93,
    "manual_minutes_per_question": 15,
    "review_minutes_per_question": 3,
    "library_auto_apply_threshold": 0.8,   # re-check and duplicate decisions at or above this are applied automatically (0..1)
    "dedup_similarity": 0.4,               # stage-1 cutoff for duplicate candidates (cosine similarity of the questions)
    "full_recheck_ratio": 0.5,             # above this share of changed chunks a document change triggers a full re-check
    "routing": {"security": "security", "privacy": "privacy", "infrastructure": "infrastructure", "legal": "legal", "hr": "hr"},
}

UPLOAD_URL_TTL = 900  # seconds (15 minutes)
MAX_DOC_BYTES = 20 * 1024 * 1024
MAX_QUESTIONNAIRE_BYTES = 5 * 1024 * 1024
MAX_QUESTIONS = 500
DOC_EXTENSIONS = ("pdf", "docx", "txt", "md")
