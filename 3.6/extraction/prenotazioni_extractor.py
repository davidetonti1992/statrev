"""
Estrazione PRENOTAZIONI: restituisce *tutte* le colonne della tabella
(esattamente come l'estrazione generica di MERCURI, ma integrata in StatRev).
"""

from .dom_utils import extract_table_js
from .pagination import click_successivo, prefetch_next, close_other_tabs


def _norm(s: str) -> str:
    s = (s or "").strip().lower()
    for a, b in [("  ", " "), (".", ""), ("_", ""), ("à", "a"), ("è", "e"), ("é", "e")]:
        s = s.replace(a, b)
    return s


def _page_signature(rows):
    """
    Crea una “firma” della pagina usando prima e ultima riga.
    Serve per capire se siamo rimasti sulla stessa pagina.
    """
    if not rows:
        return None
    first = rows[0]
    last = rows[-1]
    # Prendo solo le prime 4 colonne per sicurezza
    f_key = tuple(first[:4])
    l_key = tuple(last[:4])
    return (f_key, l_key, len(rows))


def extract_all(driver, log, prefetch=False, table_sel="#listTable"):
    """
    Estrae tutte le colonne dalla tabella delle prenotazioni, pagina dopo pagina.

    Args:
        driver: WebDriver Selenium già posizionato sulla pagina con la tabella.
        log: funzione di log (string) -> None.
        prefetch: se True usa apertura anticipata della pagina successiva.
        table_sel: CSS selector della tabella (di default "#listTable").

    Returns:
        rows: lista di liste (una per riga).
        headers: lista delle intestazioni colonna corrispondenti.
    """
    rows_out = []
    final_headers = None
    keep = driver.current_window_handle
    page = 1
    prev_sig = None  # firma pagina precedente

    while True:
        log(f"Pagina PRENOTAZIONI n. {page}")

        data = extract_table_js(driver, table_sel, max_cols=None)
        headers = (data.get("headers") or data.get("cols") or []) or []
        rows = (data.get("rows") or []) or []

        if not rows:
            log("Nessuna tabella trovata: fine.")
            break

        # Controllo: stessa pagina della volta precedente?
        sig = _page_signature(rows)
        if prev_sig is not None and sig == prev_sig:
            log("Pagina identica alla precedente: fine.")
            break
        prev_sig = sig

        # Rimuove colonna selezione se presente
        if headers and _norm(headers[0]) in {"sel", "sel.", "seleziona", "selezione"}:
            headers = headers[1:]
            rows = [r[1:] for r in rows]

        if final_headers is None:
            final_headers = list(headers)

        target_len = len(final_headers)

        # Allineamento righe alla lunghezza giusta
        for r in rows:
            if len(r) < target_len:
                r = r + [""] * (target_len - len(r))
            elif len(r) > target_len:
                r = r[:target_len]
            rows_out.append(r)

        # PASSAGGIO ALLA PAGINA SUCCESSIVA
        next_handle = prefetch_next(driver) if prefetch else None
        if next_handle:
            prev = driver.current_window_handle
            driver.switch_to.window(next_handle)
            try:
                if prev != keep:
                    driver.switch_to.window(prev)
                    driver.close()
            finally:
                driver.switch_to.window(next_handle)
        else:
            # semplice click su "Successivo"
            if not click_successivo(driver):
                log("Nessun 'Successivo': fine.")
                break

        page += 1

    try:
        close_other_tabs(driver, keep)
    except Exception:
        pass

    return rows_out, (final_headers or [])
