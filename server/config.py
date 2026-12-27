"""Settings. Each can be changed with an environment variable."""

import os
from datetime import timedelta, timezone
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent

DB_PATH = Path(os.environ.get("INSIDERWATCH_DB", PROJECT_DIR / "data" / "insiderwatch.db"))

DASHBOARD_DIR = PROJECT_DIR / "dashboard" / "dist"  # Made by: npm run build

# 127.0.0.1 means only this PC can connect. Add HTTPS before opening it to others.
HOST = os.environ.get("INSIDERWATCH_HOST", "127.0.0.1")
PORT = int(os.environ.get("INSIDERWATCH_PORT", "8100"))

# The office's time zone. It decides when a day starts and what "2 AM" means.
OFFICE_TZ = timezone(timedelta(minutes=int(os.environ.get("INSIDERWATCH_UTC_MINUTES", "330"))))  # India

# The small language model that explains alerts. "off" switches it off
LLM = os.environ.get("INSIDERWATCH_LLM", "llama3.2:3b")
OLLAMA = os.environ.get("INSIDERWATCH_OLLAMA", "http://127.0.0.1:11434")

MAX_EVENTS_PER_UPLOAD = 500
MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_FUTURE_HOURS = 24  # Later than this means the computer's clock is badly wrong
