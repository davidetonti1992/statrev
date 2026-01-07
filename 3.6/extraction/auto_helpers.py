# extraction/auto_helpers.py
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime, date
from calendar import monthrange
from typing import Optional, Tuple

import tkinter as tk

from selenium.webdriver.common.by import By


def safe_makedirs(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def sanitize_filename(value: str) -> str:
    bad = '<>:"/\\|?*\n\r\t'
    for ch in bad:
        value = value.replace(ch, " ")
    return " ".join(value.split()).strip()


def parse_ddmmyyyy_any(value: str) -> Optional[date]:
    value = (value or "").strip()
    match = re.search(r"(\d{2}[/-]\d{2}[/-]\d{2,4})", value)
    if not match:
        return None
    ds = match.group(1).replace("-", "/")
    parts = ds.split("/")
    if len(parts) == 3 and len(parts[2]) == 2:
        parts[2] = "20" + parts[2]
        ds = "/".join(parts)
    try:
        return datetime.strptime(ds, "%d/%m/%Y").date()
    except Exception:
        return None


def fmt_dd_mm(value: date) -> str:
    return value.strftime("%d_%m")


def month_range(month: int, year: int) -> Tuple[date, date]:
    last = monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last)


def center_window(win: tk.Toplevel) -> None:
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
