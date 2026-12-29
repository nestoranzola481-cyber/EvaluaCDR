"""Punto de entrada WSGI para despliegue online (Render / Railway / Gunicorn)."""

import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / "backend" / "app"))

from app import app  # noqa: E402

if __name__ == "__main__":
    app.run()
