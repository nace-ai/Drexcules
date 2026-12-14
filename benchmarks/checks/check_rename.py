import subprocess
import sys

import openpyxl

F = "finance/Budget_FY2026.xlsx"
old, new = openpyxl.load_workbook(sys.argv[1] + "/" + F), openpyxl.load_workbook(F)
assert old.sheetnames == new.sheetnames
for ws in old.worksheets:
    for row in ws.iter_rows():
        for c in row:
            v = new[ws.title][c.coordinate].value
            want = "Search ads" if (ws.title, c.value) == ("Marketing", "Paid search") else c.value
            assert v == want, (ws.title, c.coordinate, c.value, v)
sys.exit(subprocess.call([sys.executable, sys.argv[0].replace("check_rename", "same_except"), sys.argv[1], F]))
