"""fare_by_class_report.py - the "Fare By Class" sheet of the fare report.

One flat, filterable list of every class (RBD) on every route, made to be
copied elsewhere: plain numbers, no change arrows or colours.

Currencies:
  * From the domestic hub (DAC-xxx): every figure in USD.
  * To the domestic hub (xxx-DAC): every figure in the currency Smartpoint
    priced the fare in, which is the origin's local currency (PEN-DAC in MYR,
    DOH-DAC in QAR). When Smartpoint priced it in USD instead, the row is
    marked so the user can convert it by hand.

The figures use the same inputs and formulas as the Individual Tables sheet
(see excel_report._leg_bdt_charges); only the output currency differs.
Airlines picked before the run are pre-applied as an Excel filter on the
Airline column, so the user can change the pick in Excel afterwards.
"""

from __future__ import annotations

from datetime import datetime

from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

from excel_report import (
    HEADER_FILL,
    HEADER_FONT,
    THIN_BORDER,
    _bdt_rates_by_currency,
    _entry_sort_key,
    _fare_rate,
    _format_rbd_label,
    _group_by_international,
    _leg_bdt_charges,
    _leg_completeness,
    _partition_sorted_rbds,
    _route_has_fares,
    _section_sort_key,
)

FARE_BY_CLASS_SHEET = "Fare By Class"
OUTBOUND_CURRENCY = "USD"

HEADERS = [
    "Direction",
    "Route",
    "Airline",
    "Airline Name",
    "RBD",
    "OW",
    "With YQ OW",
    "OW Gross",
    "RT",
    "With YQ RT",
    "RT Gross",
    "Currency",
    "Note",
]
# Row field for each column, in HEADERS order.
_FIELDS = [
    "direction",
    "route",
    "airline",
    "airline_name",
    "rbd",
    "ow",
    "ow_yq",
    "ow_gross",
    "rt",
    "rt_yq",
    "rt_gross",
    "currency",
    "note",
]
_NUMBER_FIELDS = {"ow", "ow_yq", "ow_gross", "rt", "rt_yq", "rt_gross"}
_AIRLINE_COL = HEADERS.index("Airline") + 1

TITLE_FONT = Font(name="Calibri", bold=True, size=16)
INFO_FONT = Font(name="Calibri", size=10, italic=True)


def _leg_notes(route_info, gaps, rate_missing, usd_priced_inbound, currencies):
    """Notes shared by every class row of one airline + route."""
    notes = []
    if gaps and _route_has_fares(route_info):
        notes.append("INCOMPLETE – re-run: " + "; ".join(gaps))
    if rate_missing:
        notes.append(f"no {currencies[0]}/{currencies[1]} rate in this run")
    if usd_priced_inbound:
        notes.append("priced in USD by Smartpoint (not local currency)")
    return notes


def _leg_rows(route_key, route_info, all_route_data, rates, context):
    """Rows for one airline + route, one per class, in report class order."""
    airline, route = route_key.split("_", 1)
    direction, airline_names, rbd_sort_order, no_fare_routes = context
    fs_taxes = route_info.get("fs_taxes") or {}
    fare_currency = (
        route_info.get("currency") or fs_taxes.get("base_currency") or OUTBOUND_CURRENCY
    )
    outbound = direction.startswith("From")
    target = OUTBOUND_CURRENCY if outbound else fare_currency

    # BDT per unit of the fare currency, and of the currency shown. Without
    # this route's own FS rate, fall back to the run's rate for that currency.
    fare_rate = _fare_rate(route_info, rates) or rates.get(fare_currency, 0.0)
    target_rate = fare_rate if target == fare_currency else rates.get(target, 0.0)
    converts = target != fare_currency
    has_ow, has_rt, gaps = _leg_completeness(
        route_key, route_info, all_route_data, rates, no_fare_routes
    )
    notes = _leg_notes(
        route_info,
        gaps,
        rate_missing=converts and not (fare_rate and target_rate),
        usd_priced_inbound=not outbound and fare_currency == "USD",
        currencies=(fare_currency, target),
    )

    def shown(fare):
        """A fare in the shown currency (None when it can't be converted)."""
        if fare in (None, ""):
            return None
        if not converts:
            return float(fare)
        if fare_rate and target_rate:
            return float(fare) * fare_rate / target_rate
        return None

    def plus_bdt(fare, bdt_amount, ok):
        base = shown(fare)
        if base is None or not ok or not target_rate:
            return None
        return base + bdt_amount / target_rate

    yq_ow, tax_ow, tax_rt = _leg_bdt_charges(route_key, route_info, all_route_data)
    rbd_data = route_info.get("rbd_data") or {}
    upper, economy, unsaleable = _partition_sorted_rbds(
        [(airline, "", route_key, route_info)],
        set(rbd_data),
        [airline],
        rbd_sort_order,
        None,
    )
    rows = []
    for rbd in upper + economy + unsaleable:
        info = rbd_data.get(rbd) or {}
        ow, rt = info.get("ow_fare"), info.get("rt_fare")
        rows.append(
            {
                "direction": direction,
                "route": route,
                "airline": airline,
                "airline_name": airline_names.get(airline, airline),
                # "J (Unsaleable)" as on Individual Tables: Smartpoint can list
                # a class twice, saleable and not, at different fares.
                "rbd": _format_rbd_label(rbd, rbd in unsaleable),
                "ow": shown(ow),
                "ow_yq": plus_bdt(ow, yq_ow, has_ow),
                "ow_gross": plus_bdt(ow, tax_ow, has_ow),
                "rt": shown(rt),
                "rt_yq": plus_bdt(rt, 2 * yq_ow, has_ow),
                "rt_gross": plus_bdt(rt, tax_rt, has_rt),
                "currency": target,
                "note": "; ".join(notes),
            }
        )
    return rows


