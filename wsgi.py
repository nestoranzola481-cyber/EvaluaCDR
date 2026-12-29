"""Punto de entrada WSGI para despliegue online (Blitz.cloud / Render / Docker / Gunicorn)."""

import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / "backend" / "app"))

from app import app  # noqa: E402
import bootstrap_owner  # noqa: E402


def _bootstrap_propietario_opcional():
    """Si el administrador configuró variables EVALUACDR_OWNER_*, crea el superadmin inicial.

    Solo actúa si no existe todavía ningún superadmin activo en la base de datos.
    """
    email = os.environ.get("EVALUACDR_OWNER_EMAIL", "").strip()
    pwd = os.environ.get("EVALUACDR_OWNER_PASSWORD", "")
    cedula = os.environ.get("EVALUACDR_OWNER_CEDULA", "").strip()
    nombres = os.environ.get("EVALUACDR_OWNER_NOMBRES", "Propietario").strip()
    apellidos = os.environ.get("EVALUACDR_OWNER_APELLIDOS", "EvalúaCDR").strip()
    if email and pwd and cedula:
        try:
            bootstrap_owner.crear_propietario(email, cedula, nombres, apellidos, pwd)
        except Exception as exc:
            print(f"[bootstrap_owner] Omitido: {exc}")


_bootstrap_propietario_opcional()

if __name__ == "__main__":
    app.run()
