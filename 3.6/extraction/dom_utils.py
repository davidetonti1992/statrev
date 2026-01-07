# extraction/dom_utils.py
def extract_table_js(driver, table_selector="#listTable", max_cols=None):
    js = r"""
    const sel = arguments[0];
    const maxCols = arguments[1];
    const table = document.querySelector(sel);
    if (!table) return {headers: null, rows: null};
    const ths = Array.from(table.querySelectorAll('thead th')).map(th => (th.innerText||'').trim());
    const body = table.querySelector('tbody');
    const rows = Array.from(body ? body.querySelectorAll('tr') : []);
    const data = rows.map(tr => {
      const tds = Array.from(tr.querySelectorAll('td')).map(td => (td.innerText||'').trim());
      const sliced = tds.slice(1); // salta "Sel."
      return (maxCols ? sliced.slice(0, maxCols) : sliced);
    });
    return {headers: ths.slice(1), rows: data};
    """
    return driver.execute_script(js, table_selector, max_cols)