def fare_by_class_rows(
    all_route_data,
    airline_names,
    rbd_sort_order,
    domestic_airports,
    no_fare_routes=(),
):
    """Every class on every route as a row dict, in report order: by
    destination, outbound before inbound, BS then BG then the rest."""
    rates = _bdt_rates_by_currency(all_route_data)
    sections = _group_by_international(all_route_data, domestic_airports)
    dom_order = {code: i for i, code in enumerate(domestic_airports)}
    rows = []
    for section_key in sorted(sections, key=_section_sort_key):
        _intl, direction = section_key
        for _airline, domestic, route_key, route_info in sorted(
            sections[section_key], key=_entry_sort_key(dom_order)
        ):
            if not isinstance(route_info, dict):
                continue
            label = f"From {domestic}" if direction == "outbound" else f"To {domestic}"
            context = (label, airline_names, rbd_sort_order, no_fare_routes)
            rows.extend(
                _leg_rows(route_key, route_info, all_route_data, rates, context)
            )
    return rows


def _airline_pick_text(airlines_in_run, requested, selected):
    """Line saying exactly which airlines' data the sheet shows."""
    in_run = ", ".join(airlines_in_run) or "none"
    if selected:
        return (
            f"Airlines picked: {', '.join(selected)} (of {in_run} in this run). "
            "Change it with the Airline ▼ filter below."
        )
    if requested:
        return (
            f"None of the picked airlines ({', '.join(requested)}) are in this "
            f"run; showing all ({in_run}). Pick with the Airline ▼ filter below."
        )
    return (
        f"Airlines: all in this run ({in_run}). "
        "Pick some with the Airline ▼ filter below."
    )


def _write_header_block(ws, pick_text, domestic_airports):
    hubs = "/".join(domestic_airports) or "DAC"
    ws.cell(row=1, column=1, value="Fare By Class").font = TITLE_FONT
    ws.cell(
        row=2,
        column=1,
        value=f"Generated: {datetime.now().strftime('%d-%b-%Y %H:%M')}",
    ).font = INFO_FONT
    ws.cell(row=3, column=1, value=pick_text).font = Font(name="Calibri", bold=True)
    ws.cell(
        row=4,
        column=1,
        value=(
            f"From {hubs}: all in {OUTBOUND_CURRENCY}. To {hubs}: in the currency "
            "Smartpoint priced (the origin's local currency); see Note."
        ),
    ).font = INFO_FONT


def _write_row(ws, row_num, row):
    for col, field in enumerate(_FIELDS, start=1):
        value = row[field]
        cell = ws.cell(row=row_num, column=col)
        cell.border = THIN_BORDER
        if field in _NUMBER_FIELDS:
            cell.value = None if value is None else int(round(value))
            cell.number_format = "#,##0"
            cell.alignment = Alignment(horizontal="right")
        else:
            cell.value = value or None


def _apply_airline_filter(ws, header_row, last_row, selected_airlines):
    """Excel filter on every column; airlines picked before the run are
    pre-applied (Excel does not re-run a saved filter, so the other rows are
    hidden here as well)."""
    last_col = get_column_letter(len(HEADERS))
    ws.auto_filter.ref = f"A{header_row}:{last_col}{max(last_row, header_row)}"
    if not selected_airlines:
        return
    ws.auto_filter.add_filter_column(_AIRLINE_COL - 1, list(selected_airlines))
    for row_num in range(header_row + 1, last_row + 1):
        airline = ws.cell(row=row_num, column=_AIRLINE_COL).value
        if airline not in selected_airlines:
            ws.row_dimensions[row_num].hidden = True


def _fit_columns(ws):
    widths = {"Airline Name": 22, "Note": 60}
    for col, header in enumerate(HEADERS, start=1):
        ws.column_dimensions[get_column_letter(col)].width = widths.get(header, 12)


def write_fare_by_class_sheet(
    ws,
    all_route_data,
    airline_names,
    rbd_sort_order,
    domestic_airports,
    selected_airlines=(),
    no_fare_routes=(),
):
    """Write the Fare By Class sheet into ``ws``.

    ``selected_airlines`` (codes) are pre-filtered; blank shows every airline.
    Picked airlines that are not in this run are left out of the filter.
    """
    rows = fare_by_class_rows(
        all_route_data, airline_names, rbd_sort_order, domestic_airports, no_fare_routes
    )
    airlines_in_run = list(dict.fromkeys(r["airline"] for r in rows))
    requested = list(dict.fromkeys(selected_airlines or ()))
    selected = [a for a in requested if a in airlines_in_run]

    _write_header_block(
        ws,
        _airline_pick_text(airlines_in_run, requested, selected),
        domestic_airports,
    )
    header_row = 6
    for col, header in enumerate(HEADERS, start=1):
        cell = ws.cell(row=header_row, column=col, value=header)
        cell.font, cell.fill, cell.border = HEADER_FONT, HEADER_FILL, THIN_BORDER
        cell.alignment = Alignment(horizontal="center")

    for offset, row in enumerate(rows, start=1):
        _write_row(ws, header_row + offset, row)

    _apply_airline_filter(ws, header_row, header_row + len(rows), selected)
    ws.freeze_panes = f"A{header_row + 1}"
    _fit_columns(ws)
