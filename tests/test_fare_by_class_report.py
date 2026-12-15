"""Fare By Class sheet: one filterable list, outbound in USD, inbound in the
currency Smartpoint priced (the origin's local currency), plain numbers."""

import pytest
from openpyxl import Workbook, load_workbook

from excel_report import generate_report
from fare_by_class_report import (
    FARE_BY_CLASS_SHEET,
    HEADERS,
    fare_by_class_rows,
    write_fare_by_class_sheet,
)
from route_filters import parse_airline_list
from validators import ValidationError

# DAC-origin leg priced in USD: R = 120 BDT/USD, Q = 10 NUC (1,200 BDT).
USD_TAXES = {
    "base_currency": "USD",
    "base_fare": 300.0,
    "equ_currency": "BDT",
    "equ_fare": 36000.0,
    "exchange_rate": 120.0,
    "roe": 1.0,
    "yq_charge": 1200.0,
    "yr_charge": 0.0,
    "q_charge": 10.0,
    "total_taxes": 6000.0,
    "tax_breakdown": {"BD": 3000.0, "E5": 600.0},
}
# Return leg priced from Penang in MYR: R = 25 BDT/MYR, no Q.
MYR_TAXES = {
    "base_currency": "MYR",
    "base_fare": 1000.0,
    "equ_currency": "BDT",
    "equ_fare": 25000.0,
    "exchange_rate": 25.0,
    "roe": 4.5,
    "yq_charge": 500.0,
    "yr_charge": 0.0,
    "q_charge": 0.0,
    "total_taxes": 2500.0,
    "tax_breakdown": {"MY": 1500.0},
}


def _route(currency, fs_taxes, fares):
    return {"currency": currency, "fs_taxes": dict(fs_taxes), "rbd_data": fares}


def _pen_data():
    return {
        "BS_DAC-PEN": _route("USD", USD_TAXES, {"Y": {"ow_fare": 300, "rt_fare": 550}}),
        "BS_PEN-DAC": _route(
            "MYR", MYR_TAXES, {"Y": {"ow_fare": 1000, "rt_fare": 1800}}
        ),
    }


def _row(rows, route, rbd):
    return next(r for r in rows if r["route"] == route and r["rbd"] == rbd)


def _sheet(data, selected=()):
    wb = Workbook()
    ws = wb.active
    write_fare_by_class_sheet(ws, data, {"BS": "US-Bangla"}, [], ["DAC"], selected)
    return ws


def _header_row(ws):
    return next(
        r for r in range(1, ws.max_row + 1) if ws.cell(r, 1).value == "Direction"
    )


# ── currencies ──────────────────────────────────────────────────────────────


def test_from_dhaka_every_figure_is_in_usd():
    rows = fare_by_class_rows(_pen_data(), {}, [], ["DAC"])

    row = _row(rows, "DAC-PEN", "Y")

    # Gross (USD) = 300 + (6,000 tax + 1,200 Q) / 120 = 360.
    # RT gross = 550 + (gov 4,800 + 2,000 + 2 x YQ 1,200 + Q 1,200) / 120.
    assert row["direction"] == "From DAC"
    assert row["currency"] == "USD"
    assert (row["ow"], row["ow_yq"], row["ow_gross"]) == (300, 310, 360)
    assert (row["rt"], row["rt_yq"]) == (550, 570)
    assert row["rt_gross"] == pytest.approx(550 + (4800 + 2000 + 2400 + 1200) / 120)


def test_to_dhaka_stays_in_the_origin_currency():
    rows = fare_by_class_rows(_pen_data(), {}, [], ["DAC"])

    row = _row(rows, "PEN-DAC", "Y")

    # Gross (MYR) = 1,000 + 2,500 / 25 = 1,100; With YQ = 1,000 + 500 / 25.
    assert row["direction"] == "To DAC"
    assert row["currency"] == "MYR"
    assert (row["ow"], row["ow_yq"], row["ow_gross"]) == (1000, 1020, 1100)
    assert row["note"] == ""


def test_to_dhaka_priced_in_usd_is_marked():
    data = {
        "BS_MLE-DAC": _route("USD", USD_TAXES, {"Y": {"ow_fare": 200, "rt_fare": 380}})
    }

    row = _row(fare_by_class_rows(data, {}, [], ["DAC"]), "MLE-DAC", "Y")

    assert row["currency"] == "USD"
    assert "priced in USD by Smartpoint" in row["note"]


def test_from_dhaka_non_usd_fare_is_converted_with_the_runs_usd_rate():
    # FD shows the DAC-DXB fare in AED (R = 33 BDT/AED); the run's USD rate
    # (120) comes from another route.
    aed = dict(USD_TAXES, base_currency="AED", exchange_rate=33.0, q_charge=0.0)
    data = {
        "FZ_DAC-DXB": _route("AED", aed, {"K": {"ow_fare": 600, "rt_fare": None}}),
        "BS_DAC-PEN": _pen_data()["BS_DAC-PEN"],
    }

    row = _row(fare_by_class_rows(data, {}, [], ["DAC"]), "DAC-DXB", "K")

    assert row["currency"] == "USD"
    assert row["ow"] == pytest.approx(600 * 33 / 120)
    assert row["ow_gross"] == pytest.approx((600 * 33 + 6000) / 120)


