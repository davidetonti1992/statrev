# tabs/prenotazioni_tab.py
import os
import csv
import tkinter as tk
from tkinter import ttk, messagebox

from path_utils import DOWNLOAD_DIR
from config import CSV_DELIMITER, PREFETCH_DEFAULT, PORTALE_URL
from ui_theme import COLORS
from data.provinces import PROVINCE, MONTHS, YEARS, filter_province
from data.naming import pren_name
import chrome_session
from extraction.driver_utils import wait_table_ready
from extraction.prenotazioni_extractor import extract_all


class PrenotazioniTab(ttk.Frame):
    def __init__(self, master, log_fn, *args, **kw):
        super().__init__(master, *args, **kw)
        self.log = log_fn
        self.prefetch_var = tk.BooleanVar(value=PREFETCH_DEFAULT)
        self._build_ui()

    # ----------------------------- UI -----------------------------
    def _build_ui(self):
        # ===== Nome file (una sola riga: Filtro, Provincia, Mese, Anno) =====
        top = ttk.Labelframe(self, text="Nome file", style="TLabelframe")
        top.pack(fill="x", pady=(6, 6))
        row = ttk.Frame(top, style="Card.TFrame"); row.pack(fill="x", padx=8, pady=8)

        # Filtro
        ttk.Label(row, text="Filtro:", style="TLabel").pack(side="left")
        self.filter_entry = ttk.Entry(row, width=18)
        self.filter_entry.pack(side="left", padx=(6, 12))
        self.filter_entry.bind("<KeyRelease>", self._on_filter_change)

        # Provincia
        ttk.Label(row, text="Provincia:", style="TLabel").pack(side="left")
        self.prov_var = tk.StringVar()
        self.prov_combo = ttk.Combobox(row, textvariable=self.prov_var,
                                       values=PROVINCE, state="readonly", width=26)
        self.prov_combo.pack(side="left", padx=(6, 12))
        self.prov_combo.set("")

        # Mese
        ttk.Label(row, text="Mese:", style="TLabel").pack(side="left")
        self.mese_var = tk.StringVar()
        self.mese_combo = ttk.Combobox(row, textvariable=self.mese_var,
                                       values=[m for m, _ in MONTHS],
                                       state="readonly", width=18)
        self.mese_combo.pack(side="left", padx=(6, 12))
        self.mese_combo.set("")

        # Anno
        ttk.Label(row, text="Anno:", style="TLabel").pack(side="left")
        self.anno_var = tk.StringVar()
        self.anno_combo = ttk.Combobox(row, textvariable=self.anno_var,
                                       values=YEARS, state="readonly", width=10)
        self.anno_combo.pack(side="left", padx=(6, 0))
        self.anno_combo.set("")

        # ===== Barra pulsanti (come in Elaborazione: riga unica) =====
        btns = ttk.Frame(self); btns.pack(fill="x", pady=(0, 6))
        self.start_btn = ttk.Button(btns, text="Avvia estrazione",
                                    style="Accent.TButton", command=self._start)
        self.start_btn.pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="Nuova estrazione",
                   command=self._reset_fields).pack(side="left")

        # ===== Estrazione (checkbox + log) =====
        box = ttk.Labelframe(self, text="Estrazione", style="TLabelframe")
        box.pack(fill="both", expand=True)
        inner = ttk.Frame(box, style="Card.TFrame")
        inner.pack(fill="both", expand=True, padx=8, pady=8)

        toprow = ttk.Frame(inner); toprow.pack(fill="x")
        ttk.Checkbutton(toprow, text="Preapertura scheda successiva",
                        variable=self.prefetch_var).pack(side="left")

        self.logbox = tk.Text(inner, height=12, bg="white", fg=COLORS["text"])
        self.logbox.pack(fill="both", expand=True, pady=(6, 0))
        self._append_log("Pronto.")

    # ---------------------------- helpers ----------------------------
    def _append_log(self, msg):
        try:
            self.logbox.insert("end", f"{msg}\n")
            self.logbox.see("end")
            # Mantiene reattiva la finestra durante le operazioni lunghe
            self.update_idletasks()
            self.update()
        except Exception:
            # In caso di problemi con la GUI, non blocco l'estrazione
            pass
        # Log su console (main)
        self.log(msg)

    def _on_filter_change(self, _e=None):
        vals = filter_province(self.filter_entry.get())
        current = self.prov_var.get()
        self.prov_combo["values"] = vals
        if current not in vals:
            self.prov_combo.set("")

    def _reset_fields(self):
        self.filter_entry.delete(0, "end")
        self.prov_combo.set("")
        self.mese_combo.set("")
        self.anno_combo.set("")
        self._append_log("Campi azzerati. Pronto a nuova estrazione.")

    # ----------------------------- run -----------------------------
    def _start(self):
        prov = self.prov_var.get().strip()
        mese = self.mese_var.get().strip()
        anno = self.anno_var.get().strip()
        if not (prov and mese and anno):
            messagebox.showwarning("Campi mancanti", "Seleziona Provincia, Mese e Anno.")
            return

        # Chrome (sessione unica)
        if not chrome_session.is_alive():
            try:
                chrome_session.open(download_dir=DOWNLOAD_DIR, homepage=PORTALE_URL)
            except Exception as e:
                messagebox.showerror("Chrome", f"Impossibile avviare Chrome:\n{e}")
                return

        drv = chrome_session.get_driver()
        try:
            wait_table_ready(drv, table_sel="#listTable")
        except Exception:
            messagebox.showerror("Pagina", "Tabella non trovata. Vai su PRENOTAZIONI (id='listTable').")
            return

        self._append_log("Estrazione Prenotazioni (JavaScript) in corso…")
        rows, headers = extract_all(
            drv, log=self._append_log, prefetch=self.prefetch_var.get(), table_sel="#listTable"
        )
        self._append_log(f"Righe estratte: {len(rows)}")

        fname = pren_name(prov, mese, anno)
        path = os.path.join(DOWNLOAD_DIR, fname)
        try:
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f, delimiter=CSV_DELIMITER)
                w.writerow(headers)
                w.writerows(rows)
            self._append_log(f"CSV salvato: {path}")
            messagebox.showinfo("Completato",
                                f"Estrazione completata.\nTotale righe: {len(rows)}\n\nFile:\n{path}")
        except Exception as e:
            messagebox.showerror("Salvataggio", f"Errore salvataggio CSV:\n{e}")
