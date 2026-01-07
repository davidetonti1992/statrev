# extraction/pagination.py
import time
from selenium.webdriver.common.by import By

def find_successivo_link(driver):
    links = driver.find_elements(By.XPATH, '//a[normalize-space(.)="Successivo"]')
    if not links:
        return None, None
    a = links[0]
    href = a.get_attribute("href") or ""
    return a, href

def click_successivo(driver) -> bool:
    a, href = find_successivo_link(driver)
    if not href:
        return False
    driver.get(href)
    return True

def prefetch_next(driver):
    a, href = find_successivo_link(driver)
    if not href:
        return None
    driver.execute_script("window.open(arguments[0], '_blank');", href)
    time.sleep(0.2)
    handles = driver.window_handles
    return handles[-1] if len(handles) > 1 else None

def close_other_tabs(driver, keep_handle):
    for h in list(driver.window_handles):
        if h != keep_handle:
            driver.switch_to.window(h)
            driver.close()
    driver.switch_to.window(keep_handle)

def same_first_row(prev_key, rows):
    cur = tuple(rows[0]) if rows else None
    return (prev_key is not None and cur == prev_key), cur