def test_bdt_fare_without_its_own_taxes_still_converts_to_usd():
    # 8D DAC-MLE: FD in BDT, no FS scrape; the run's USD rate is 120.
    data = {
        "8D_DAC-MLE": _route("BDT", {}, {"J": {"ow_fare": 79000, "rt_fare": None}}),
        "BS_DAC-PEN": _pen_data()["BS_DAC-PEN"],
    }

    row = _row(fare_by_class_rows(data, {}, [], ["DAC"]), "DAC-MLE", "J")

    assert row["currency"] == "USD"
    assert row["ow"] == pytest.approx(79000 / 120)
    assert row["ow_gross"] is None


def test_missing_taxes_blank_the_derived_figures_and_say_what_to_rerun():
    data = {"BS_DAC-PEN": _route("USD", {}, {"Y": {"ow_fare": 300, "rt_fare": 550}})}

    row = _row(fare_by_class_rows(data, {}, [], ["DAC"]), "DAC-PEN", "Y")

    assert (row["ow"], row["rt"]) == (300, 550)
    assert row["ow_yq"] is row["ow_gross"] is row["rt_gross"] is None
    assert "re-run" in row["note"]


def test_rows_follow_report_order_outbound_first_then_bs():
    data = dict(_pen_data())
    data["BG_DAC-PEN"] = _pen_data()["BS_DAC-PEN"]

    rows = fare_by_class_rows(data, {}, [], ["DAC"])

    assert [(r["route"], r["airline"]) for r in rows] == [
        ("DAC-PEN", "BS"),
        ("DAC-PEN", "BG"),
        ("PEN-DAC", "BS"),
    ]


def test_unsaleable_copy_of_a_class_keeps_its_own_label():
    # Smartpoint can list J twice: saleable and unsaleable, at different fares.
    fares = {
        "J": {"ow_fare": 3120, "rt_fare": 6000},
        "J (Unsaleable)": {"ow_fare": 2600, "rt_fare": 5000},
    }
    data = {"BS_KUL-DAC": _route("MYR", MYR_TAXES, fares)}

    rows = fare_by_class_rows(data, {}, [], ["DAC"])

    assert [(r["rbd"], r["ow"]) for r in rows] == [
        ("J", 3120),
        ("J (Unsaleable)", 2600),
    ]


# ── sheet ───────────────────────────────────────────────────────────────────


def test_sheet_has_plain_numbers_and_a_filter_on_every_column():
    ws = _sheet(_pen_data())

    header = _header_row(ws)
    assert [ws.cell(header, c).value for c in range(1, len(HEADERS) + 1)] == HEADERS
    gross = ws.cell(header + 1, HEADERS.index("OW Gross") + 1)
    assert gross.value == 360 and gross.number_format == "#,##0"
    assert ws.auto_filter.ref.startswith(f"A{header}:")
    assert not any(ws.row_dimensions[r].hidden for r in range(1, ws.max_row + 1))


def test_airlines_picked_before_the_run_are_prefiltered():
    data = dict(_pen_data())
    data["BG_DAC-PEN"] = _pen_data()["BS_DAC-PEN"]

    ws = _sheet(data, selected=("BG",))

    header = _header_row(ws)
    airline_col = HEADERS.index("Airline") + 1
    shown = [
        ws.cell(r, airline_col).value
        for r in range(header + 1, ws.max_row + 1)
        if not ws.row_dimensions[r].hidden
    ]
    assert shown == ["BG"]
    (column,) = ws.auto_filter.filterColumn
    assert column.colId == airline_col - 1 and column.filters.filter == ["BG"]
    assert any("BG" in str(ws.cell(r, 1).value) for r in range(1, header))


def test_report_adds_fare_by_class_after_individual_tables(tmp_path):
    out = str(tmp_path / "fares.xlsx")

    generate_report(
        _pen_data(), out, config={"domestic_airports": ["DAC"]}, class_airlines=["BS"]
    )

    names = load_workbook(out).sheetnames
    assert names.index(FARE_BY_CLASS_SHEET) == names.index("Individual Tables") + 1


def test_currency_only_report_has_no_fare_by_class(tmp_path):
    out = str(tmp_path / "rates.xlsx")

    generate_report(_pen_data(), out, config={}, only_currency=True)

    assert FARE_BY_CLASS_SHEET not in load_workbook(out).sheetnames


# ── airline list ────────────────────────────────────────────────────────────


def test_parse_airline_list_uppercases_and_dedupes():
    assert parse_airline_list(" bs, BG ,bs,") == ("BS", "BG")
    assert parse_airline_list("") == ()
    assert parse_airline_list(None) == ()
    assert parse_airline_list(("BS", "bg")) == ("BS", "BG")


def test_parse_airline_list_rejects_bad_codes():
    with pytest.raises(ValidationError):
        parse_airline_list("BS,TOOLONG")
