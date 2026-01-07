# auto_extractor.py
def detect_page_type(driver):
    """
    Rileva da Chrome se siamo su:
    - LISTA REVISIONI
    - PRENOTAZIONI FUORI SEDE
    """
    html = driver.page_source.lower()

    if "prenotazione fuori sede" in html:
        return "prenotazioni"

    if "revisione veicolo fuori sede" in html or "revisione veicolo" in html:
        return "lista"

    # fallback se necessario
    return "unknown"
