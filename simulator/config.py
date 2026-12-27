"""Simulator settings."""

import os
from datetime import timedelta, timezone
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent

# Holds the computers' keys and the answer key. The server must never read this folder.
SIM_DIR = Path(os.environ.get("INSIDERWATCH_SIM_DIR", PROJECT_DIR / "sim_data"))

SERVER_URL = os.environ.get("INSIDERWATCH_URL", "http://127.0.0.1:8100")
CONTROL_PORT = int(os.environ.get("INSIDERWATCH_SIM_PORT", "8101"))

OFFICE_TZ = timezone(timedelta(hours=5, minutes=30))  # India
DEFAULT_SEED = 42

# The 90 days, counted from 0. No attacks happen while the system is learning.
LEARN = range(0, 45)
TUNE = range(45, 65)
TEST = range(65, 90)
HISTORY_DAYS = 90
