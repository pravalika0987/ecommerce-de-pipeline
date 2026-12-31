import argparse
import logging
import re
import sqlite3
import time

from extract import extract
from transform import transform
from quality import run_quality_checks
from load import load

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger(__name__)

RETRYABLE_ERRORS = (sqlite3.OperationalError, TimeoutError, ConnectionError)
MONTH_PATTERN = re.compile(r"(?!0000)[0-9]{4}-(?:0[1-9]|1[0-2])")


def validate_month(value):
    if not MONTH_PATTERN.fullmatch(value):
        raise argparse.ArgumentTypeError(
            "--month must be a valid month in YYYY-MM format"
        )
    return value


def _run_stage(name, operation, *args, **kwargs):
    started = time.perf_counter()
    log.info("Stage %s started", name)
    try:
        result = operation(*args, **kwargs)
    except Exception as exc:
        duration = time.perf_counter() - started
        log.exception("Stage %s failed duration_seconds=%.2f", name, duration)
        raise
    log.info(
        "Stage %s completed duration_seconds=%.2f",
        name,
        time.perf_counter() - started,
    )
    return result


def run(month=None, retries=2):
    if month is not None:
        validate_month(month)
    if retries < 0:
        raise ValueError("retries must be non-negative")

    mode = f"incremental month={month}" if month is not None else "full load"
    started = time.perf_counter()
    completed = False
    try:
        for attempt in range(1, retries + 2):
            log.info(
                "Pipeline attempt %s/%s started mode=%s",
                attempt,
                retries + 1,
                mode,
            )
            try:
                tables = _run_stage("extract", extract)
                tables = _run_stage("transform", transform, tables)
                _run_stage("quality", run_quality_checks, tables)
                _run_stage("load", load, tables, month=month)
            except RETRYABLE_ERRORS as exc:
                if attempt > retries:
                    log.error(
                        "Transient error on final attempt %s/%s mode=%s: %s",
                        attempt,
                        retries + 1,
                        mode,
                        exc,
                    )
                    raise
                delay = 2**attempt
                log.warning(
                    "Transient error on attempt %s/%s mode=%s: %s; "
                    "retrying in %s seconds",
                    attempt,
                    retries + 1,
                    mode,
                    exc,
                    delay,
                )
                time.sleep(delay)
            else:
                log.info("Pipeline complete mode=%s", mode)
                completed = True
                return
    finally:
        status = "completed" if completed else "failed"
        log.info(
            "Pipeline %s duration_seconds=%.2f mode=%s",
            status,
            time.perf_counter() - started,
            mode,
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--month",
        type=validate_month,
        metavar="YYYY-MM",
        help="Incremental month YYYY-MM",
    )
    args = parser.parse_args()
    run(month=args.month)
