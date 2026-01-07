from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
import os
import time

_driver = None


def is_alive():
    return _driver is not None


def get_driver():
    return _driver


def close():
    global _driver
    try:
        if _driver:
            _driver.quit()
    except Exception:
        pass
    _driver = None


def ensure_on(download_dir=None, homepage=None):
    """
    Avvia Chrome se non attivo e lo porta sulla homepage.
    """
    global _driver

    if _driver:
        return _driver

    if homepage is None:
        raise ValueError("homepage obbligatoria")

    chrome_options = Options()
    chrome_options.add_argument("--start-maximized")
    chrome_options.add_experimental_option(
        "excludeSwitches", ["enable-automation"]
    )
    chrome_options.add_experimental_option("useAutomationExtension", False)

    if download_dir:
        prefs = {
            "download.default_directory": os.path.abspath(download_dir),
            "download.prompt_for_download": False,
            "safebrowsing.enabled": True,
        }
        chrome_options.add_experimental_option("prefs", prefs)

    service = Service()
    _driver = webdriver.Chrome(service=service, options=chrome_options)

    _driver.get(homepage)
    time.sleep(1)

    return _driver


# alias di compatibilità
open = ensure_on
