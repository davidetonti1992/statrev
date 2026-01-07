# config.py
import os
from pathlib import Path

APP_NAME = "StatRev 3.5"
APP_TITLE = "StatRev"
APP_SUBTITLE = "Gestione Statistiche Revisioni"
PORTALE_URL = "https://www.ilportaledellautomobilista.it"

BASE_DIR = Path(__file__).resolve().parent
DOWNLOAD_DIR = str((BASE_DIR / "download").resolve())  # va bene anche Desktop\statrev_app\download
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

# Timeout / attese
PAGE_WAIT_SEC = 30
LOAD_PAUSE_SEC = 0.3

# CSV
CSV_DELIMITER = ";"

# Precaricamento scheda successiva di default
PREFETCH_DEFAULT = True
