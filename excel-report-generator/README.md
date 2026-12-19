# Excel Report Generator

Turn a raw CSV/Excel file into a formatted, multi-sheet Excel report in one command: key metrics, totals by category, a monthly trend and two charts. Every number on the Summary sheet is a **live formula** (`SUM`, `SUMIFS`, `COUNTIFS`), so the report updates if the Data sheet is edited.

**Problem it solves:** manually building the same weekly/monthly report in Excel (pivot, formatting, charts) takes 30+ minutes. This does it in seconds, identically every time.

## Features
- Reads `.csv` / `.xlsx`, validates columns and cleans bad rows (non-numeric values, invalid dates) with warnings
- Summary sheet: total, average, min, max, record count, totals and share by group, monthly totals
- Bar chart (by group) and line chart (by month)
- Data sheet with styled header, frozen header row, filters and auto-sized columns
- Clear error messages instead of stack traces; non-zero exit code on failure
- Unit tests (`pytest`)

## Setup
```bash
pip install -r requirements.txt
```

## Usage
```bash
# 1. (optional) create demo data
python make_sample_data.py

# 2. generate the report
python report_generator.py sample_data/sales.csv \
    --group-by Region --value Revenue --date Date \
    --title "Sales Report 2026" -o reports/sales_report.xlsx
```

| Option | Meaning | Default |
|---|---|---|
| `input` | CSV or Excel file | required |
| `--group-by` | Column to group totals by | `Region` |
| `--value` | Numeric column to total | `Revenue` |
| `--date` | Date column for monthly view (`''` to skip) | `Date` |
| `--title` | Report title | `Data Report` |
| `-o` | Output path | `reports/<name>_report_<date>.xlsx` |

Works with any data: e.g. `--group-by Department --value Salary --date JoinDate`.

## Run automatically (the "automation" part)
- **Windows Task Scheduler:** run `python report_generator.py data.csv ...` every Monday at 9:00
- **Linux/macOS cron:** `0 9 * * 1 cd /path/to/project && python report_generator.py data.csv`

## Tests
```bash
python -m pytest -q
```

## Ideas to extend
- Email the finished report with `smtplib`
- Add a pivot by two columns (e.g. Region x Product)
- Read from a database or API instead of a file
- Add a simple Streamlit/Tkinter front end

## Tech
Python, pandas, openpyxl
