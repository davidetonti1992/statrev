# auth_gate.py
# -----------------------------------------------------------------------------
# Gestione licenze StatRev - versione finale (popup + revoca istantanea)
# -----------------------------------------------------------------------------

from __future__ import annotations
import os, sys, json, base64, datetime as dt, random
from typing import Optional, Dict, Any
from tkinter import Tk, messagebox, filedialog
import urllib.request, ssl, certifi
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

# -----------------------------------------------------------------------------
# Fix PyInstaller
# -----------------------------------------------------------------------------
def resource_path(relative_path: str) -> str:
    """Percorso corretto anche dentro un .exe PyInstaller"""
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

# -----------------------------------------------------------------------------
# Config
# -----------------------------------------------------------------------------
REVOCATION_URL_BASE = (
    "https://gist.githubusercontent.com/davidetonti1992/618d8b9bea88a186d0923a76a0249e0b/raw/6179961df2b0756340e86ec3f20a614f79945d1a/revoked.json"
)

APPDIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "StatRev")
os.makedirs(APPDIR, exist_ok=True)

LICENSE_PATH = os.path.join(APPDIR, "license.json")
REVOCATION_CACHE = os.path.join(APPDIR, "revoked_cache.json")

ONLINE_TIMEOUT_S = 3
OFFLINE_TTL_SECONDS = 0  # forza refresh sempre
DEFAULT_PUBLIC_PEM = resource_path(os.path.join("auth", "public.pem"))

# -----------------------------------------------------------------------------
# Popup sempre in primo piano
# -----------------------------------------------------------------------------
def _popup(kind, title, msg):
    root = Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    if kind == "info":
        messagebox.showinfo(title, msg, parent=root)
    elif kind == "error":
        messagebox.showerror(title, msg, parent=root)
    elif kind == "ask":
        res = messagebox.askyesno(title, msg, parent=root)
        root.destroy()
        return res
    root.destroy()

def _info(t, m): _popup("info", t, m)
def _err(t, m): _popup("error", t, m)
def _ask(t, m): return _popup("ask", t, m)

# -----------------------------------------------------------------------------
# Lettura/Scrittura JSON
# -----------------------------------------------------------------------------
def _load_json(p):
    try:
        with open(p, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None

def _write_json(p, o):
    try:
        with open(p, "w", encoding="utf-8") as f:
            json.dump(o, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

# -----------------------------------------------------------------------------
# Revoche (no cache GitHub)
# -----------------------------------------------------------------------------
def refresh_revocations(force=True) -> list[str]:
    """Scarica sempre il file di revoche bypassando la cache HTTP."""
    url = f"{REVOCATION_URL_BASE}?nocache={int(dt.datetime.utcnow().timestamp())}_{random.randint(1000,9999)}"
    try:
        ctx = ssl.create_default_context(cafile=certifi.where())
        with urllib.request.urlopen(url, timeout=ONLINE_TIMEOUT_S, context=ctx) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
            revoked = data.get("revoked", [])
            _write_json(REVOCATION_CACHE, {"revoked": revoked, "fetched_at": dt.datetime.utcnow().timestamp()})
            return revoked
    except Exception as e:
        cache = _load_json(REVOCATION_CACHE) or {}
        print(f"[Revoca] Errore rete: {e} -> uso cache locale.")
        return cache.get("revoked", [])

# -----------------------------------------------------------------------------
# Firma e verifica licenza
# -----------------------------------------------------------------------------
def _load_public_key():
    try:
        with open(DEFAULT_PUBLIC_PEM, "rb") as f:
            return serialization.load_pem_public_key(f.read())
    except Exception:
        alt = os.path.join(APPDIR, "public.pem")
        if os.path.exists(alt):
            with open(alt, "rb") as f:
                return serialization.load_pem_public_key(f.read())
        raise FileNotFoundError("Chiave pubblica non trovata (public.pem).")

def _verify_signature(lic):
    try:
        sig_b64 = lic.get("sig")
        if not sig_b64:
            return False
        payload = dict(lic)
        payload.pop("sig", None)
        data = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        pub = _load_public_key()
        pub.verify(base64.b64decode(sig_b64), data, padding.PKCS1v15(), hashes.SHA256())
        return True
    except Exception:
        return False

def _parse_date(s):
    try:
        return dt.datetime.fromisoformat(s)
    except Exception:
        return None

# -----------------------------------------------------------------------------
# Validazione e installazione licenza
# -----------------------------------------------------------------------------
def _validate_license(lic):
    if not lic:
        return False, "Licenza mancante."
    if not _verify_signature(lic):
        return False, "Licenza non firmata o alterata."
    exp = _parse_date(lic.get("exp", ""))
    if not exp:
        return False, "Data scadenza non valida."
    if dt.datetime.utcnow() > exp:
        return False, "Licenza scaduta."
    revoked_list = refresh_revocations(True)
    if lic.get("id") in revoked_list:
        _err("Licenza revocata", "Questa licenza è stata revocata.\n\nContatta l'amministratore per richiederne una nuova.")
        return False, "Licenza revocata."
    return True, ""

def pick_and_install_license(tk_parent=None):
    path = filedialog.askopenfilename(title="Seleziona licenza",
        filetypes=[("License", "*.json *.lic"), ("Tutti i file", "*.*")])
    if not path:
        return False
    try:
        with open(path, "r", encoding="utf-8") as f:
            lic = json.load(f)
        _write_json(LICENSE_PATH, lic)
        _info("Licenza", "Licenza installata correttamente.")
        return True
    except Exception as e:
        _err("Licenza", f"Errore: {e}")
        return False

# -----------------------------------------------------------------------------
# API principale
# -----------------------------------------------------------------------------
def require_activation(app_name: str, allow_prompt=False, tk_parent=None) -> bool:
    # Popup iniziale
    root = Tk(); root.withdraw(); root.attributes("-topmost", True)
    messagebox.showinfo("StatRev", "Verifica licenza in corso...", parent=root)
    root.destroy()

    lic = _load_json(LICENSE_PATH)
    ok, err = _validate_license(lic) if lic else (False, "Licenza mancante.")
    if ok:
        print("Licenza OK.")
        return True

    if not allow_prompt:
        _err("Licenza", err)
        return False

    if _ask("Licenza", f"{err}\n\nCaricare una nuova licenza?"):
        if pick_and_install_license(tk_parent):
            lic2 = _load_json(LICENSE_PATH)
            ok2, _ = _validate_license(lic2)
            if ok2:
                return True
            else:
                _err("Licenza", "Licenza non valida o alterata.")
                return False

    lic2 = _load_json(LICENSE_PATH)
    ok2, _ = _validate_license(lic2)
    return ok2
