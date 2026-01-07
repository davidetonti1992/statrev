from .dom_utils import extract_table_js
from .pagination import click_successivo, prefetch_next, close_other_tabs, same_first_row

REQUIRED_FIRST7 = ["UMC", "Cod. Impresa", "Tipo veicolo", "Targa/CIC", "Data revisione", "Esito", "Stato"]


def extract_all(driver, log, prefetch=True, table_sel="#listTable"):
    rows_out = []
    prev_first = None
    keep = driver.current_window_handle
    page = 1  # contatore pagine

    while True:
        log(f"Pagina LISTA n. {page}")

        data = extract_table_js(driver, table_sel, max_cols=7)  # prime 7 colonne senza "Sel."
        rows = data["rows"] or []
        if not rows:
            log("Nessuna tabella trovata: fine.")
            break

        dup, newkey = same_first_row(prev_first, rows)
        if dup:
            log("Ultima pagina uguale alla precedente: fine.")
            break
        prev_first = newkey

        rows_out.extend(rows)

        # Prefetch sicuro: NON chiudere la prima scheda (keep)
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
            if not click_successivo(driver):
                log("Nessun 'Successivo': fine.")
                break

        page += 1  # pagina successiva

    try:
        close_other_tabs(driver, keep)
    except Exception:
        pass

    return rows_out, REQUIRED_FIRST7
