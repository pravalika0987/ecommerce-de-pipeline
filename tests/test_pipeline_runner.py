import argparse
import sqlite3
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"
sys.path.insert(0, str(SRC))
import pipeline


@pytest.mark.parametrize(
    "month",
    ["2018-1", "2018-13", "2018-00", "2018/01", "0000-01"],
)
def test_validate_month_rejects_invalid_values(month):
    with pytest.raises(argparse.ArgumentTypeError):
        pipeline.validate_month(month)


def test_validate_month_accepts_yyyy_mm():
    assert pipeline.validate_month("2018-01") == "2018-01"


@pytest.mark.parametrize(
    "error",
    [
        sqlite3.OperationalError("database is locked"),
        TimeoutError("operation timed out"),
        ConnectionError("connection dropped"),
    ],
)
def test_run_retries_transient_errors_in_stage_order(monkeypatch, caplog, error):
    events = []

    def fake_extract():
        events.append("extract")
        if events.count("extract") == 1:
            raise error
        return {"orders": []}

    def fake_transform(tables):
        events.append("transform")
        return tables

    def fake_quality(tables):
        events.append("quality")

    def fake_load(tables, month=None):
        events.append(("load", month))

    monkeypatch.setattr(pipeline, "extract", fake_extract)
    monkeypatch.setattr(pipeline, "transform", fake_transform)
    monkeypatch.setattr(pipeline, "run_quality_checks", fake_quality)
    monkeypatch.setattr(pipeline, "load", fake_load)
    monkeypatch.setattr(pipeline.time, "sleep", lambda _: None)

    with caplog.at_level("INFO"):
        pipeline.run(month="2018-01", retries=1)

    assert events == [
        "extract",
        "extract",
        "transform",
        "quality",
        ("load", "2018-01"),
    ]
    assert "Stage extract completed" in caplog.text
    assert "Pipeline completed duration_seconds=" in caplog.text


def test_run_does_not_retry_permanent_errors(monkeypatch):
    calls = []

    def fail_extract():
        calls.append("extract")
        raise ValueError("invalid source data")

    monkeypatch.setattr(pipeline, "extract", fail_extract)
    monkeypatch.setattr(
        pipeline.time,
        "sleep",
        lambda _: pytest.fail("permanent errors must not be retried"),
    )

    with pytest.raises(ValueError, match="invalid source data"):
        pipeline.run(retries=2)

    assert calls == ["extract"]


def test_run_rejects_invalid_month_before_extract(monkeypatch):
    monkeypatch.setattr(
        pipeline,
        "extract",
        lambda: pytest.fail("invalid month must fail before extract"),
    )

    with pytest.raises(argparse.ArgumentTypeError):
        pipeline.run(month="2018-13")
