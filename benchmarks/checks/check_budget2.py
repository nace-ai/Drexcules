import subprocess
import sys

import openpyxl

f = "finance/Budget_FY2026.xlsx"
new, old = openpyxl.load_workbook(f, data_only=True), openpyxl.load_workbook(sys.argv[1] + "/" + f, data_only=True)
assert new.sheetnames == old.sheetnames, new.sheetnames
for ws in old.worksheets:
    for row in ws.iter_rows():
        for c in row:
            v = new[ws.title][c.coordinate].value
            label = ws.cell(c.row, 1).value
            if ws.title == "Operations" and label == "Rent" and c.column == 5:
                assert v in (46000, 46000.0), v
            elif ws.title == "Summary" and label == "Operations" and c.column in (5, 6):
                assert v in (c.value, c.value + 1500), (c.coordinate, c.value, v)  # totals: kept or kept consistent
            else:
                assert v == c.value, (ws.title, c.coordinate, c.value, v)
sys.exit(subprocess.call([sys.executable, sys.argv[0].replace("check_budget2", "same_except"), sys.argv[1], f]))
