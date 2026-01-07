# tabs/auto_tab.py
from __future__ import annotations

import os
import csv
import json
import time
import threading
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, date
from calendar import monthrange
from typing import Optional, List, Tuple, Dict, Any, Callable

import tkinter as tk
from tkinter import ttk, messagebox

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

# ---- Project imports (kept minimal & robust) ----
from path_utils import DOWNLOAD_DIR  # in your project this exists

try:
    from config import CSV_DELIMITER
except Exception:
    CSV_DELIMITER = ";"  # fallback

try:
    from config import PORTALE_URL as _PORTALE_URL
except Exception:
    _PORTALE_URL = "https://www.ilportaledellautomobilista.it/"  # fallback

import chrome_session


# ✅ Recovery URL you asked for (SEARCH state)
PREN_SEARCH_URL = (
    "https://www.ilportaledellautomobilista.it/revisioni/"
    "prenotazioneFuoriSede/Read_initAction.action?pageStatus=SEARCH"
)


# ----------------------------- helpers -----------------------------
def _safe_makedirs(p: str) -> None:
    os.makedirs(p, exist_ok=True)


def _sanitize_filename(s: str) -> str:
    bad = '<>:"/\\|?*\n\r\t'
    for ch in bad:
        s = s.replace(ch, " ")
    return " ".join(s.split()).strip()


def _parse_ddmmyyyy_any(s: str) -> Optional[date]:
    s = (s or "").strip()
    m = re.search(r"(\d{2}[/-]\d{2}[/-]\d{2,4})", s)
    if not m:
        return None
    ds = m.group(1).replace("-", "/")
    parts = ds.split("/")
    if len(parts) == 3 and len(parts[2]) == 2:
        parts[2] = "20" + parts[2]
        ds = "/".join(parts)
    try:
        return datetime.strptime(ds, "%d/%m/%Y").date()
    except Exception:
        return None


def _fmt_dd_mm(d: date) -> str:
    return d.strftime("%d_%m")


def _month_range(m: int, y: int) -> Tuple[date, date]:
    last = monthrange(y, m)[1]
    return date(y, m, 1), date(y, m, last)


def _center_window(win: tk.Toplevel) -> None:
    win.update_idletasks()
    w = win.winfo_reqwidth()
    h = win.winfo_reqheight()
    sw = win.winfo_screenwidth()
    sh = win.winfo_screenheight()
    x = int((sw - w) / 2)
    y = int((sh - h) / 2)
    win.geometry(f"+{x}+{y}")


@dataclass
class PageDetect:
    kind: str  # "pren" | "lista" | "unknown"
    reason: str


def detect_page_type(driver) -> PageDetect:
    # Titles
    for sel in ["h1", "h2", "h3", ".titoloPanel", ".panel-title", "legend"]:
        try:
            for el in driver.find_elements(By.CSS_SELECTOR, sel):
                txt = (el.text or "").strip().lower()
                if not txt:
                    continue
                if "prenotazione fuori sede" in txt:
                    return PageDetect("pren", f"title:{sel}")
                if "revisione veicolo fuori sede" in txt:
                    return PageDetect("lista", f"title:{sel}")
        except Exception:
            pass

    # Pren search button hint
    try:
        btns = driver.find_elements(
            By.XPATH,
            "//input[(contains(translate(@value,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'ricerca')) and "
            "(contains(translate(@value,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'pren'))]"
        )
        if btns:
            return PageDetect("pren", "button")
    except Exception:
        pass

    return PageDetect("unknown", "no_match")


