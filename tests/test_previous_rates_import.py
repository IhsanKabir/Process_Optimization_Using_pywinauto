"""Tests for importing a user's previous-day rates file (Currency Rate mode)."""

from datetime import date, datetime

import openpyxl
import pytest

import currency_archive
from currency_archive import import_previous_rates, load_usd_tracker

DEC14 = date(2026, 12, 14)


@pytest.fixture(autouse=True)
def archive_dir(tmp_path, monkeypatch):
    path = tmp_path / "archive"
    monkeypatch.setattr(currency_archive, "ARCHIVE_DIR", str(path))
    return path


def _save(tmp_path, rows):
    wb = openpyxl.Workbook()
    for row in rows:
        wb.active.append(row)
    path = tmp_path / "rates.xlsx"
    wb.save(path)
    return str(path)


def _report_layout(tmp_path, current, previous):
    """The Currency Rate report's layout: Current Date in A-B, Previous in D-E."""
    rows = [
        ["Current Date", None, None, "Previous\xa0 Date", None],
        [datetime(2026, 12, 15), None, None, datetime(2026, 12, 14), None],
        ["Currency", "Exchange Rate To BDT", None, "Currency", "Exchange Rate To BDT"],
    ]
    for cur, now, before in zip(["KWD", "USD", "SAR"], current, previous):
        rows.append([f"1 {cur}", now, None, f"1 {cur}", before])
    return _save(tmp_path, rows)


def test_previous_date_column_is_read_when_current_is_empty(tmp_path):
    # 15th Dec ROE.xlsx (2026-12-15): only the Previous Date block was filled.
    path = _report_layout(
        tmp_path,
        [None, None, None],
        [400.41264, "124.95\xa0 (05-DEC-26)", 33.832089],
    )

    snap = import_previous_rates(path, DEC14)

    assert snap.rates == {"KWD": 400.41264, "USD": 124.95, "SAR": 33.832089}
    assert load_usd_tracker().last_changed_date == date(2026, 12, 5)


def test_block_dated_like_the_snapshot_wins(tmp_path):
    path = _report_layout(tmp_path, [401.0, 125.0, 34.0], [400.0, 124.0, 33.0])

    assert import_previous_rates(path, DEC14).rates["USD"] == 124.0
    assert import_previous_rates(path, date(2026, 12, 15)).rates["USD"] == 125.0


def test_plain_two_column_file_still_works(tmp_path):
    path = _save(tmp_path, [["Currency", "Rate"], ["USD", 124.95], ["1 SAR", 33.8]])

    assert import_previous_rates(path, DEC14).rates == {"USD": 124.95, "SAR": 33.8}


def test_file_without_rates_is_rejected(tmp_path):
    path = _report_layout(tmp_path, [None] * 3, [None] * 3)

    with pytest.raises(ValueError, match="No valid rates"):
        import_previous_rates(path, DEC14)
