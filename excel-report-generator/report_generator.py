#!/usr/bin/env python3
"""
Excel Report Generator
======================
Turns a CSV / Excel data file into a formatted, multi-sheet .xlsx report:

  * "Summary" sheet - key metrics, totals by group and by month, charts.
                      Everything is a live formula (SUM, SUMIFS, COUNTIFS...),
                      so the report recalculates if you edit the Data sheet.
  * "Data" sheet    - your cleaned data with styled headers, filters, frozen header.

Example
-------
    python report_generator.py sample_data/sales.csv \
        --group-by Region --value Revenue --date Date --title "Sales Report 2026"
"""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

log = logging.getLogger("report")

# ---------- styling ----------
FONT = "Arial"
HEADER_FILL = PatternFill("solid", start_color="1F3864")
SECTION_FILL = PatternFill("solid", start_color="D9E2F3")
HEADER_FONT = Font(name=FONT, bold=True, color="FFFFFF", size=10)
BODY_FONT = Font(name=FONT, size=10)
BOLD_FONT = Font(name=FONT, size=10, bold=True)
TITLE_FONT = Font(name=FONT, size=16, bold=True, color="1F3864")
THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(top=THIN, bottom=THIN, left=THIN, right=THIN)
MONEY = "#,##0.00"
INT = "#,##0"
PCT = "0.0%"
DATE = "yyyy-mm-dd"

MAX_CHART_BARS = 15


# ---------- loading & cleaning ----------
def load_data(path: Path) -> pd.DataFrame:
    """Read a CSV or Excel file into a DataFrame."""
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")
    suffix = path.suffix.lower()
    if suffix == ".csv":
        df = pd.read_csv(path)
    elif suffix in (".xlsx", ".xlsm", ".xls"):
        df = pd.read_excel(path)
    else:
        raise ValueError(f"Unsupported file type '{suffix}'. Use .csv or .xlsx")
    if df.empty:
        raise ValueError("The input file has no data rows.")
    df.columns = [str(c).strip() for c in df.columns]
    return df


def clean_data(
    df: pd.DataFrame, group_col: str, value_col: str, date_col: str | None
) -> tuple[pd.DataFrame, str | None]:
    """Validate columns, coerce types, drop unusable rows.

    Returns the cleaned frame and the name of the helper month column
    (None when no date column was requested).
    """
    for col in (group_col, value_col, date_col):
        if col and col not in df.columns:
            raise KeyError(f"Column '{col}' not found. Available: {', '.join(df.columns)}")

    df = df.copy()
    before = len(df)
    df[value_col] = pd.to_numeric(df[value_col], errors="coerce")
    df[group_col] = df[group_col].fillna("Unknown").astype(str).str.strip()
    df = df.dropna(subset=[value_col])

    month_col = None
    if date_col:
        df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
        df = df.dropna(subset=[date_col])
        month_col = "Month" if "Month" not in df.columns else "Report Month"
        df[month_col] = df[date_col].dt.strftime("%Y-%m")

    dropped = before - len(df)
    if dropped:
        log.warning("Dropped %d row(s) with a missing/invalid value or date", dropped)
    if df.empty:
        raise ValueError("No valid rows left after cleaning.")
    return df.reset_index(drop=True), month_col


# ---------- sheet builders ----------
def _to_cell(value):
    """Convert pandas/numpy values to plain Python values openpyxl accepts."""
    if pd.isna(value):
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if hasattr(value, "item"):
        return value.item()
    return value


