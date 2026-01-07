# main.py - versione semplificata con sola Estrazione Automatica
# ------------------------------------------------------------
import os
import sys
import ctypes

def _enable_high_dpi_awareness():
    """Evita la sfocatura su Windows con scaling > 100%. Da chiamare PRIMA di creare GUI."""
    if sys.platform != "win32":
        return
    try:
        # Windows 8.1+ (per-monitor DPI aware)
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            # Fallback (Windows 7/8)
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass

_enable_high_dpi_awareness()

# --- Percorso risorse portabile (fix per .exe e .py) ---
def resource_path(relative_path):
    """Restituisce il percorso corretto anche dentro il .exe"""
    if hasattr(sys, '_MEIPASS'):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)

# ----------------------------------------------------------------
from auth_gate import require_activation, pick_and_install_license

# Controllo licenza PRIMA di avviare la GUI
if not require_activation("StatRev 3.2", allow_prompt=True, tk_parent=None):
    sys.exit(0)

from auth_gate import require_activation

import tkinter as tk
from tkinter import ttk, messagebox

# Tema e config
from ui_theme import apply_theme, COLORS
from config import APP_NAME, APP_TITLE, APP_SUBTITLE, DOWNLOAD_DIR, PORTALE_URL

# Sessione Chrome condivisa
import chrome_session

# --- Tab che usiamo ora ---
from tabs.auto_tab import AutoTab          # NUOVA tab di estrazione automatica
from elaborazione_tab import ElaborazioneTab  # Tab esistente per elaborare i CSV

# --- Percorsi portabili ---
from path_utils import BASE_DIR, DOWNLOAD_DIR, TEMP_DIR, LICENSE_PATH

try:
    print(f"[StatRev] BASE_DIR: {BASE_DIR}")
    print(f"[StatRev] DOWNLOAD_DIR: {DOWNLOAD_DIR}")
    print(f"[StatRev] TEMP_DIR: {TEMP_DIR}")
    print(f"[StatRev] LICENSE_PATH: {LICENSE_PATH}")
except Exception:
    pass

class App(tk.Tk):
    def __init__(self):
        super().__init__()

        # --- Auto-scaling DPI (Windows): rende la UI nitida e proporzionata a 100/125/150% ---
        if sys.platform == "win32":
            try:
                self.update_idletasks()
                hwnd = self.winfo_id()
                try:
                    dpi = ctypes.windll.user32.GetDpiForWindow(hwnd)  # Win10+
                except Exception:
                    dpi = 96  # fallback
                scale = max(1.0, min(dpi / 96.0, 2.5))  # clamp ragionevole
                self.tk.call("tk", "scaling", scale)
            except Exception:
                # Se qualcosa va storto, non blocchiamo l'avvio
                pass

        # Titolo
        self.title(APP_NAME)

        # IMP: prima imposto la dimensione
        self.minsize(800, 500)

        # Creo layout interno prima di centrare
        self.update_idletasks()

        # Centro la finestra
        self._center_window(860, 540)

        # Tema
        apply_theme(self)

        # UI
        self._build_topbar()
        self._build_tabs()
        self._build_statusbar()

        # Gestione chiusura
        self.protocol("WM_DELETE_WINDOW", self._on_close_app)

    def _center_window(self, w=860, h=540):
        """Centra la finestra e la sposta leggermente verso l'alto."""
        self.update_idletasks()
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()

        # se l'altezza richiesta è più grande dello schermo, la riduco
        h_eff = min(h, sh - 80)  # lascio un margine di 80 px in basso

        x = (sw - w) // 2
        y = (sh - h_eff) // 2

        # alzo un po' la finestra per essere sicuro che non sia tagliata
        y = max(0, y - 40)

        self.geometry(f"{w}x{h_eff}+{x}+{y}")




    # ---------- TOPBAR ----------
    def _build_topbar(self):
        top = ttk.Frame(self)
        top.pack(fill="x", padx=10, pady=(10, 6))

        # Sinistra: titolo
        left = ttk.Frame(top)
        left.pack(side="left", fill="x", expand=True)
        ttk.Label(left, text=APP_TITLE, style="Title.TLabel").pack(anchor="w")
        ttk.Label(left, text=APP_SUBTITLE, style="Muted.TLabel").pack(anchor="w")

        # Destra: pulsanti Chrome
        right = ttk.Frame(top)
        right.pack(side="right")
        ttk.Button(
            right,
            text="Apri Chrome",
            style="Accent.TButton",
            command=self._open_chrome
        ).pack(side="left", padx=(0, 6))
        ttk.Button(
            right,
            text="Chiudi Chrome",
            command=self._close_chrome
        ).pack(side="left")

    # ---------- NOTEBOOK (TABS) ----------
    def _build_tabs(self):
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=(0, 8))

        # Tab estrazione automatica
        self.auto_tab = AutoTab(self.notebook, log_fn=self._log)

        # Tab elaborazione (rimane)
        self.elab_tab = ElaborazioneTab(
            self.notebook,
            log_fn=self._log,
            get_file_context_fn=self._get_ctx_for_export
        )

        self.notebook.add(self.auto_tab, text="Estrazione")
        self.notebook.add(self.elab_tab, text="Elaborazione dati")

    # ---------- STATUS BAR ----------
    def _build_statusbar(self):
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=10, pady=(0, 8))

        self.status = ttk.Label(
            bar,
            text=f"Scarico: {DOWNLOAD_DIR}",
            style="Muted.TLabel"
        )
        self.status.pack(side="left")

    # ---------- LOG ----------
    def _log(self, msg: str):
        print(msg)

    # ---------- AZIONI CHROME ----------
    def _open_chrome(self):
        try:
            chrome_session.open(download_dir=DOWNLOAD_DIR, homepage=PORTALE_URL)
            messagebox.showinfo("Chrome", "Chrome avviato e posizionato sul Portale.")
            self._log("Chrome avviato e posizionato sul Portale.")
        except Exception as e:
            messagebox.showerror("Chrome", f"Errore apertura Chrome:\n{e}")
            self._log(f"[Chrome] Errore apertura: {e!r}")

    def _close_chrome(self):
        try:
            chrome_session.close()
            messagebox.showinfo("Chrome", "Chrome chiuso.")
            self._log("Chrome chiuso.")
        except Exception as e:
            messagebox.showerror("Chrome", f"Errore chiusura Chrome:\n{e}")
            self._log(f"[Chrome] Errore chiusura: {e!r}")

    # ---------- CONTESTO PER ELABORAZIONE ----------
    def _get_ctx_for_export(self):
        """
        Prima prendeva provincia/mese/anno dalle tab Lista/Prenotazioni.
        Ora l'estrazione automatica si occupa già di dare il nome file,
        quindi qui possiamo semplicemente restituire stringhe vuote
        (se vorrai, in futuro, si può far leggere il contesto da AutoTab).
        """
        return "", "", ""

    # ---------- CHIUSURA ----------
    def _on_close_app(self):
        try:
            self.destroy()
        except Exception:
            try:
                self.quit()
            except Exception:
                pass


if __name__ == "__main__":
    if not require_activation("StatRev 3.2"):
        sys.exit(0)

    AppClass = (
        globals().get("StatRevApp")
        or globals().get("App")
        or globals().get("MainApp")
        or globals().get("StatRev")
    )

    if AppClass is None:
        raise NameError("Non trovo la classe Tk principale (StatRevApp/App/MainApp/StatRev).")

    app = AppClass()
    app.mainloop()
