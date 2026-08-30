"""Шляхи даних edge (mini PC / Docker volume)."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("SMART_HOME_DATA", str(ROOT))).resolve()

DATA.mkdir(parents=True, exist_ok=True)
