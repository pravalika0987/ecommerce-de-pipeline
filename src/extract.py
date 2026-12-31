import logging, pandas as pd
from config import RAW, FILES
log = logging.getLogger(__name__)
def extract():
    tables={}
    for name, filename in FILES.items():
        path=RAW/filename
        if not path.exists():
            log.warning("Missing %s, skipping %s", filename, name); continue
        tables[name]=pd.read_csv(path)
        log.info("Extracted %s rows=%s cols=%s", name, len(tables[name]), len(tables[name].columns))
    if "orders" not in tables: raise FileNotFoundError("Put olist_orders_dataset.csv in data/raw/")
    return tables
