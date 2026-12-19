"""Levanta el backend para la prueba de carga en http://127.0.0.1:8001 (waitress, 8 hilos).
Usa scripts/carga/loadtest_settings.py: MySQL local, DEBUG apagado y sin límites de peticiones."""
import os
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
REPO = AQUI.parent.parent
sys.path[:0] = [str(REPO), str(AQUI)]
os.environ["DJANGO_SETTINGS_MODULE"] = "loadtest_settings"
os.chdir(REPO)

from waitress import serve  # noqa: E402
from core.wsgi import application  # noqa: E402

serve(application, host="127.0.0.1", port=8001, threads=8)
