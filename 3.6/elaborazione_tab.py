# tabs/elaborazione_tab.py

import os
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter import font as tkfont
import csv

try:
    import pandas as pd
except Exception:
    pd = None


# -------------------- util: normalizza intestazioni --------------------
def _norm_col(name: str) -> str:
    if not isinstance(name, str):
        name = str(name or "")
    import re
    s = name.lower().strip()
    s = re.sub(r"[^0-9a-z]+", "", s)
    return s


# sinonimi -> canonici (tolleranti)
LISTA_SYNS = {
    "umc": {"umc"},
    "codimpresa": {"codimpresa", "codimp", "codiceimpresa", "cod impresa", "cod._impresa"},
    "tipoveicolo": {"tipoveicolo", "tipo veicolo", "tipo"},
    "targacic": {"targacic", "targa/cic", "targa", "cic"},
    "datarevisione": {"datarevisione", "data revisione", "data", "datarev"},
    "esito": {"esito"},
    "stato": {"stato"},
}
PREN_SYNS = {
    "umc": {"umc"},
    "dataseduta": {"dataseduta", "data seduta", "data"},
    "targacic": {"targacic", "targa/cic", "targa", "cic"},
    "statoprenotazione": {"statoprenotazione", "stato prenotazione", "stato"},
    "ultagg": {"ultagg", "ultaggto", "ultaggiornamento", "ultimoaggiornamento"},
}


def _infer_and_rename(df: "pd.DataFrame", synonyms: dict, required: list, label: str) -> "pd.DataFrame":
    mapper = {}
    by_norm = {_norm_col(c): c for c in df.columns}
    for canon, syns in synonyms.items():
        found = None
        for s in syns:
            key = _norm_col(s)
            if key in by_norm:
                found = by_norm[key]
                break
        if found:
            mapper[found] = canon
    df = df.rename(columns=mapper)
    missing = [c for c in required if c not in df.columns]
    if missing:
        msg = (f"Colonne attese non trovate nel file {label}: {', '.join(missing)}.\n\n"
               f"Intestazioni lette:\n{', '.join(df.columns)}")
        raise ValueError(msg)
    return df


def _read_csv_flex(path: str) -> "pd.DataFrame":
    """Lettura CSV tollerante (encoding/sep)."""
    for enc in ("utf-8-sig", "cp1252", "iso-8859-1"):
        for sep in (None, ";", ","):
            try:
                if sep is None:
                    df = pd.read_csv(path, engine="python")
                else:
                    df = pd.read_csv(path, sep=sep, engine="python", encoding=enc)
                # se tutto finisce in una colonna con ';', riprovo
                if len(df.columns) == 1 and isinstance(df.iloc[0, 0], str) and ";" in str(df.iloc[0, 0]):
                    continue
                return df
            except Exception:
                pass
    return pd.read_csv(path, engine="python", errors="ignore")


def _clean_targa(x) -> str:
    return str(x or "").strip().upper().replace(" ", "")


def _clean_cod_impresa(x) -> str:
    s = str(x or "").strip()
    # rimuove separatori e l'apostrofo di Excel (es. '0, '00, ecc.)
    return s.replace(".", "").replace(",", "").replace("'", "")


def _is_zero_code(x) -> bool:
    s = _clean_cod_impresa(x)
    if s == "" or s.lower() == "nan":
        return True
    try:
        return int(s) == 0
    except Exception:
        return s in {"0", "00", "000"}

def _trova_csv(root_dir: str):
    """Ritorna la lista di tutti i CSV trovati (ricorsivamente) dentro una cartella."""
    csv_files = []
    for dirpath, _, filenames in os.walk(root_dir):
        for name in filenames:
            if name.lower().endswith(".csv"):
                csv_files.append(os.path.join(dirpath, name))
    return csv_files


