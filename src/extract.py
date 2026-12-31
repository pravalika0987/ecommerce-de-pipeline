import logging, pandas as pd
from config import RAW, FILES
log = logging.getLogger(__name__)
def extract():
    missing_files = [
        filename
        for filename in FILES.values()
        if not (RAW / filename).is_file()
    ]
    if missing_files:
        raise FileNotFoundError(
            f"Required Olist CSV file(s) missing in {RAW}: "
            f"{', '.join(missing_files)}"
        )

    tables={}
    for name, filename in FILES.items():
        path=RAW/filename
        tables[name]=pd.read_csv(path)
        log.info(
            "Extracted table=%s rows=%s columns=%s",
            name,
            len(tables[name]),
            len(tables[name].columns),
        )
    return tables
