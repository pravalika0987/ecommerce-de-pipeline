import argparse, logging, time
from extract import extract
from transform import transform
from quality import run_quality_checks
from load import load
logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
log=logging.getLogger(__name__)
def run(month=None, retries=2):
    for attempt in range(1,retries+2):
        try:
            tables=transform(extract()); run_quality_checks(tables); load(tables,month=month)
            log.info("Pipeline complete month=%s",month or "full"); return
        except Exception:
            log.exception("Attempt %s failed",attempt)
            if attempt>retries: raise
            time.sleep(2**attempt)
if __name__=="__main__":
    p=argparse.ArgumentParser(); p.add_argument("--month",help="Incremental month YYYY-MM"); a=p.parse_args(); run(month=a.month)