def write_data_sheet(ws, df: pd.DataFrame, value_col: str) -> dict[str, str]:
    """Write the cleaned data. Returns {column name: column letter}."""
    letters = {}
    for c_idx, name in enumerate(df.columns, start=1):
        letters[name] = get_column_letter(c_idx)
        cell = ws.cell(row=1, column=c_idx, value=name)
        cell.font, cell.fill, cell.border = HEADER_FONT, HEADER_FILL, BORDER
        cell.alignment = Alignment(horizontal="center", vertical="center")

    formats = {}
    for c_idx, name in enumerate(df.columns, start=1):
        dtype = df[name].dtype
        if pd.api.types.is_datetime64_any_dtype(dtype):
            formats[c_idx] = DATE
        elif name == value_col:
            formats[c_idx] = MONEY
        elif pd.api.types.is_integer_dtype(dtype):
            formats[c_idx] = INT
        elif pd.api.types.is_float_dtype(dtype):
            formats[c_idx] = MONEY

    for r_idx, row in enumerate(df.itertuples(index=False), start=2):
        for c_idx, value in enumerate(row, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=_to_cell(value))
            cell.font, cell.border = BODY_FONT, BORDER
            if c_idx in formats:
                cell.number_format = formats[c_idx]

    for c_idx, name in enumerate(df.columns, start=1):
        longest = max(len(str(name)), *(len(str(v)) for v in df[name].head(200)))
        ws.column_dimensions[get_column_letter(c_idx)].width = min(max(longest + 3, 11), 40)

    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(df.columns))}{len(df) + 1}"
    return letters


def _section(ws, row: int, text: str, width: int = 4):
    for col in range(1, width + 1):
        ws.cell(row=row, column=col).fill = SECTION_FILL
    ws.cell(row=row, column=1, value=text).font = BOLD_FONT


def _header_row(ws, row: int, labels: list[str]):
    for col, label in enumerate(labels, start=1):
        cell = ws.cell(row=row, column=col, value=label)
        cell.font, cell.fill, cell.border = HEADER_FONT, HEADER_FILL, BORDER
        cell.alignment = Alignment(horizontal="center")


def _style_body(ws, row: int, ncols: int, formats: list[str | None], bold: bool = False):
    for col in range(1, ncols + 1):
        cell = ws.cell(row=row, column=col)
        cell.font = BOLD_FONT if bold else BODY_FONT
        cell.border = BORDER
        if formats[col - 1]:
            cell.number_format = formats[col - 1]


