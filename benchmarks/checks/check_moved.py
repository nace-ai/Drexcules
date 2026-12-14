import json
import subprocess
import sys
from pathlib import Path

orig = Path(sys.argv[1])
open_ = set(json.loads(Path(str(orig) + ".answers.json").read_text())["acme_open"]["invoices"])
acme = sorted(p.name for p in (orig / "invoices/2026").glob("*_Acme.pdf"))
paid = [n for n in acme if n.split("_")[0] not in open_]
for n in paid:
    assert Path("invoices/2026/paid", n).is_file() and not Path("invoices/2026", n).exists(), n
for n in acme:
    if n not in paid:
        assert Path("invoices/2026", n).is_file(), n
moved = [f"invoices/2026/{n}" for n in paid] + [f"invoices/2026/paid/{n}" for n in paid]
sys.exit(subprocess.call([sys.executable, sys.argv[0].replace("check_moved", "same_except"), str(orig), *moved]))
