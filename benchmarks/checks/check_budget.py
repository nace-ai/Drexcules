"""Marketing's Q4 Conferences line is 42,000 and nothing else changed, except that the Summary sheet's two Marketing
totals that include it (Q4, FY2026) may be left as they were or moved by exactly the difference (or be a formula),
as check_wb.py accepts: the Summary holds typed totals, and a run that keeps them matching is not wrong.
  check_budget.py <original repo>"""

import subprocess
import sys

import openpyxl

f = "finance/Budget_FY2026.xlsx"
new, old = openpyxl.load_workbook(f, data_only=True), openpyxl.load_workbook(sys.argv[1] + "/" + f, data_only=True)
written = openpyxl.load_workbook(f)  # formulas as written (data_only reads a new formula as None)
assert new.sheetnames == old.sheetnames, new.sheetnames
delta = None
for ws in old.worksheets:
    for row in ws.iter_rows():
        for c in row:
            if ws.title == "Marketing" and ws.cell(c.row, 1).value == "Conferences" and c.column == 5:
                delta = 42000 - c.value
assert delta is not None, "no Marketing Conferences Q4 cell in the original"
for ws in old.worksheets:
    for row in ws.iter_rows():
        for c in row:
            v = new[ws.title][c.coordinate].value
            if ws.title == "Marketing" and ws.cell(c.row, 1).value == "Conferences" and c.column == 5:
                assert v in (42000, 42000.0), v
            elif ws.title == "Summary" and ws.cell(c.row, 1).value == "Marketing" and c.column in (5, 6):
                w = written[ws.title][c.coordinate].value
                ok = v in (c.value, c.value + delta) or (isinstance(w, str) and w.startswith("="))
                assert ok, (ws.title, c.coordinate, c.value, v)
            else:
                assert v == c.value, (ws.title, c.coordinate, c.value, v)
sys.exit(subprocess.call([sys.executable, sys.argv[0].replace("check_budget", "same_except"), sys.argv[1], f]))