def write_summary_sheet(ws, df, letters, title, group_col, value_col, month_col):
    last = len(df) + 1  # last data row on the Data sheet

    def rng(col: str) -> str:
        L = letters[col]
        return f"Data!${L}$2:${L}${last}"

    val, grp = rng(value_col), rng(group_col)

    ws["A1"] = title
    ws["A1"].font = TITLE_FONT
    ws["A2"] = f"Generated {datetime.now():%Y-%m-%d %H:%M} | {len(df):,} records"
    ws["A2"].font = Font(name=FONT, size=9, italic=True, color="7F7F7F")

    # --- key metrics (all formulas) ---
    _section(ws, 4, "Key metrics")
    metrics = [
        (f"Total {value_col}", f"=SUM({val})", MONEY),
        (f"Average {value_col} per record", f"=AVERAGE({val})", MONEY),
        (f"Largest single {value_col}", f"=MAX({val})", MONEY),
        (f"Smallest single {value_col}", f"=MIN({val})", MONEY),
        ("Number of records", f"=COUNT({val})", INT),
    ]
    for i, (label, formula, fmt) in enumerate(metrics, start=5):
        ws.cell(row=i, column=1, value=label).font = BODY_FONT
        cell = ws.cell(row=i, column=2, value=formula)
        cell.number_format = fmt
        _style_body(ws, i, 2, [None, fmt])
    total_cell = "$B$5"

    # --- by group ---
    totals = df.groupby(group_col)[value_col].sum().sort_values(ascending=False)
    groups = list(totals.index)
    g_head = 12
    _section(ws, g_head - 1, f"{value_col} by {group_col}")
    _header_row(ws, g_head, [group_col, f"Total {value_col}", "Share", "Records"])
    for i, g in enumerate(groups, start=g_head + 1):
        ws.cell(row=i, column=1, value=g)
        ws.cell(row=i, column=2, value=f"=SUMIFS({val},{grp},$A{i})")
        ws.cell(row=i, column=3, value=f"=IF({total_cell}=0,0,B{i}/{total_cell})")
        ws.cell(row=i, column=4, value=f"=COUNTIFS({grp},$A{i})")
        _style_body(ws, i, 4, [None, MONEY, PCT, INT])
    g_first, g_last = g_head + 1, g_head + len(groups)
    t = g_last + 1
    ws.cell(row=t, column=1, value="Total")
    ws.cell(row=t, column=2, value=f"=SUM(B{g_first}:B{g_last})")
    ws.cell(row=t, column=3, value=f"=SUM(C{g_first}:C{g_last})")
    ws.cell(row=t, column=4, value=f"=SUM(D{g_first}:D{g_last})")
    _style_body(ws, t, 4, [None, MONEY, PCT, INT], bold=True)

    # bar chart
    bar = BarChart()
    bar.type, bar.style = "col", 10
    bar.title = f"{value_col} by {group_col}"
    bar.y_axis.title = value_col
    bar.legend = None
    bar.roundedCorners = False
    bar.x_axis.delete = False
    bar.y_axis.delete = False
    bar.title.overlay = False
    bar.y_axis.title.overlay = False
    top_last = g_first + min(len(groups), MAX_CHART_BARS) - 1
    bar.add_data(Reference(ws, min_col=2, min_row=g_head, max_row=top_last), titles_from_data=True)
    bar.set_categories(Reference(ws, min_col=1, min_row=g_first, max_row=top_last))
    bar.width, bar.height = 18, 8.5
    ws.add_chart(bar, "F4")

    # --- by month ---
    if month_col:
        mon = rng(month_col)
        months = sorted(df[month_col].unique())
        m_head = t + 3
        _section(ws, m_head - 1, f"{value_col} by month")
        _header_row(ws, m_head, ["Month", f"Total {value_col}", "Records"])
        for i, m in enumerate(months, start=m_head + 1):
            ws.cell(row=i, column=1, value=m)
            ws.cell(row=i, column=2, value=f"=SUMIFS({val},{mon},$A{i})")
            ws.cell(row=i, column=3, value=f"=COUNTIFS({mon},$A{i})")
            _style_body(ws, i, 3, [None, MONEY, INT])
        m_first, m_last = m_head + 1, m_head + len(months)

        line = LineChart()
        line.title = f"Monthly {value_col}"
        line.y_axis.title = value_col
        line.legend = None
        line.roundedCorners = False
        line.x_axis.delete = False
        line.y_axis.delete = False
        line.title.overlay = False
        line.y_axis.title.overlay = False
        line.add_data(Reference(ws, min_col=2, min_row=m_head, max_row=m_last), titles_from_data=True)
        line.set_categories(Reference(ws, min_col=1, min_row=m_first, max_row=m_last))
        line.width, line.height = 18, 8.5
        ws.add_chart(line, "F22")

    for col, width in zip("ABCD", (32, 20, 12, 12)):
        ws.column_dimensions[col].width = width
    ws.sheet_view.showGridLines = False


# ---------- orchestration ----------
def build_report(df, out_path: Path, title: str, group_col: str, value_col: str, date_col: str | None):
    df, month_col = clean_data(df, group_col, value_col, date_col)

    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"
    data = wb.create_sheet("Data")

    letters = write_data_sheet(data, df, value_col)
    write_summary_sheet(summary, df, letters, title, group_col, value_col, month_col)

    wb.calculation.fullCalcOnLoad = True  # Excel recalculates formulas on open
    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    return out_path


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Generate a formatted Excel report from a CSV/Excel file.")
    p.add_argument("input", type=Path, help="Input .csv or .xlsx file")
    p.add_argument("-o", "--output", type=Path, help="Output .xlsx path (default: reports/<name>_report_<date>.xlsx)")
    p.add_argument("--title", default="Data Report", help="Report title")
    p.add_argument("--group-by", default="Region", help="Column to group totals by (default: Region)")
    p.add_argument("--value", default="Revenue", help="Numeric column to total (default: Revenue)")
    p.add_argument("--date", default="Date", help="Date column for the monthly view; use '' to skip (default: Date)")
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s: %(message)s")
    out = args.output or Path("reports") / f"{args.input.stem}_report_{datetime.now():%Y%m%d}.xlsx"
    try:
        df = load_data(args.input)
        path = build_report(df, out, args.title, args.group_by, args.value, args.date or None)
    except (FileNotFoundError, KeyError, ValueError) as exc:
        log.error("%s", exc.args[0] if exc.args else exc)
        return 1
    log.info("Report saved to %s", path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
