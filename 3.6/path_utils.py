# path_utils.py
# -----------------------------------------------------------------------------
# Gestisce i percorsi dell'app sia in modalità sviluppo (.py) che eseguibile (.exe)
# -----------------------------------------------------------------------------

import os, sys

def get_base_dir() -> str:
    """
    Restituisce la cartella "base" dell'app, sia se viene eseguita da sorgente (.py)
    che se viene eseguita come file .exe creato da PyInstaller.
    """
    # Se l'app è eseguita come .exe (PyInstaller)
    if getattr(sys, 'frozen', False):
        # sys._MEIPASS è la cartella temporanea dove PyInstaller estrae i file
        # ma noi vogliamo la cartella REALE dove si trova l'exe
        return os.path.dirname(sys.executable)

    # Se eseguita come script Python normale
    return os.path.abspath(os.path.dirname(__file__))

# Percorso base (cartella StatRev)
BASE_DIR = get_base_dir()

# Sottocartelle principali
DOWNLOAD_DIR = os.path.join(BASE_DIR, "download")
TEMP_DIR = os.path.join(BASE_DIR, "temp")
LICENSE_PATH = os.path.join(BASE_DIR, "license.json")

# Crea automaticamente le cartelle se mancano
os.makedirs(DOWNLOAD_DIR, exist_ok=True)
os.makedirs(TEMP_DIR, exist_ok=True)
