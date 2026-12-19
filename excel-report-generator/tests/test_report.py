import sys
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import report_generator as rg  # noqa: E402


@pytest.fixture
def df():
    return pd.DataFrame(
        {
            "Date": ["2026-01-05", "2026-01-20", "2026-02-03", "not a date"],
            "Region": ["North", "South", "North", "East"],
            "Revenue": [100, 200, "300", 50],
        }
    )


def test_clean_drops_bad_rows(df):
    cleaned, month_col = rg.clean_data(df, "Region", "Revenue", "Date")
    assert len(cleaned) == 3  # bad date row removed
    assert month_col == "Month"
    assert set(cleaned["Month"]) == {"2026-01", "2026-02"}


def test_missing_column_gives_helpful_error(df):
    with pytest.raises(KeyError, match="Available"):
        rg.clean_data(df, "Country", "Revenue", "Date")


def test_report_has_sheets_and_formulas(df, tmp_path):
    out = rg.build_report(df, tmp_path / "r.xlsx", "Test", "Region", "Revenue", "Date")
    wb = load_workbook(out)
    assert wb.sheetnames == ["Summary", "Data"]
    summary = wb["Summary"]
    assert summary["B5"].value.startswith("=SUM(")
    formulas = [c.value for row in summary.iter_rows() for c in row if isinstance(c.value, str)]
    assert any(f.startswith("=SUMIFS(") for f in formulas)
    assert len(summary._charts) == 2


def test_cli_returns_error_for_missing_file(tmp_path):
    assert rg.main([str(tmp_path / "nope.csv")]) == 1
