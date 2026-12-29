"""Lanzador de escritorio para EvalúaCDR (Windows EXE / Linux / macOS).

Inicia Flask localmente en 127.0.0.1 usando un puerto disponible y abre la
aplicación en el navegador predeterminado (modo app local offline-first).
"""

import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path

if getattr(sys, "frozen", False):
    BASE = Path(sys._MEIPASS)
else:
    BASE = Path(__file__).resolve().parent
APP_DIR = BASE / "backend" / "app"
sys.path.insert(0, str(APP_DIR))


def _puerto_libre(preferido=5000):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if s.connect_ex(("127.0.0.1", preferido)) != 0:
            return preferido
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main():
    os.environ.setdefault("EVALUACDR_DEBUG", "0")
    puerto = int(os.environ.get("EVALUACDR_PORT", str(_puerto_libre(5000))))
    url = f"http://127.0.0.1:{puerto}"

    from app import app  # noqa: E402

    def abrir():
        try:
            webbrowser.open(url)
        except Exception:
            pass

    if os.environ.get("EVALUACDR_NO_BROWSER", "0") != "1":
        threading.Timer(1.1, abrir).start()

    print(f"EvalúaCDR iniciado localmente en {url}")
    app.run(host="127.0.0.1", port=puerto, debug=False, use_reloader=False)


if __name__ == "__main__":
    main()