def _prepara_date_e_targhe(df: "pd.DataFrame", col_data: str, col_targa: str) -> "pd.DataFrame":
    """Aggiunge colonne ausiliarie DataKey (YYYY-MM-DD) e TargaKey normalizzata."""
    df = df.copy()
    df[col_data] = pd.to_datetime(df[col_data], dayfirst=True, errors="coerce")
    df["DataKey"] = df[col_data].dt.strftime("%Y-%m-%d")
    df["TargaKey"] = df[col_targa].map(_clean_targa)
    return df



# ---- CLASSIFICAZIONE FIRMA ----
def _classifica_firma(code: str) -> str:
    """
    Classifica la firma in:
    - UMC         => firma uguale a 'UMC'
    - Autorizzato => firma che inizia con 'IZ'
    - Ausiliario  => firma che inizia con 'IA'
    - Abilitato   => tutte le altre
    """
    c = str(code or "").strip().upper()
    if c == "UMC":
        return "UMC"
    if c.startswith("IZ"):
        return "Autorizzato"
    if c.startswith("IA"):
        return "Ausiliario"
    return "Abilitato"


# ---- MAPPA ISPETTORI: CODICE -> "COGNOME NOME" (opzionale) ----
def _load_ispettori_map(path: str) -> dict:
    """
    Accetta .xlsx/.xls/.csv con colonne: COGNOME, NOME, CODICE (nomi tolleranti).
    Ritorna dict {CODICE_UPPER: "COGNOME NOME"}.
    """
    if pd is None:
        return {}
    ext = Path(path).suffix.lower()
    if ext in (".xlsx", ".xls"):
        df = pd.read_excel(path)
    else:
        # CSV con separatore auto/;/
        try:
            df = pd.read_csv(path, sep=";", engine="python")
        except Exception:
            df = pd.read_csv(path, engine="python")
    # normalizza intestazioni
    by_norm = {_norm_col(c): c for c in df.columns}
    def pick(*cands):
        for c in cands:
            if _norm_col(c) in by_norm:
                return by_norm[_norm_col(c)]
        return None
    col_cod = pick("codice", "firma", "id")
    col_cog = pick("cognome", "surname", "cogn")
    col_nom = pick("nome", "name")
    if not (col_cod and col_cog and col_nom):
        return {}
    df = df[[col_cod, col_cog, col_nom]].copy()
    df.columns = ["cod", "cognome", "nome"]
    df["cod"] = df["cod"].astype(str).str.strip().str.upper()
    df["label"] = (df["cognome"].astype(str).str.strip() + " " +
                   df["nome"].astype(str).str.strip())
    return dict(zip(df["cod"], df["label"]))


