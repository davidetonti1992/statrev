# processing/riepilogo.py
import pandas as pd

def tipo_ispettore(firma: str) -> str:
    f = (firma or "").upper()
    if f.startswith("IZ"):
        return "Ispettore Autorizzato"
    if f.startswith("IA"):
        return "Ispettore Ausiliario"
    return "Ispettore Abilitato"  # include UMC e tutto il resto

def build_riepilogo(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=["Tipo Ispettore","Revisioni Totali","Revisioni RIP/SOSP"])
    tmp = df.copy()
    tmp["Tipo Ispettore"] = tmp["Firma"].map(tipo_ispettore)
    tmp["is_ripsosp"] = tmp["Esito"].str.upper().isin(["RIPETERE","SOSPESO"])

    g = tmp.groupby("Tipo Ispettore", dropna=False)
    tot = g.size().rename("Revisioni Totali")
    rs  = g["is_ripsosp"].sum().rename("RIP_SOSP")
    out = pd.concat([tot, rs], axis=1).reset_index()
    out["Revisioni RIP/SOSP"] = out.apply(
        lambda r: f'{int(r["RIP_SOSP"])} ({(r["RIP_SOSP"]/r["Revisioni Totali"]*100 if r["Revisioni Totali"] else 0):.1f}%)', axis=1
    )
    out = out[["Tipo Ispettore","Revisioni Totali","Revisioni RIP/SOSP"]]
    # Ordine: Autorizzato, Ausiliario, Abilitato
    order = {"Ispettore Autorizzato":0,"Ispettore Ausiliario":1,"Ispettore Abilitato":2}
    out["__ord__"] = out["Tipo Ispettore"].map(order).fillna(99)
    out.sort_values("__ord__", inplace=True)
    out.drop(columns="__ord__", inplace=True)
    return out
