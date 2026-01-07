# processing/elaborazione_helpers.py
from __future__ import annotations

import os
from pathlib import Path
from typing import Dict

try:
    import pandas as pd
except Exception:
    pd = None


def norm_col(name: str) -> str:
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


def infer_and_rename(df: "pd.DataFrame", synonyms: dict, required: list, label: str) -> "pd.DataFrame":
    mapper = {}
    by_norm = {norm_col(c): c for c in df.columns}
    for canon, syns in synonyms.items():
        found = None
        for s in syns:
            key = norm_col(s)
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


def read_csv_flex(path: str) -> "pd.DataFrame":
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


def clean_targa(value) -> str:
    return str(value or "").strip().upper().replace(" ", "")


def clean_cod_impresa(value) -> str:
    s = str(value or "").strip()
    # rimuove separatori e l'apostrofo di Excel (es. '0, '00, ecc.)
    return s.replace(".", "").replace(",", "").replace("'", "")


def is_zero_code(value) -> bool:
    s = clean_cod_impresa(value)
    if s == "" or s.lower() == "nan":
        return True
    try:
        return int(s) == 0
    except Exception:
        return s in {"0", "00", "000"}


def trova_csv(root_dir: str):
    """Ritorna la lista di tutti i CSV trovati (ricorsivamente) dentro una cartella."""
    csv_files = []
    for dirpath, _, filenames in os.walk(root_dir):
        for name in filenames:
            if name.lower().endswith(".csv"):
                csv_files.append(os.path.join(dirpath, name))
    return csv_files


def prepara_date_e_targhe(df: "pd.DataFrame", col_data: str, col_targa: str) -> "pd.DataFrame":
    """Aggiunge colonne ausiliarie DataKey (YYYY-MM-DD) e TargaKey normalizzata."""
    df = df.copy()
    df[col_data] = pd.to_datetime(df[col_data], dayfirst=True, errors="coerce")
    df["DataKey"] = df[col_data].dt.strftime("%Y-%m-%d")
    df["TargaKey"] = df[col_targa].map(clean_targa)
    return df


def classifica_firma(code: str) -> str:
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


def load_ispettori_map(path: str) -> Dict[str, str]:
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
    by_norm = {norm_col(c): c for c in df.columns}

    def pick(*cands):
        for c in cands:
            if norm_col(c) in by_norm:
                return by_norm[norm_col(c)]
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