class ElaborazioneTab(ttk.Frame):
    """
    Scheda 'Elaborazione dati'
    Compatibile con main: __init__(master, log_fn=None, get_file_context_fn=None)
    """

    def __init__(self, master, *args, **kwargs):
        # parametri custom NON passati al Frame
        self._log = kwargs.pop("log_fn", lambda m: None)
        self._get_ctx = kwargs.pop("get_file_context_fn", None)
        super().__init__(master)

        self.path_pren = tk.StringVar(value="")
        self.path_lista = tk.StringVar(value="")
        self.df_finale = None

        # cache mappa ispettori (codice -> "Cognome Nome")
        self._map_ispettori = None

        self._build_ui()

    # -------------------- UI --------------------
    def _build_ui(self):
        box = ttk.LabelFrame(self, text="Selezione file CSV")
        box.pack(fill="x", padx=8, pady=(6, 8))

        # etichette a larghezza fissa per allineare perfettamente le caselle
        lab_w = 22

        r1 = ttk.Frame(box); r1.pack(fill="x", padx=8, pady=4)
        ttk.Label(r1, text="PRENOTAZIONI Revisioni:", width=lab_w, anchor="w").pack(side="left")
        ttk.Entry(r1, textvariable=self.path_pren).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(r1, text="Sfoglia...", command=self._browse_pren).pack(side="left")

        r2 = ttk.Frame(box); r2.pack(fill="x", padx=8, pady=4)
        ttk.Label(r2, text="LISTA Revisioni:", width=lab_w, anchor="w").pack(side="left")
        ttk.Entry(r2, textvariable=self.path_lista).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(r2, text="Sfoglia...", command=self._browse_lista).pack(side="left")

        bar = ttk.Frame(self); bar.pack(fill="x", padx=8, pady=(0, 8))
        left = ttk.Frame(bar); left.pack(side="left")
        ttk.Button(left, text="Elabora dati", command=self._elabora).pack(side="left", padx=(0, 6))
        ttk.Button(left, text="Esporta dati", command=self._export).pack(side="left", padx=(0, 6))
        ttk.Button(left, text="Pulisci tabella", command=self._clear_tree).pack(side="left")

        right = ttk.Frame(bar); right.pack(side="right")
        ttk.Button(right, text="Riepilogo Provincia", command=self._riepilogo_prov).pack(side="left", padx=(0, 6))
        ttk.Button(right, text="Riepilogo Ispettori", command=self._riepilogo_ispet).pack(side="left")

        # tabella
        treebox = ttk.Frame(self); treebox.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        cols = ("UMC", "Tipo veicolo", "Targa/CIC", "Data revisione", "Esito", "Firma")
        self.tree = ttk.Treeview(treebox, columns=cols, show="headings", selectmode="browse")
        for c in cols:
            self.tree.heading(c, text=c)
            self.tree.column(c, width=(90 if c in ("UMC", "Esito", "Firma") else 140), anchor="w")
        self.tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(treebox, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y")

        # stile esiti critici (rosso + grassetto)
        try:
            bold_red = tkfont.Font(self, name="TreeAlertFont", family="TkDefaultFont", size=10, weight="bold")
            self.tree.tag_configure("alert", foreground="red", font=bold_red)
        except Exception:
            self.tree.tag_configure("alert", foreground="red")


    def _scegli_sorgente(self, var: tk.StringVar, tipo: str):
        """Chiede se usare un singolo file CSV o una cartella e aggiorna la StringVar passata."""
        usa_file = messagebox.askyesno(
            "Seleziona sorgente",
            f"Vuoi selezionare un singolo file CSV {tipo}?\n\n"
            "Sì = file CSV\nNo = cartella."
        )
        if usa_file:
            path = filedialog.askopenfilename(
                title=f"Scegli file {tipo}",
                filetypes=[("File CSV", "*.csv"), ("Tutti i file", "*.*")]
            )
        else:
            path = filedialog.askdirectory(
                title=f"Scegli cartella {tipo}"
            )
        if path:
            var.set(path)

    def _browse_pren(self):
        self._scegli_sorgente(self.path_pren, "PRENOTAZIONI")

    def _browse_lista(self):
        self._scegli_sorgente(self.path_lista, "LISTA")

    # -------------------- ELABORAZIONE --------------------
    def _elabora(self):
        """Elabora LISTA/PRENOTAZIONI usando la logica multi-file stile STAT_FINALE_MOD."""
        if pd is None:
            messagebox.showerror("Elaborazione", "Pandas non disponibile.")
            return

        p_pren = self.path_pren.get().strip()
        p_lista = self.path_lista.get().strip()

        # --- validazione sorgenti (possono essere CSV singoli o cartelle) ---
        if not p_lista:
            messagebox.showerror("Elaborazione", "Seleziona una cartella o un CSV LISTA valido.")
            return
        if not p_pren:
            messagebox.showerror("Elaborazione", "Seleziona una cartella o un CSV PRENOTAZIONI valido.")
            return

        try:
            # LISTA: cartella o file singolo
            if os.path.isdir(p_lista):
                files_lista = _trova_csv(p_lista)
            elif os.path.isfile(p_lista) and p_lista.lower().endswith(".csv"):
                files_lista = [p_lista]
            else:
                messagebox.showerror("Elaborazione", "Seleziona una cartella o un CSV LISTA valido.")
                return

            # PRENOTAZIONI: cartella o file singolo
            if os.path.isdir(p_pren):
                files_pren = _trova_csv(p_pren)
            elif os.path.isfile(p_pren) and p_pren.lower().endswith(".csv"):
                files_pren = [p_pren]
            else:
                messagebox.showerror("Elaborazione", "Seleziona una cartella o un CSV PRENOTAZIONI valido.")
                return

            if not files_lista:
                messagebox.showerror("Elaborazione", "Nessun CSV LISTA trovato.")
                return
            if not files_pren:
                messagebox.showerror("Elaborazione", "Nessun CSV PRENOTAZIONI trovato.")
                return

            # -------------------- CARICA E UNISCI LISTA --------------------
            lista_dfs = []
            for f in files_lista:
                try:
                    df_raw = _read_csv_flex(f)
                    df = _infer_and_rename(
                        df_raw,
                        LISTA_SYNS,
                        ["umc", "codimpresa", "tipoveicolo", "targacic", "datarevisione", "esito", "stato"],
                        "LISTA"
                    )
                    lista_dfs.append(df)
                except Exception:
                    # file non compatibile, lo salto
                    continue

            if not lista_dfs:
                messagebox.showerror("Elaborazione", "Nessun CSV LISTA valido trovato.")
                return

            df_lista = pd.concat(lista_dfs, ignore_index=True)

            # -------------------- CARICA E UNISCI PRENOTAZIONI --------------------
            pren_dfs = []
            for f in files_pren:
                try:
                    df_raw = _read_csv_flex(f)
                    df = _infer_and_rename(
                        df_raw,
                        PREN_SYNS,
                        ["umc", "dataseduta", "targacic", "statoprenotazione", "ultagg"],
                        "PRENOTAZIONI"
                    )
                    pren_dfs.append(df)
                except Exception:
                    # file non compatibile, lo salto
                    continue

            if not pren_dfs:
                messagebox.showerror("Elaborazione", "Nessun CSV PRENOTAZIONI valido trovato.")
                return

            df_pren = pd.concat(pren_dfs, ignore_index=True)

            # -------------------- PULIZIA (stile STAT_FINALE_MOD) --------------------
            # PRENOTAZIONI: solo EVASA
            df_pren["statoprenotazione"] = df_pren["statoprenotazione"].astype(str).str.strip().str.upper()
            df_pren = df_pren[df_pren["statoprenotazione"] == "EVASA"]
            df_pren = df_pren.drop_duplicates()

            # LISTA: codimpresa = 0 / vuoto, stato = ATTIVA
            df_lista["codimpresa"] = df_lista["codimpresa"].astype(str).str.strip()
            df_lista = df_lista[df_lista["codimpresa"].map(_is_zero_code)]

            df_lista["stato"] = df_lista["stato"].astype(str).str.strip()
            df_lista = df_lista[df_lista["stato"].str.lower() == "attiva"]

            df_lista = df_lista.drop_duplicates()

            # -------------------- UNIONE CON FIRMA (STAT_FINALE_MOD) --------------------
            # chiavi per data+targa+firma
            dfp = _prepara_date_e_targhe(df_pren, "dataseduta", "targacic")
            dfp = dfp.dropna(subset=["DataKey"])

            dfp["ultagg"] = dfp["ultagg"].astype(str).str.strip().str.upper()
            # deduplica vera: una riga per (data, targa, firma)
            dfp = dfp.drop_duplicates(subset=["DataKey", "TargaKey", "ultagg"], keep="last")

            dfp_key = dfp[["DataKey", "TargaKey", "ultagg"]]

            dfl = _prepara_date_e_targhe(df_lista, "datarevisione", "targacic")

            # se ci sono più firme per quella targa/data, la riga lista viene replicata
            dfl = dfl.merge(dfp_key, on=["DataKey", "TargaKey"], how="left")

            dfl["Firma"] = dfl["ultagg"].fillna("").astype(str).str.strip()
            dfl.loc[dfl["Firma"] == "", "Firma"] = "UMC"

            # colonne finali come prima, ma con logica di unione aggiornata
            dfl["UMC"] = dfl["umc"]
            dfl["Tipo veicolo"] = dfl["tipoveicolo"]
            dfl["Targa/CIC"] = dfl["targacic"]
            dfl["Data revisione"] = dfl["datarevisione"]
            dfl["Esito"] = dfl["esito"].astype(str).str.upper().str.strip()

            out = (
                dfl[["UMC", "Tipo veicolo", "Targa/CIC", "Data revisione", "Esito", "Firma"]]
                .sort_values(by=["UMC", "Data revisione"], ascending=[True, True])
                .reset_index(drop=True)
            )

            self.df_finale = out
            self._fill_tree(out)

            n = len(out)
            n_bad = int(out["Esito"].isin(["RIPETERE", "SOSPESO"]).sum())
            messagebox.showinfo(
                "Elaborazione",
                f"Elaborazione completata.\nTotale revisioni: {n}\nRIP/SOSP: {n_bad}"
            )

        except Exception as e:
            messagebox.showerror("Elaborazione", f"Errore elaborazione:\n{e}")

    def _fill_tree(self, df: "pd.DataFrame"):
        for i in self.tree.get_children():
            self.tree.delete(i)
        if df is None or df.empty:
            return
        for _, r in df.iterrows():
            vals = [
                r.get("UMC", ""),
                r.get("Tipo veicolo", ""),
                r.get("Targa/CIC", ""),
                (r["Data revisione"].strftime("%d/%m/%Y") if pd.notna(r["Data revisione"]) else ""),
                r.get("Esito", ""),
                r.get("Firma", "")
            ]
            es = str(r.get("Esito", "")).upper()
            tags = ("alert",) if es in ("RIPETERE", "SOSPESO") else ()
            self.tree.insert("", "end", values=vals, tags=tags)

    def _clear_tree(self):
        self.df_finale = None
        for i in self.tree.get_children():
            self.tree.delete(i)

    # -------------------- ESPORTA --------------------
    def _export(self):
        if self.df_finale is None or self.df_finale.empty:
            messagebox.showwarning("Esporta", "Niente da esportare.")
            return
        default = "elaborazione.csv"
        try:
            if callable(self._get_ctx):
                ctx = self._get_ctx()
                if isinstance(ctx, dict):
                    default = ctx.get("filename", default)
        except Exception:
            pass
        fp = filedialog.asksaveasfilename(
            title="Salva CSV",
            defaultextension=".csv",
            initialfile=default,
            filetypes=[("CSV", "*.csv")]
        )
        if not fp:
            return
        try:
            # punto e virgola come da tuoi CSV
            self.df_finale.to_csv(fp, index=False, encoding="utf-8-sig", sep=";")
            messagebox.showinfo("Esporta", f"File salvato:\n{fp}")
        except Exception as e:
            messagebox.showerror("Esporta", f"Errore salvataggio:\n{e}")

    # -------------------- RIEPILOGHI --------------------
    
    def _riepilogo_prov(self):
        """
        3 colonne: Tipo Ispettore (UMC/Abilitato/Autorizzato/Ausiliario/Totale),
        Totale Revisioni, Rip/Sosp (n e %).
        """
        if self.df_finale is None or self.df_finale.empty:
            messagebox.showwarning("Riepilogo", "Nessun dato. Esegui prima l'elaborazione.")
            return

        df = self.df_finale.copy()
        df["TipoIsp"] = df["Firma"].map(_classifica_firma)
        rip_sosp_mask = df["Esito"].isin(["RIPETERE", "SOSPESO"])

        rows = []
        tot_all = 0
        rs_all = 0

        # Dettaglio per categoria
        for tipo in ["UMC", "Abilitato", "Autorizzato", "Ausiliario"]:
            d_mask = df["TipoIsp"] == tipo
            d = df[d_mask]
            tot = len(d)
            rs = int(rip_sosp_mask[d_mask].sum())
            tot_all += tot
            rs_all += rs
            perc = round(100 * rs / tot, 2) if tot else 0
            rows.append((tipo, str(tot), f"{rs} ({perc}%)"))

        # Riga totale complessiva
        if tot_all > 0:
            perc_all = round(100 * rs_all / tot_all, 2)
        else:
            perc_all = 0
        rows.append(("Totale", str(tot_all), f"{rs_all} ({perc_all}%)"))

        self._show_riep_popup(
            "Riepilogo Provincia",
            header=("Tipo Ispettore", "Totale Revisioni", "Rip/Sosp"),
            rows=rows
        )


    def _riepilogo_ispet(self):
        """
        3 colonne: Cod. Ispettore (o Cognome Nome se mappa caricata), Revisioni totali, Rip/Sosp (n e %).
        Ordinato per % desc.
        Con filtri su UMC e tipo ispettore (Tutti / UMC / Abilitato / Autorizzato / Ausiliario).
        """
        if self.df_finale is None or self.df_finale.empty:
            messagebox.showwarning("Riepilogo", "Nessun dato. Esegui prima l'elaborazione.")
            return

        # Se non ho ancora una mappa in cache, chiedo opzionalmente il file
        if self._map_ispettori is None:
            if messagebox.askyesno(
                "Riepilogo Ispettori",
                "Vuoi sostituire i codici con Cognome Nome da un file (.xlsx/.xls/.csv)?"
            ):
                fp = filedialog.askopenfilename(
                    title="Seleziona mappa ispettori (CODICE, COGNOME, NOME)",
                    filetypes=[("Excel o CSV", "*.xlsx *.xls *.csv"), ("Tutti i file", "*.*")]
                )
                if fp:
                    try:
                        self._map_ispettori = _load_ispettori_map(fp) or {}
                    except Exception as e:
                        messagebox.showwarning("Mappa ispettori", f"Impossibile leggere la mappa:\n{e}")
                        self._map_ispettori = {}
                else:
                    self._map_ispettori = {}
            else:
                self._map_ispettori = {}

        df = self.df_finale.copy()
        df["TipoIsp"] = df["Firma"].map(_classifica_firma)

        # Costruisco la lista UMC per il filtro
        umc_list = sorted(str(u) for u in df["UMC"].dropna().unique())

        # Chiedo i filtri all'utente
        sel_umc, sel_tipo = self._ask_riep_ispet_filtri(umc_list)
        if sel_umc is None and sel_tipo is None:
            # Utente ha annullato
            return

        # Filtro per UMC
        if sel_umc and sel_umc != "Tutte":
            df = df[df["UMC"].astype(str) == sel_umc]

        # Filtro per tipo ispettore
        if sel_tipo and sel_tipo != "Tutti":
            df = df[df["TipoIsp"] == sel_tipo]

        if df.empty:
            messagebox.showinfo("Riepilogo Ispettori", "Nessun dato per i filtri selezionati.")
            return

        rip_sosp = df["Esito"].isin(["RIPETERE", "SOSPESO"]).astype(int)
        agg = (
            df.assign(rip_sosp=rip_sosp)
              .groupby("Firma", as_index=False)
              .agg(tot=("UMC", "size"), rs=("rip_sosp", "sum"))
        )
        agg["perc"] = (100 * agg["rs"] / agg["tot"]).round(2)
        agg = agg.sort_values("perc", ascending=False)

        # Sostituisco la label nel display usando la mappa (se presente)
        def _label(code: str) -> str:
            code = str(code or "").upper().strip()
            if isinstance(self._map_ispettori, dict) and code in self._map_ispettori:
                return self._map_ispettori[code]
            return code

        rows = [
            (_label(r["Firma"]), str(int(r["tot"])), f"{int(r['rs'])} ({r['perc']}%)")
            for _, r in agg.iterrows()
        ]

        self._show_riep_popup(
            "Riepilogo Ispettori",
            header=("Cod. Ispettore", "Revisioni totali", "Rip/Sosp"),
            rows=rows
        )

    def _ask_riep_ispet_filtri(self, umc_list):
        """
        Finestra filtri per riepilogo ispettori:
        - UMC: combo (Tutte + elenco UMC)
        - Tipo ispettore: radio (Tutti / UMC / Abilitato / Autorizzato / Ausiliario)
        Ritorna (selected_umc, selected_tipo). Se annullato: (None, None).
        """
        top = tk.Toplevel(self)
        top.title("Filtri riepilogo ispettori")
        top.transient(self.winfo_toplevel())
        top.grab_set()

        frm = ttk.Frame(top)
        frm.pack(fill="both", expand=True, padx=10, pady=10)

        # UMC
        ttk.Label(frm, text="UMC:").grid(row=0, column=0, sticky="w")
        umc_values = ["Tutte"] + umc_list
        umc_var = tk.StringVar(value="Tutte")
        umc_combo = ttk.Combobox(frm, textvariable=umc_var, values=umc_values, state="readonly", width=20)
        umc_combo.grid(row=0, column=1, sticky="w", pady=4)

        # Tipo ispettore
        ttk.Label(frm, text="Tipo ispettore:").grid(row=1, column=0, sticky="nw", pady=(8, 0))
        tipo_var = tk.StringVar(value="Tutti")
        tipo_frame = ttk.Frame(frm)
        tipo_frame.grid(row=1, column=1, sticky="w", pady=(4, 0))

        for txt, val in [
            ("Tutti", "Tutti"),
            ("UMC", "UMC"),
            ("Abilitati", "Abilitato"),
            ("Autorizzati", "Autorizzato"),
            ("Ausiliari", "Ausiliario"),
        ]:
            ttk.Radiobutton(tipo_frame, text=txt, value=val, variable=tipo_var).pack(anchor="w")

        # Pulsanti
        btn_frame = ttk.Frame(frm)
        btn_frame.grid(row=2, column=0, columnspan=2, sticky="e", pady=(10, 0))

        result = {"umc": None, "tipo": None}

        def _ok():
            result["umc"] = umc_var.get()
            result["tipo"] = tipo_var.get()
            top.destroy()

        def _cancel():
            result["umc"] = None
            result["tipo"] = None
            top.destroy()

        ttk.Button(btn_frame, text="Annulla", command=_cancel).pack(side="right", padx=(0, 6))
        ttk.Button(btn_frame, text="OK", command=_ok).pack(side="right")

        # posizionamento approssimato al centro del toplevel
        top.update_idletasks()
        try:
            parent = self.winfo_toplevel()
            px = parent.winfo_rootx()
            py = parent.winfo_rooty()
            pw = parent.winfo_width()
            ph = parent.winfo_height()
            w = top.winfo_width()
            h = top.winfo_height()
            x = px + (pw - w) // 2
            y = py + (ph - h) // 2
            top.geometry(f"+{x}+{y}")
        except Exception:
            pass

        self.wait_window(top)
        return result["umc"], result["tipo"]

    # ---- popup generico con scroll + Esporta ----
    def _show_riep_popup(self, title: str, header: tuple, rows: list):
        top = tk.Toplevel(self)
        top.title(title)
        top.geometry("550x550")

        frame = ttk.Frame(top); frame.pack(fill="both", expand=True, padx=8, pady=8)
        tree = ttk.Treeview(frame, columns=header, show="headings", selectmode="browse")
        for h in header:
            tree.heading(h, text=h)
            tree.column(h, width=140, anchor="w")
        tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=sb.set); sb.pack(side="right", fill="y")

        for row in rows:
            tree.insert("", "end", values=row)

        btn = ttk.Frame(top); btn.pack(fill="x", padx=8, pady=(4, 8))

        def _export_popup():
            fp = filedialog.asksaveasfilename(
                title="Esporta riepilogo",
                defaultextension=".csv",
                initialfile=title.replace(" ", "_").lower() + ".csv",
                filetypes=[("CSV", "*.csv")]
            )
            if not fp:
                return
            try:
                with open(fp, "w", newline="", encoding="utf-8-sig") as f:
                    wr = csv.writer(f, delimiter=";")
                    wr.writerow(header)
                    for r in rows:
                        wr.writerow(list(r))
                messagebox.showinfo("Esporta", f"File salvato:\n{fp}")
            except Exception as e:
                messagebox.showerror("Esporta", f"Errore salvataggio:\n{e}")

        ttk.Button(btn, text="Esporta", command=_export_popup).pack(side="right", padx=(0, 6))
        ttk.Button(btn, text="OK", command=top.destroy).pack(side="right")
