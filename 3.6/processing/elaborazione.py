# processing/elaborazione.py
import re
import pandas as pd

def _norm_targa(s):
    return (str(s) if s is not None else "").strip().upper().replace(" ", "")

def _firma_from_ultagg(ult):
    if not ult:
        return "UMC"
    m = re.search(r'\b(I[AZ][A-Z0-9]+)\b', str(ult).upper())
    return m.group(1) if m else "UMC"

def run_elaborazione(df_lista: pd.DataFrame, df_pren: pd.DataFrame):
    # LISTA: mantieni Cod. Impresa == 0/000 e Stato == Attiva
    codimp = df_lista.iloc[:,1].astype(str).str.strip().str.zfill(3)
    stato  = df_lista.iloc[:,6].astype(str).str.strip().str.upper()
    keep_l = (codimp.isin(["0","000"])) & (stato=="ATTIVA")
    L = df_lista.loc[keep_l, :].copy()

    # PRENOTAZIONI: mantieni Stato Prenotazione == Evasa
    stato_p = df_pren.iloc[:,3].astype(str).str.strip().str.upper()
    P = df_pren.loc[stato_p=="EVASA", :].copy()

    # chiavi: Data + Targa
    L["__DATA__"]  = pd.to_datetime(L.iloc[:,4], dayfirst=True, errors="coerce")
    L["__TARGA__"] = L.iloc[:,3].map(_norm_targa)
    P["__DATA__"]  = pd.to_datetime(P.iloc[:,1], dayfirst=True, errors="coerce")
    P["__TARGA__"] = P.iloc[:,2].map(_norm_targa)

    M = pd.merge(
        L, P[[P.columns[1], P.columns[2], P.columns[4]]].rename(
            columns={P.columns[1]:"DATA_P", P.columns[2]:"TARGA_P", P.columns[4]:"ULTAGG"}
        ),
        left_on=["__DATA__","__TARGA__"], right_on=["DATA_P","TARGA_P"], how="left"
    )

    M["Firma"] = M["ULTAGG"].map(_firma_from_ultagg)

    # UMC (0), Tipo veicolo (2), Targa/CIC (3), Data revisione (4), Esito (5), Firma
    OUT = M[[M.columns[0], M.columns[2], M.columns[3], M.columns[4], M.columns[5], "Firma"]].copy()
    OUT.columns = ["UMC", "Tipo veicolo", "Targa/CIC", "Data revisione", "Esito", "Firma"]

    OUT.sort_values(by="Data revisione", inplace=True, kind="stable")
    return OUT
