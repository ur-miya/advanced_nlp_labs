from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

from shared.config import ROOT

load_dotenv(ROOT / ".env")

ADDRESS = os.getenv("TEMPORAL_ADDRESS", "127.0.0.1:7233")
NAMESPACE = os.getenv("TEMPORAL_NAMESPACE", "default")
TASK_QUEUE = os.getenv("TEMPORAL_TASK_QUEUE", "lab4")
STATE_DIR: Path = ROOT / "lab4" / "state"
LOCK_TIMEOUT = float(os.getenv("LAB4_LOCK_TIMEOUT", "30"))
INGEST_TAG = "lab4_ingest"

TOPICS_INTERVAL_S = int(os.getenv("LAB4_TOPICS_INTERVAL_S", "600"))
TOPICS_SCHEDULE_ID = os.getenv("LAB4_TOPICS_SCHEDULE_ID", "topics-schedule")
TOPICS_PARALLEL = int(os.getenv("LAB4_TOPICS_PARALLEL", "2"))