# ----------------------------- AutoTab -----------------------------
class AutoTab(ttk.Frame):
    """
    ✅ Keeps LISTA behavior unchanged and fixes PRENOTAZIONI:
      - Recovery goes to PREN_SEARCH_URL
      - Headers are written to CSV
      - First empty column is removed
      - "Nessun elemento presente..." logs: Nessun 'Elemento': fine.
    """

    def __init__(self, master, log_fn=None, base_dir: Optional[str] = None):
        super().__init__(master)
        self.log_fn = log_fn or (lambda s: None)

        self.base_dir = base_dir or os.getcwd()
        self.download_dir = DOWNLOAD_DIR
        _safe_makedirs(self.download_dir)

        self._stop_event = threading.Event()
        self._worker: Optional[threading.Thread] = None

        self._t0: Optional[float] = None
        self._done = 0
        self._total = 1

        self.umc_by_region: Dict[str, List[str]] = self._load_umc_by_region()

        self._build_ui()
        self._append_log("Pronto.")

    # ----------------------------- UI -----------------------------
    def _build_ui(self):
        btnrow = ttk.Frame(self)
        btnrow.pack(anchor="w", padx=8, pady=(8, 4))

        self.btn_start = ttk.Button(btnrow, text="Avvia estrazione", style="Accent.TButton", command=self._start)
        self.btn_start.pack(side="left")

        self.btn_stop = ttk.Button(btnrow, text="Arresta estrazione", command=self._stop, state="disabled")
        self.btn_stop.pack(side="left", padx=(8, 0))

        self.prog = ttk.Progressbar(self, mode="determinate")
        self.prog.pack(fill="x", padx=8, pady=(4, 2))

        self.lbl = ttk.Label(self, text="Avanzamento: 0% - Tempo rimanente: --:--")
        self.lbl.pack(anchor="w", padx=8, pady=(0, 6))

        box = ttk.Labelframe(self, text="Log")
        box.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.logbox = tk.Text(box, height=14, bg="white")
        self.logbox.pack(fill="both", expand=True, padx=8, pady=8)

    def _append_log(self, msg: str):
        def _do():
            try:
                self.logbox.insert("end", msg + "\n")
                self.logbox.see("end")
            except Exception:
                pass

        self.after(0, _do)
        try:
            self.log_fn(msg)
        except Exception:
            pass

    def _set_progress(self, done: int, total: int):
        total = max(1, total)
        done = max(0, min(done, total))
        pct = int((done / total) * 100)

        eta = "--:--"
        if self._t0 is not None and done > 0:
            elapsed = time.time() - self._t0
            rate = elapsed / done
            rem = int((total - done) * rate)
            m, s = divmod(rem, 60)
            h, m = divmod(m, 60)
            eta = f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

        def _do():
            self.prog.configure(mode="determinate")
            self.prog["maximum"] = total
            self.prog["value"] = done
            self.lbl.config(text=f"Avanzamento: {pct}% - Tempo rimanente: {eta}")

        self.after(0, _do)

    def _progress_indeterminate(self, on: bool, text: str = ""):
        def _do():
            if on:
                self.prog.configure(mode="indeterminate")
                self.prog.start(10)
                if text:
                    self.lbl.config(text=text)
            else:
                try:
                    self.prog.stop()
                except Exception:
                    pass

        self.after(0, _do)

    # ----------------------------- threading control -----------------------------
    def _start(self):
        if self._worker and self._worker.is_alive():
            self._append_log("⛔ Estrazione già in corso.")
            return

        self._stop_event.clear()
        self._t0 = time.time()
        self._done = 0
        self._total = 1
        self._set_progress(0, 1)

        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")

        self._append_log("Avvio estrazione...")
        self._worker = threading.Thread(target=self._run, daemon=True)
        self._worker.start()

    def _stop(self):
        self._append_log("STOP richiesto dall'utente.")
        self._stop_event.set()
        self.btn_stop.configure(state="disabled")

    def _ui_call(self, fn: Callable[[], Any]) -> Any:
        ev = threading.Event()
        out: Dict[str, Any] = {"val": None, "err": None}

        def _run():
            try:
                out["val"] = fn()
            except Exception as e:
                out["err"] = e
            finally:
                ev.set()

        self.after(0, _run)
        ev.wait()
        if out["err"] is not None:
            raise out["err"]
        return out["val"]

    # ----------------------------- chrome -----------------------------
    def _chrome_ensure(self):
        if getattr(chrome_session, "is_alive", lambda: False)():
            return
        if hasattr(chrome_session, "ensure_on"):
            chrome_session.ensure_on(download_dir=self.download_dir, homepage=_PORTALE_URL)
            return
        if hasattr(chrome_session, "open"):
            chrome_session.open(download_dir=self.download_dir, homepage=_PORTALE_URL)
            return
        raise RuntimeError("chrome_session non espone ensure_on() né open().")

    # ----------------------------- data sources -----------------------------
    def _load_umc_by_region(self) -> Dict[str, List[str]]:
        candidates = [
            os.path.join(self.base_dir, "umc_by_region.json"),
            os.path.join(os.path.dirname(__file__), "umc_by_region.json"),
        ]
        for p in candidates:
            try:
                if os.path.exists(p):
                    with open(p, "r", encoding="utf-8") as f:
                        raw = json.load(f)
                    out: Dict[str, List[str]] = {}
                    for k, v in raw.items():
                        if isinstance(v, list):
                            out[str(k).strip().upper()] = [str(x).strip() for x in v if str(x).strip()]
                    return out
            except Exception:
                continue
        return {}

    # ----------------------------- run dispatcher -----------------------------
    def _run(self):
        try:
            try:
                self._chrome_ensure()
                drv = chrome_session.get_driver()
                if drv is None:
                    raise RuntimeError("Driver non disponibile.")
            except Exception as e:
                msg = f"Impossibile avviare/agganciare Chrome:\n{e}"
                self._append_log("ERRORE: " + msg)
                self.after(0, lambda m=msg: messagebox.showerror("Chrome", m))
                return

            if self._stop_event.is_set():
                return

            pd = detect_page_type(drv)
            if pd.kind == "pren":
                self._append_log("Pagina rilevata: PRENOTAZIONI")
                self._run_pren_entry(drv)
            elif pd.kind == "lista":
                self._append_log("Pagina rilevata: LISTA REVISIONI")
                self._run_lista(drv)
            else:
                self._append_log(f"Pagina rilevata: sconosciuta ({pd.reason})")
                self.after(0, lambda: messagebox.showerror(
                    "Pagina",
                    "Non riconosco la pagina.\nVai su 'Prenotazione Fuori Sede' oppure 'Revisione Veicolo Fuori Sede'."
                ))
                return

        finally:
            self._progress_indeterminate(False)
            self.after(0, lambda: self.btn_start.configure(state="normal"))
            self.after(0, lambda: self.btn_stop.configure(state="disabled"))

    # ----------------------------- CSV utilities -----------------------------
    def _drop_first_empty_col(self, headers: List[str], rows: List[List[str]]) -> Tuple[List[str], List[List[str]]]:
        if not rows:
            return headers, rows

        def is_empty(x) -> bool:
            return (x is None) or (str(x).strip() == "")

        all_empty = True
        for r in rows:
            if not r:
                continue
            if not is_empty(r[0]):
                all_empty = False
                break

        if not all_empty:
            return headers, rows

        new_headers = headers[1:] if headers else headers
        new_rows = [r[1:] if r else r for r in rows]
        return new_headers, new_rows

    def _write_csv(self, path: str, headers: List[str], rows: List[List[str]]):
        _safe_makedirs(os.path.dirname(path))
        headers, rows = self._drop_first_empty_col(headers, rows)
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=CSV_DELIMITER)
            if headers:
                w.writerow(headers)
            for r in rows:
                w.writerow(r)

    # ----------------------------- LISTA (unchanged behavior) -----------------------------
    def _run_lista(self, drv):
        if self._stop_event.is_set():
            return

        from extraction.driver_utils import wait_table_ready
        from extraction.lista_extractor import extract_all as extract_lista

        try:
            wait_table_ready(drv, table_sel="#listTable")
        except Exception:
            self.after(0, lambda: messagebox.showerror("Lista", "Tabella non trovata (#listTable)."))

            return

        self._append_log("Estrazione LISTA in corso...")
        self._progress_indeterminate(True, "Estrazione LISTA in corso…")

        rows, headers = extract_lista(drv, log=self._append_log, prefetch=True)

        self._progress_indeterminate(False)

        if self._stop_event.is_set():
            return

        if not rows:
            self.after(0, lambda: messagebox.showinfo("Lista", "Nessuna riga estratta."))
            return

        fname = self._build_filename_from_rows("LISTA", rows, headers)
        out_path = os.path.join(self.download_dir, fname)

        self._write_csv(out_path, headers, rows)

        self._set_progress(1, 1)
        self._append_log(f"CSV salvato: {out_path}")
        self.after(0, lambda p=out_path: messagebox.showinfo("OK", f"File salvato:\n{p}"))

    # ----------------------------- PRENOTAZIONI -----------------------------
    def _run_pren_entry(self, drv) -> None:
        # PREN:
        # - If UMC + Data(da/a) are filled on the portal -> extract day-by-day for that UMC over that range.
        # - If they are empty -> MASSIVA by Regione (dropdown) -> day-by-day for all UMC in the selected region.
        # - Otherwise -> error.

        umc_val, d0, d1, any_filled = self._read_prefilled_pren(drv)

        if any_filled:
            if not (umc_val and d0 and d1):
                self._ui_info("PREN", "Impossibile estrarre: lascia i campi vuoti o compilali con UMC e date.")
                return

            if d1 < d0:
                self._ui_info("PREN", "Intervallo date non valido: 'Data (a)' è precedente a 'Data (da)'.")
                return

            # Force day-by-day extraction even if a table is already visible
            self._append_log(f"UMC: {umc_val}")
            data = self._run_pren_prefilled_range(drv, umc_val, d0, d1)

            out = self._write_csv(
                prefix="PREN",
                umc=umc_val,
                date_from=d0,
                date_to=d1,
                headers=data.headers,
                rows=data.rows,
            )
            self._append_log(f"CSV salvato: {out}")
            self._ui_done(out, total_rows=len(data.rows))
            return

        # MASSIVA
        params = self._ui_call(self._ask_massiva_params_dropdown)
        if not params:
            self._append_log("Massiva annullata.")
            return

        self._append_log("Prenotazioni senza tabella: avvio MASSIVA")
        self._run_pren_massiva(drv, params.region, params.month, params.year)

    def _run_pren_single(self, drv):
        from extraction.prenotazioni_extractor import extract_all as extract_pren

        self._append_log("Estrazione PRENOTAZIONI in corso...")
        self._progress_indeterminate(True, "Estrazione PRENOTAZIONI in corso…")

        rows, headers = extract_pren(drv, log=self._append_log, prefetch=False)

        self._progress_indeterminate(False)

        if self._stop_event.is_set():
            return

        if not rows:
            self.after(0, lambda: messagebox.showinfo("Prenotazioni", "Nessuna riga estratta."))
            return

        fname = self._build_filename_from_rows("PREN", rows, headers)
        out_path = os.path.join(self.download_dir, fname)

        self._write_csv(out_path, headers, rows)

        self._set_progress(1, 1)
        self._append_log(f"CSV salvato: {out_path}")
        self.after(0, lambda p=out_path: messagebox.showinfo("OK", f"File salvato:\n{p}"))

    # ---------- Massiva dialog ----------
    def _ask_massiva_params_dropdown(self) -> Optional[Tuple[str, int, int]]:
        regions = sorted(self.umc_by_region.keys()) if self.umc_by_region else []
        if not regions:
            messagebox.showerror("Massiva PREN", "Manca umc_by_region.json oppure è vuoto.")
            return None

        mesi = [
            ("01", "Gennaio"), ("02", "Febbraio"), ("03", "Marzo"), ("04", "Aprile"),
            ("05", "Maggio"), ("06", "Giugno"), ("07", "Luglio"), ("08", "Agosto"),
            ("09", "Settembre"), ("10", "Ottobre"), ("11", "Novembre"), ("12", "Dicembre"),
        ]

        win = tk.Toplevel(self)
        win.title("Massiva PREN")
        win.transient(self.winfo_toplevel())
        win.grab_set()

        ttk.Label(win, text="Regione:").grid(row=0, column=0, sticky="w", padx=10, pady=(12, 6))
        cb_r = ttk.Combobox(win, values=regions, state="readonly", width=30)
        cb_r.grid(row=0, column=1, padx=10, pady=(12, 6))
        cb_r.current(0)

        ttk.Label(win, text="Mese:").grid(row=1, column=0, sticky="w", padx=10, pady=6)
        cb_m = ttk.Combobox(win, values=[f"{n} - {name}" for n, name in mesi], state="readonly", width=30)
        cb_m.grid(row=1, column=1, padx=10, pady=6)
        cb_m.current(max(0, datetime.now().month - 1))

        ttk.Label(win, text="Anno:").grid(row=2, column=0, sticky="w", padx=10, pady=6)
        spin_y = ttk.Spinbox(win, from_=2000, to=2100, width=10)
        spin_y.grid(row=2, column=1, sticky="w", padx=10, pady=6)
        spin_y.set(str(datetime.now().year))

        res: Dict[str, Any] = {"val": None}

        def ok():
            try:
                region = cb_r.get().strip().upper()
                m_str = cb_m.get().split("-")[0].strip()
                month = int(m_str)
                year = int(str(spin_y.get()).strip())
                res["val"] = (region, month, year)
                win.destroy()
            except Exception as e:
                messagebox.showerror("Massiva PREN", str(e), parent=win)

        def cancel():
            res["val"] = None
            win.destroy()

        btns = ttk.Frame(win)
        btns.grid(row=3, column=0, columnspan=2, pady=(10, 12))
        ttk.Button(btns, text="OK", command=ok).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="Annulla", command=cancel).pack(side="left")

        _center_window(win)
        win.wait_window()
        return res["val"]

    # ---------- DOM interaction ----------
    def _find_pren_inputs(self, drv):
        umc = da = a = None

        xps = [
            ("UMC", "//input[contains(translate(@name,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'umc') or contains(translate(@id,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'umc')]"),
            ("DA", "//input[(contains(translate(@name,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'data') and contains(translate(@name,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'da')) or (contains(translate(@id,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'data') and contains(translate(@id,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'da'))]"),
            ("A", "//input[(contains(translate(@name,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'data') and (translate(@name,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')='a' or contains(translate(@name,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),' a'))) or (contains(translate(@id,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'data') and (translate(@id,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')='a' or contains(translate(@id,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),' a')))]"),
            ("UMC", "//label[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'umc')]/following::input[1]"),
            ("DA", "//*[contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'data') and contains(translate(.,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'da')]/following::input[1]"),
        ]

        for tag, xp in xps:
            try:
                el = drv.find_element(By.XPATH, xp)
            except Exception:
                continue
            if not el.is_displayed():
                continue
            if tag == "UMC" and umc is None:
                umc = el
            elif tag == "DA" and da is None:
                da = el
            elif tag == "A" and a is None:
                a = el
            if umc and da and a:
                break

        # Final fallback: pick first 3 visible text inputs
        if not (umc and da and a):
            try:
                ins = [e for e in drv.find_elements(By.CSS_SELECTOR, "input") if e.is_displayed()]
                texts = [e for e in ins if (e.get_attribute("type") or "").lower() in ("text", "")]

                if len(texts) >= 3:
                    umc = umc or texts[0]
                    da = da or texts[1]
                    a = a or texts[2]
            except Exception:
                pass

        return umc, da, a



    def _read_prefilled_pren(self, drv):
        """Return (umc, d0, d1, any_filled)."""
        umc_el, da_el, a_el = self._find_pren_inputs(drv)

        def _val(el):
            try:
                return (el.get_attribute("value") or "").strip()
            except Exception:
                return ""

        umc = _val(umc_el).upper()
        da = _val(da_el)
        a = _val(a_el)

        any_filled = bool(umc or da or a)

        def _parse(s):
            s = (s or "").strip()
            if not s:
                return None
            try:
                return datetime.strptime(s, "%d/%m/%Y").date()
            except Exception:
                return None

        d0 = _parse(da)
        d1 = _parse(a)

        return (umc if umc else None), d0, d1, any_filled

    @staticmethod
    def _normalize_table(headers, rows):
        headers = list(headers or [])
        rows = list(rows or [])

        # Drop first column if header is empty or looks like selection column
        if headers and (not str(headers[0]).strip() or str(headers[0]).strip().lower() in {"sel.", "sel", "selez.", "selezione"}):
            headers = headers[1:]
            cleaned = []
            for r in rows:
                if isinstance(r, (list, tuple)) and len(r) >= 1:
                    cleaned.append(list(r)[1:])
                else:
                    cleaned.append(r)
            rows = cleaned

        return headers, rows

    def _set_inputs_for_day(self, drv, umc_in, da_in, a_in, umc: str, d: date) -> bool:
        """Set UMC + (da/a) to same day using current inputs."""
        return self._ensure_inputs_values(drv, umc_in, da_in, a_in, umc, d)

    def _set_pren_fields_safe(self, drv, umc: str, d: date) -> bool:
        """Try set fields + click search; if fails do recovery and retry (quiet)."""
        umc_in, da_in, a_in = self._find_pren_inputs(drv)
        if not (umc_in and da_in and a_in):
            return False

        if self._set_inputs_for_day(drv, umc_in, da_in, a_in, umc, d) and self._click_search_pren(drv):
            return True

        # Recovery once
        if self._recover_pren(drv):
            umc_in, da_in, a_in = self._find_pren_inputs(drv)
            if not (umc_in and da_in and a_in):
                return False
            if self._set_inputs_for_day(drv, umc_in, da_in, a_in, umc, d) and self._click_search_pren(drv):
                return True

        return False
    def _set_input(self, drv, el, value: str):
        try:
            drv.execute_script(
                "arguments[0].focus();arguments[0].value=arguments[1];"
                "arguments[0].dispatchEvent(new Event('input',{bubbles:true}));"
                "arguments[0].dispatchEvent(new Event('change',{bubbles:true}));",
                el, value
            )
            try:
                el.send_keys(Keys.TAB)
            except Exception:
                pass
        except Exception:
            el.click()
            el.send_keys(Keys.CONTROL, "a")
            el.send_keys(Keys.BACKSPACE)
            el.send_keys(value)
            el.send_keys(Keys.TAB)

    def _ensure_inputs_values(self, drv, umc_in, da_in, a_in, umc: str, d: date) -> bool:
        target_d = d.strftime("%d/%m/%Y")
        try:
            self._set_input(drv, umc_in, umc)
            self._set_input(drv, da_in, target_d)
            self._set_input(drv, a_in, target_d)

            ok = (
                (target_d in (da_in.get_attribute("value") or "")) and
                (target_d in (a_in.get_attribute("value") or ""))
            )
            return ok
        except Exception:
            return False

    def _find_search_button(self, drv):
        xps = [
            "//input[contains(translate(@value,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'ricerca') and contains(translate(@value,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'pren')]",
            "//button[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'ricerca') and contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'pren')]",
            "//input[@type='submit' and contains(translate(@value,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'ricerca')]",
            "//button[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'ricerca')]",
        ]
        for xp in xps:
            try:
                el = drv.find_element(By.XPATH, xp)
                if el.is_displayed() and el.is_enabled():
                    return el
            except Exception:
                continue
        return None

    def _click_search_pren(self, drv) -> bool:
        el = self._find_search_button(drv)
        if not el:
            return False
        try:
            drv.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
            time.sleep(0.1)
            el.click()
            return True
        except Exception:
            try:
                drv.execute_script("arguments[0].click();", el)
                return True
            except Exception:
                return False

    def _wait_pren_state(self, drv, timeout=6) -> str:
        target = "nessun elemento presente in archivio"
        end = time.time() + timeout
        while time.time() < end:
            if self._stop_event.is_set():
                return "stop"
            try:
                t = drv.find_elements(By.CSS_SELECTOR, "#listTable")
                if t and t[0].is_displayed():
                    return "table"
            except Exception:
                pass
            try:
                body = (drv.find_element(By.TAG_NAME, "body").text or "").lower()
                if target in body:
                    return "empty"
            except Exception:
                pass
            time.sleep(0.25)
        return "timeout"

    def _table_has_day(self, drv, d: date, max_rows: int = 25) -> bool:
        target = d.strftime("%d/%m/%Y")
        try:
            table = drv.find_element(By.CSS_SELECTOR, "#listTable")
            rows = table.find_elements(By.CSS_SELECTOR, "tbody tr")
            for tr in rows[:max_rows]:
                if target in (tr.text or ""):
                    return True
        except Exception:
            return False
        return False

    def _recover_pren(self, drv) -> bool:
        try:
            drv.get(PREN_SEARCH_URL)
            time.sleep(1.2)
            return True
        except Exception:
            return False

    def _run_pren_massiva(self, drv, region: str, month: int, year: int):
        umcs = self.umc_by_region.get(region, [])
        if not umcs:
            self.after(0, lambda: messagebox.showerror("Massiva PREN", f"Nessuna UMC trovata per regione: {region}"))
            return

        d0, d1 = _month_range(month, year)

        # exclude Sundays
        days: List[date] = []
        cur = d0
        while cur <= d1:
            if cur.weekday() != 6:
                days.append(cur)
            cur += timedelta(days=1)

        self._total = max(1, len(days) * len(umcs))
        self._done = 0
        self._set_progress(0, self._total)

        from extraction.driver_utils import wait_table_ready
        from extraction.prenotazioni_extractor import extract_all as extract_pren

        for umc in umcs:
            if self._stop_event.is_set():
                self._append_log("⛔ Interrotto durante massiva.")
                return

            self._append_log(f"UMC: {umc}")
            all_rows: List[List[str]] = []
            headers: List[str] = []

            umc_in, da_in, a_in = self._find_pren_inputs(drv)
            if not (umc_in and da_in and a_in):
                self._append_log("⚠️ Campi non trovati: recovery pagina PREN…")
                if self._recover_pren(drv):
                    umc_in, da_in, a_in = self._find_pren_inputs(drv)

            if not (umc_in and da_in and a_in):
                self.after(0, lambda: messagebox.showerror("Massiva PREN", "Campi UMC/Data non trovati nella pagina PREN."))
                return

            for d in days:
                if self._stop_event.is_set():
                    self._append_log("⛔ Interrotto durante massiva.")
                    return

                self._append_log(f"  Giorno {d.strftime('%d/%m/%Y')}")
                ok_inputs = self._ensure_inputs_values(drv, umc_in, da_in, a_in, umc, d)

                if not ok_inputs:
                    if self._recover_pren(drv):
                        umc_in, da_in, a_in = self._find_pren_inputs(drv)
                        if umc_in and da_in and a_in:
                            ok_inputs = self._ensure_inputs_values(drv, umc_in, da_in, a_in, umc, d)

                if not ok_inputs:
                    self._append_log("    ❌ Campi ancora non impostati: salto il giorno (evito duplicati).")
                    self._done += 1
                    self._set_progress(self._done, self._total)
                    continue

                if not self._click_search_pren(drv):
                    self._append_log("    ❌ bottone ricerca prenotazione non trovato.")
                    self._done += 1
                    self._set_progress(self._done, self._total)
                    continue

                state = self._wait_pren_state(drv, timeout=6)
                if state == "empty":
                    self._append_log("    Nessun 'Elemento': fine.")
                    self._done += 1
                    self._set_progress(self._done, self._total)
                    continue

                if state in ("timeout", "stop"):
                    self._append_log("    Timeout/Stop: skip.")
                    self._done += 1
                    self._set_progress(self._done, self._total)
                    continue

                try:
                    wait_table_ready(drv, table_sel="#listTable")
                except Exception:
                    self._append_log("    Tabella non pronta: skip.")
                    self._done += 1
                    self._set_progress(self._done, self._total)
                    continue

                if not self._table_has_day(drv, d):
                    self._append_log("    ⚠️ Risultati non aggiornati (stessa pagina). Refresh e riprovo…")
                    try:
                        drv.refresh()
                        time.sleep(1.0)
                        umc_in, da_in, a_in = self._find_pren_inputs(drv)
                        if umc_in and da_in and a_in and self._ensure_inputs_values(drv, umc_in, da_in, a_in, umc, d):
                            if self._click_search_pren(drv):
                                wait_table_ready(drv, table_sel="#listTable")
                    except Exception:
                        pass

                if not self._table_has_day(drv, d):
                    self._append_log("    ❌ Pagina ancora non aggiornata: skip (evito duplicati).")
                    self._done += 1
                    self._set_progress(self._done, self._total)
                    continue

                rows_day, headers_day = extract_pren(drv, log=self._append_log, prefetch=False)
                if headers_day and not headers:
                    headers = headers_day
                if rows_day:
                    all_rows.extend(rows_day)

                self._done += 1
                self._set_progress(self._done, self._total)

            out_name = _sanitize_filename(f"PREN {umc} {_fmt_dd_mm(d0)} - {_fmt_dd_mm(d1)} {year}.csv")
            out_path = os.path.join(self.download_dir, out_name)
            if all_rows:
                self._write_csv(out_path, headers, all_rows)
                self._append_log(f"CSV salvato: {out_path}")
            else:
                self._append_log("Nessuna riga per questa UMC: non creo CSV.")

            counts[umc] = len(all_rows)

        self.after(0, lambda: messagebox.showinfo("Massiva PREN", "Completato."))

    # ----------------------------- file name builder (shared) -----------------------------


    def _find_date_column_index(self, headers: List[str]) -> Optional[int]:
        if not headers:
            return None
        low = [h.lower() for h in headers]
        avoid = ["limite", "scaden", "termine"]

        for i, h in enumerate(low):
            if "data" in h and not any(a in h for a in avoid):
                return i
        return None

    def _build_filename_from_rows(self, tipo: str, rows: List[List[str]], headers: List[str]) -> str:
        tipo = tipo.upper()
        prov = "SENZA_UMC"
        if rows and rows[0]:
            prov = (rows[0][0] or "").strip() or prov

        col_idx = self._find_date_column_index(headers)
        dates: List[date] = []

        if col_idx is not None:
            for r in rows:
                if col_idx < len(r):
                    d = _parse_ddmmyyyy_any(r[col_idx])
                    if d:
                        dates.append(d)

        if dates:
            dmin, dmax = min(dates), max(dates)
            name = f"{tipo} {prov} {_fmt_dd_mm(dmin)} - {_fmt_dd_mm(dmax)} {dmax.year}.csv"
        else:
            name = f"{tipo} {prov}.csv"
        return _sanitize_filename(name)
