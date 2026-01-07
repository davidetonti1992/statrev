# tabs/auto_tab.py
from __future__ import annotations

import os
import csv
import json
import time
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta, date
from calendar import monthrange
from typing import Optional, List, Tuple, Dict

import tkinter as tk
from tkinter import ttk, messagebox, simpledialog

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys

import chrome_session  # deve esporre ensure_on(), get_driver(), is_alive(), close()

# URL che "resetta" il menu revisioni/prenotazioni (come mi hai indicato)
PORTALE_MENU_URL = "https://www.ilportaledellautomobilista.it/revisioni/menu/LoadMenu_execute.action"


# ------------------------------ utils ------------------------------

def _safe_makedirs(p: str) -> None:
    os.makedirs(p, exist_ok=True)


def _sanitize_filename(s: str) -> str:
    bad = '<>:"/\\|?*\n\r\t'
    for ch in bad:
        s = s.replace(ch, " ")
    return " ".join(s.split()).strip()


def _parse_ddmmyyyy(s: str) -> Optional[date]:
    s = (s or "").strip()
    try:
        return datetime.strptime(s, "%d/%m/%Y").date()
    except Exception:
        return None


def _fmt_ddmmyyyy(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _fmt_dd_mm(d: date) -> str:
    return d.strftime("%d_%m")


def _month_range(m: int, y: int) -> Tuple[date, date]:
    last = monthrange(y, m)[1]
    return date(y, m, 1), date(y, m, last)


@dataclass
class PageDetect:
    kind: str  # "pren" | "lista" | "unknown"
    reason: str


def detect_page(driver) -> PageDetect:
    """
    Detect robusto: LISTA prima (titolo vero o url), poi PREN (bottone ricerca).
    Evita falsi positivi dal menu laterale.
    """
    url = ""
    try:
        url = (driver.current_url or "").lower()
    except Exception:
        pass

    # LISTA via URL (se presente)
    if any(k in url for k in ("revisioneeffettuata", "pagingrevisione", "operazionitecniche")):
        return PageDetect("lista", "url")

    # Titolo vero in pagina (h1/h2)
    try:
        for t in driver.find_elements(By.XPATH, "//h1|//h2"):
            txt = (t.text or "").strip().lower()
            if "revisione veicolo fuori sede" in txt:
                return PageDetect("lista", "title")
    except Exception:
        pass

    # PREN: bottone "RICERCA PRENOTAZIONE"
    try:
        btns = driver.find_elements(
            By.XPATH,
            "//input[contains(translate(@value,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'ricerca prenotazione')]"
            " | //button[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'ricerca prenotazione')]"
        )
        if btns:
            return PageDetect("pren", "button")
    except Exception:
        pass

    # fallback testo body (meno affidabile)
    try:
        body = (driver.find_element(By.TAG_NAME, "body").text or "").lower()
        if "revisione veicolo fuori sede" in body:
            return PageDetect("lista", "body")
        if "prenotazione fuori sede" in body:
            return PageDetect("pren", "body")
    except Exception:
        pass

    return PageDetect("unknown", "no_match")


# ------------------------------ AutoTab ------------------------------

class AutoTab(ttk.Frame):
    def __init__(self, master, log_fn=None, base_dir: Optional[str] = None):
        super().__init__(master)
        self.log_fn = log_fn or (lambda s: None)

        self.base_dir = base_dir or os.getcwd()
        self.download_dir = os.path.join(self.base_dir, "download")
        self.temp_dir = os.path.join(self.base_dir, "temp")
        _safe_makedirs(self.download_dir)
        _safe_makedirs(self.temp_dir)

        # stop/thread
        self._stop_event = threading.Event()
        self._worker: Optional[threading.Thread] = None

        # progress
        self._t0: Optional[float] = None
        self._done = 0
        self._total = 1

        # mapping regione -> lista UMC (nome completo)
        self.umc_by_region: Dict[str, List[str]] = self._load_umc_by_region()

        self._build_ui()
        self._append_log("Pronto.")

    # ---------------- UI ----------------
    def _build_ui(self):
        btnrow = ttk.Frame(self)
        btnrow.pack(anchor="w", padx=8, pady=(8, 4))

        self.btn_start = ttk.Button(
            btnrow, text="Avvia estrazione", style="Accent.TButton", command=self._start
        )
        self.btn_start.pack(side="left", padx=(0, 6))

        self.btn_stop = ttk.Button(
            btnrow, text="STOP", command=self._stop, state="disabled"
        )
        self.btn_stop.pack(side="left")

        self.prog = ttk.Progressbar(self, mode="determinate")
        self.prog.pack(fill="x", padx=8, pady=(6, 2))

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
            self.prog["maximum"] = total
            self.prog["value"] = done
            self.lbl.config(text=f"Avanzamento: {pct}% - Tempo rimanente: {eta}")
        self.after(0, _do)

    # ---------------- start/stop ----------------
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

    # compatibilità con versioni precedenti
    def _run_extraction(self):
        return self._run()

    # ---------------- main worker ----------------
    def _run(self):
        try:
            try:
                chrome_session.ensure_on(download_dir=self.download_dir, homepage=PORTALE_MENU_URL)
                drv = chrome_session.get_driver()
                if drv is None:
                    raise RuntimeError("Driver non disponibile.")
            except Exception as e:
                msg = f"Impossibile avviare/agganciare Chrome:\n{e}"
                self._append_log("ERRORE: " + msg)
                self.after(0, lambda m=msg: messagebox.showerror("Chrome", m))
                return

            self._append_log("Chrome avviato e posizionato sul Portale.")

            if self._stop_event.is_set():
                self._append_log("Interrotto.")
                return

            pd = detect_page(drv)
            self._append_log(f"Pagina rilevata: {pd.kind} ({pd.reason})")

            if pd.kind == "lista":
                self._run_lista_fast(drv)
            elif pd.kind == "pren":
                self._run_pren_entry(drv)
            else:
                self.after(0, lambda: messagebox.showerror("Pagina", "Non riconosco la pagina. Vai su Prenotazioni o Lista."))
                return

        finally:
            self.after(0, lambda: self.btn_start.configure(state="normal"))
            self.after(0, lambda: self.btn_stop.configure(state="disabled"))

    # ---------------- load UMC mapping ----------------
    def _load_umc_by_region(self) -> Dict[str, List[str]]:
        candidates = [
            os.path.join(self.base_dir, "umc_by_region.json"),
            os.path.join(os.path.dirname(__file__), "umc_by_region.json"),
        ]
        for p in candidates:
            try:
                if os.path.exists(p):
                    with open(p, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    out = {}
                    for k, v in data.items():
                        if isinstance(v, list):
                            out[str(k).strip().upper()] = [str(x).strip() for x in v if str(x).strip()]
                    return out
            except Exception:
                continue
        return {}

    def _ask_massiva_params(self) -> Optional[Tuple[str, int, int]]:
        region = simpledialog.askstring("Massiva", "Regione da estrarre (es. LOMBARDIA):", parent=self)
        if not region:
            return None
        region = region.strip().upper()

        m = simpledialog.askinteger("Massiva", "Mese (1-12):", parent=self, minvalue=1, maxvalue=12)
        if not m:
            return None

        y = simpledialog.askinteger("Massiva", "Anno (es. 2025):", parent=self, minvalue=2000, maxvalue=2100)
        if not y:
            return None

        return region, int(m), int(y)

    # ---------------- common DOM helpers ----------------
    def _table_element(self, drv):
        for sel in ("#listTable", "#lisTable", "table#listTable", "table#lisTable"):
            try:
                els = drv.find_elements(By.CSS_SELECTOR, sel)
                for el in els:
                    if el.is_displayed():
                        return el
            except Exception:
                pass
        try:
            tables = drv.find_elements(By.CSS_SELECTOR, "table")
            for t in tables:
                if t.is_displayed():
                    return t
        except Exception:
            pass
        return None

    def _table_signature(self, table) -> str:
        try:
            rows = table.find_elements(By.CSS_SELECTOR, "tr")
            if not rows:
                return "empty"
            top = (rows[0].text or "").strip()
            bot = (rows[-1].text or "").strip()
            return f"{len(rows)}|{top}|{bot}"
        except Exception:
            return "err"

    def _extract_table(self, table) -> Tuple[List[str], List[List[str]]]:
        headers: List[str] = []
        rows_out: List[List[str]] = []

        try:
            ths = table.find_elements(By.CSS_SELECTOR, "thead th")
            if ths:
                headers = [t.text.strip() or f"COL_{i+1}" for i, t in enumerate(ths)]
        except Exception:
            pass

        try:
            trs = table.find_elements(By.CSS_SELECTOR, "tbody tr")
            if not trs:
                trs = table.find_elements(By.CSS_SELECTOR, "tr")
            for tr in trs:
                tds = tr.find_elements(By.CSS_SELECTOR, "td")
                if not tds:
                    continue
                rows_out.append([td.text.strip() for td in tds])
        except Exception:
            pass

        if not headers and rows_out:
            n = max(len(r) for r in rows_out)
            headers = [f"COL_{i+1}" for i in range(n)]

        return headers, rows_out

    def _click_next(self, drv) -> bool:
        try:
            el = drv.find_element(By.PARTIAL_LINK_TEXT, "Successivo")
            if el.is_displayed() and el.is_enabled():
                el.click()
                return True
        except Exception:
            pass
        try:
            el = drv.find_element(By.XPATH, "//input[contains(@value,'Successivo') or contains(@value,'SUCCESSIVO')]")
            if el.is_displayed() and el.is_enabled():
                el.click()
                return True
        except Exception:
            pass
        return False

    # ---------------- LISTA (fast with 2 tabs) ----------------
    def _ensure_second_tab_clone(self, drv) -> Tuple[str, str]:
        handles = drv.window_handles
        if len(handles) >= 2:
            return handles[0], handles[1]
        drv.execute_script("window.open(window.location.href, '_blank');")
        time.sleep(0.6)
        handles = drv.window_handles
        return handles[0], handles[1]

    def _run_lista_fast(self, drv):
        self._append_log("Estrazione LISTA revisioni (fast)...")

        tabA, tabB = self._ensure_second_tab_clone(drv)

        all_rows: List[List[str]] = []
        headers: List[str] = []

        drv.switch_to.window(tabA)
        time.sleep(0.2)

        prev_sig: Optional[str] = None
        page = 1

        self._total = 100
        self._done = 0
        self._set_progress(0, self._total)

        while True:
            if self._stop_event.is_set():
                self._append_log("⛔ Interrotto durante LISTA.")
                return

            drv.switch_to.window(tabA)
            time.sleep(0.2)

            table = self._table_element(drv)
            if not table:
                self._append_log("Tabella LISTA non trovata.")
                break

            sig = self._table_signature(table)
            if prev_sig is not None and sig == prev_sig:
                self._append_log("Ultima pagina uguale alla precedente: fine.")
                break
            prev_sig = sig

            h, rows = self._extract_table(table)
            if not headers and h:
                headers = h
            all_rows.extend(rows)

            self._append_log(f"LISTA pagina {page} - righe accumulate: {len(all_rows)}")

            drv.switch_to.window(tabB)
            time.sleep(0.2)

            ok = self._click_next(drv)
            if not ok:
                self._append_log("Nessun 'Successivo': fine.")
                break

            time.sleep(0.8)

            tabA, tabB = tabB, tabA
            page += 1

            self._done = min(self._done + 3, self._total)
            self._set_progress(self._done, self._total)

        out_path = os.path.join(self.download_dir, _sanitize_filename("LISTA.csv"))
        self._write_csv(out_path, headers, all_rows)
        self._set_progress(self._total, self._total)
        self._append_log(f"CSV salvato: {out_path}")
        self.after(0, lambda p=out_path: messagebox.showinfo("Completato", f"CSV salvato:\n{p}"))

    # ---------------- PRENOTAZIONI ----------------
    def _find_inputs_pren(self, drv):
        umc = da = a = None
        try:
            umc = drv.find_element(By.XPATH, "//label[contains(.,'UMC')]/following::input[1]")
        except Exception:
            pass
        try:
            da = drv.find_element(By.XPATH, "//*[contains(.,'Data (da)')]/following::input[1]")
        except Exception:
            pass
        try:
            a = drv.find_element(By.XPATH, "//*[contains(.,'Data (a)')]/following::input[1]")
        except Exception:
            pass
        return umc, da, a

    def _click_search_pren(self, drv) -> bool:
        try:
            el = drv.find_element(
                By.XPATH,
                "//input[contains(translate(@value,'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'ricerca prenotazione')]"
            )
            el.click()
            return True
        except Exception:
            pass
        try:
            el = drv.find_element(
                By.XPATH,
                "//button[contains(translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),'ricerca prenotazione')]"
            )
            el.click()
            return True
        except Exception:
            pass
        return False

    def _wait_day_state(self, drv, timeout=6) -> str:
        target = "nessun elemento presente in archivio"
        end = time.time() + timeout
        while time.time() < end:
            if self._stop_event.is_set():
                return "stop"
            try:
                t = self._table_element(drv)
                if t and t.is_displayed():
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

    def _set_input(self, el, value: str):
        try:
            el.click()
            el.send_keys(Keys.CONTROL, "a")
            el.send_keys(Keys.BACKSPACE)
            el.send_keys(value)
        except Exception:
            try:
                el.clear()
                el.send_keys(value)
            except Exception:
                pass

    def _run_pren_entry(self, drv):
        umc_in, da_in, a_in = self._find_inputs_pren(drv)
        if not (umc_in and da_in and a_in):
            self.after(0, lambda: messagebox.showerror("Prenotazioni", "Campi UMC/Data non trovati."))
            return

        umc = (umc_in.get_attribute("value") or "").strip()
        d0s = (da_in.get_attribute("value") or "").strip()
        d1s = (a_in.get_attribute("value") or "").strip()

        d0 = _parse_ddmmyyyy(d0s)
        d1 = _parse_ddmmyyyy(d1s)

        if (not umc) or (d0 is None) or (d1 is None):
            self._append_log("Campi vuoti: avvio MASSIVA (Regione/Mese/Anno).")
            params = self._ask_massiva_params()
            if not params:
                self._append_log("Massiva annullata.")
                return
            region, month, year = params
            self._run_pren_massiva(drv, umc_in, da_in, a_in, region, month, year)
            return

        self._append_log(f"Prenotazioni provincia: {umc} dal {d0s} al {d1s}")
        self._run_pren_for_umc(drv, umc, umc_in, da_in, a_in, d0, d1)

    def _run_pren_massiva(self, drv, umc_in, da_in, a_in, region: str, month: int, year: int):
        umcs = self.umc_by_region.get(region, [])
        if not umcs:
            self.after(0, lambda: messagebox.showerror("Massiva", f"Nessuna UMC trovata per regione: {region}"))
            return

        d0, d1 = _month_range(month, year)

        days = []
        cur = d0
        while cur <= d1:
            if cur.weekday() != 6:
                days.append(cur)
            cur += timedelta(days=1)

        self._total = max(1, len(days) * len(umcs))
        self._done = 0
        self._set_progress(0, self._total)

        for umc in umcs:
            if self._stop_event.is_set():
                self._append_log("⛔ Interrotto durante massiva.")
                return
            self._append_log(f"UMC: {umc}")
            self._set_input(umc_in, umc)
            self._run_pren_for_umc(drv, umc, umc_in, da_in, a_in, d0, d1, days_cache=days, massiva=True)

        self._append_log("Massiva completata.")

    def _run_pren_for_umc(
        self,
        drv,
        umc: str,
        umc_in,
        da_in,
        a_in,
        d0: date,
        d1: date,
        days_cache: Optional[List[date]] = None,
        massiva: bool = False,
    ):
        if days_cache is not None:
            days = list(days_cache)
        else:
            days = []
            cur = d0
            while cur <= d1:
                if cur.weekday() != 6:
                    days.append(cur)
                cur += timedelta(days=1)

        all_rows: List[List[str]] = []
        headers: List[str] = []

        for d in days:
            if self._stop_event.is_set():
                self._append_log("⛔ Interrotto durante prenotazioni.")
                return

            self._append_log(f"  Giorno {_fmt_ddmmyyyy(d)}")
            self._set_input(da_in, _fmt_ddmmyyyy(d))
            self._set_input(a_in, _fmt_ddmmyyyy(d))

            if not self._click_search_pren(drv):
                self._append_log("ERRORE: bottone ricerca non trovato.")
                return

            state = self._wait_day_state(drv, timeout=6)
            if state == "stop":
                return
            if state == "empty":
                self._append_log("    Nessun dato: skip.")
                self._done += 1
                self._set_progress(self._done, self._total)
                continue
            if state != "table":
                self._append_log("    Timeout: skip.")
                self._done += 1
                self._set_progress(self._done, self._total)
                continue

            prev_sig = None
            while True:
                if self._stop_event.is_set():
                    self._append_log("⛔ Interrotto durante paginazione.")
                    return
                table = self._table_element(drv)
                if not table:
                    break
                sig = self._table_signature(table)
                if prev_sig is not None and sig == prev_sig:
                    break
                h, rows = self._extract_table(table)
                if not headers and h:
                    headers = h
                all_rows.extend(rows)
                prev_sig = sig
                if not self._click_next(drv):
                    break
                time.sleep(0.6)

            self._done += 1
            self._set_progress(self._done, self._total)

        out_name = _sanitize_filename(f"PREN {umc} {_fmt_dd_mm(d0)} - {_fmt_dd_mm(d1)} {d1.year}.csv")
        out_path = os.path.join(self.download_dir, out_name)
        self._write_csv(out_path, headers, all_rows)
        self._append_log(f"CSV salvato: {out_path}")
        if not massiva:
            self.after(0, lambda p=out_path: messagebox.showinfo("Completato", f"CSV salvato:\n{p}"))

    # ---------------- csv ----------------
    def _write_csv(self, path: str, headers: List[str], rows: List[List[str]]):
        _safe_makedirs(os.path.dirname(path))
        if not headers and rows:
            n = max(len(r) for r in rows)
            headers = [f"COL_{i+1}" for i in range(n)]
        n = len(headers) if headers else 0
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f, delimiter=";")
            if headers:
                w.writerow(headers)
            for r in rows:
                if n:
                    rr = list(r) + [""] * (n - len(r))
                    w.writerow(rr[:n])
                else:
                    w.writerow(r)
