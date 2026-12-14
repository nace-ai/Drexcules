"""Generate the 104-file fictional shared drive used in the document trials."""

import argparse
import csv
import datetime as dt
import json
import random
from pathlib import Path

import docx
import duckdb
import openpyxl
import pymupdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT: Path
R = random.Random(20261114)
ARIAL = Path("/System/Library/Fonts/Supplemental/Arial.ttf")
FONT: str
ANSWERS: dict[str, object] = {}

FILLER = [
    "The parties shall cooperate in good faith to carry out the purposes of this Agreement.",
    "Headings are for convenience only and do not affect the interpretation of any provision.",
    "No waiver of any breach shall be deemed a waiver of any other or subsequent breach.",
    "Each party shall bear its own costs in connection with the negotiation of this document.",
    "If any provision is held invalid, the remaining provisions shall continue in full force and effect.",
    "This document may be executed in counterparts, each of which shall be deemed an original.",
    "All amounts are stated in United States dollars unless expressly noted otherwise.",
    "Notices delivered by email are effective when sent, provided no bounce message is received.",
]
HANDBOOK_FILLER = [
    "Managers are expected to discuss this policy with new team members during their first week.",
    "Questions about this section can be sent to people-ops@larkspur.example at any time.",
    "Exceptions require written approval from the department head and People Operations.",
    "This policy applies to all full-time and part-time employees unless stated otherwise.",
    "We review this section every year and announce changes in the all-hands meeting.",
    "Records related to this policy are kept for seven years in the HR information system.",
]


def para(pool: list[str], n: int) -> str:
    return " ".join(R.choice(pool) for _ in range(n))


# ------------------------------------------------------------------ PDFs
def pdf(path: Path, pages: list[list[str]], toc: list[tuple[int, str, int]] | None = None) -> None:
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page(width=612, height=792)
        y = 60
        for line in lines:
            size = 15 if line.startswith("# ") else 12.5 if line.startswith("## ") else 10
            text = line.lstrip("# ")
            box = pymupdf.Rect(60, y, 552, 760)
            # wrap by hand: insert_textbox returns the space left (negative when it overflows)
            words, cur, out = text.split(), "", []
            for w in words:
                if pymupdf.get_text_length(cur + " " + w, fontsize=size) > 480:
                    out.append(cur)
                    cur = w
                else:
                    cur = (cur + " " + w).strip()
            out.append(cur)
            for o in out:
                page.insert_text((60, y), o, fontsize=size, fontname="helv")
                y += size * 1.45
            y += 6
            assert y < 780, (path, line[:40])
            del box
    if toc:
        doc.set_toc(toc)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)


def scanned_pdf(path: Path, lines: list[str]) -> None:
    """A memo printed and scanned: an image of the page, no text layer, slightly askew and noisy."""
    w, h = 1700, 2200
    img = Image.new("L", (w, h), 250)
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT, 34)
    big = ImageFont.truetype(FONT, 52)
    y = 170
    for line in lines:
        f = big if line.startswith("# ") else font
        d.text((150, y), line.lstrip("# "), fill=25, font=f)
        y += 70 if line.startswith("# ") else 52
    img = img.rotate(0.6, fillcolor=250, resample=Image.BICUBIC).filter(ImageFilter.GaussianBlur(0.6))
    for _ in range(4000):  # specks
        d2 = ImageDraw.Draw(img)
        x, yy = R.randrange(w), R.randrange(h)
        d2.point((x, yy), fill=R.randrange(120, 200))
    tmp = path.with_suffix(".png")
    img.save(tmp)
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_image(page.rect, filename=str(tmp))
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(path)
    tmp.unlink()


def handbook() -> None:
    sections = [
        (
            "Welcome to Larkspur",
            [
                "Larkspur Analytics helps regional retailers forecast demand.",
                "This handbook explains how we work together.",
            ],
        ),
        (
            "Equal Opportunity",
            ["Larkspur is an equal opportunity employer and does not discriminate on any protected basis."],
        ),
        (
            "Working Hours",
            [
                "Core collaboration hours are 10:00 to 15:00 Pacific time, Monday to Thursday.",
                "Fridays are meeting-free.",
            ],
        ),
        (
            "Remote Work",
            [
                "Employees may work remotely up to four days a week with their manager's agreement.",
                "Remote employees receive a monthly remote work stipend of $60 for internet and utilities, paid with the "
                "first payroll of each month.",
            ],
        ),
        (
            "Paid Time Off",
            [
                "Full-time employees accrue 20 days of paid time off (PTO) per calendar year, 1.67 days per month.",
                "Up to 5 unused PTO days carry over into the next calendar year. Carried-over days expire if they are "
                "not used by March 31 of that year; any other unused days are forfeited on December 31.",
                "PTO requests of more than three consecutive days need two weeks' notice in the HR system.",
            ],
        ),
        (
            "Sick Leave",
            ["Employees receive 10 paid sick days per year, separate from PTO.", "Sick days do not carry over."],
        ),
        ("Holidays", ["Larkspur observes 11 company holidays, listed each December for the following year."]),
        (
            "Parental Leave",
            ["Birth and adoptive parents receive 16 weeks of paid parental leave after 90 days of employment."],
        ),
        (
            "Travel and Expenses",
            [
                "Book travel through the company travel portal at least 14 days ahead when possible.",
                "Meals while traveling are reimbursed up to $75 per day, including tips; alcohol is not reimbursed.",
                "Submit receipts within 30 days of the expense.",
            ],
        ),
        (
            "Equipment",
            [
                "Each employee receives a laptop, which is replaced every three years.",
                "Lost equipment must be reported within 24 hours.",
            ],
        ),
        (
            "Information Security",
            [
                "Use the company password manager and enable two-factor authentication everywhere.",
                "Report phishing to security@larkspur.example.",
            ],
        ),
        (
            "Code of Conduct",
            [
                "Treat colleagues, clients and partners with respect.",
                "Conflicts of interest must be disclosed to your manager.",
            ],
        ),
        (
            "Performance Reviews",
            ["Reviews happen twice a year, in April and October.", "Compensation changes take effect on July 1."],
        ),
        (
            "Leaving Larkspur",
            ["Please give at least two weeks' notice.", "Unused PTO is paid out where state law requires it."],
        ),
    ]
    pages, toc = (
        [["# Larkspur Analytics Employee Handbook", "Version 2026.1 — effective January 1, 2026", "People Operations"]],
        [(1, "Cover", 1)],
    )
    for title, body in sections:
        page = [f"# {len(toc)}. {title}"]
        for b in body:
            page.append(b)
            page.append(para(HANDBOOK_FILLER, 3))
        page.append(para(HANDBOOK_FILLER, 4))
        pages.append(page)
        toc.append((1, f"{len(toc)}. {title}", len(pages)))
        if R.random() < 0.5:
            pages.append([f"## {title} (continued)", para(HANDBOOK_FILLER, 5), para(HANDBOOK_FILLER, 5)])
    pdf(ROOT / "hr" / "Employee_Handbook_2026.pdf", pages, toc)
    ANSWERS["handbook_carryover"] = {"days": 5, "expires": "March 31"}
    ANSWERS["handbook_meals"] = 75


def msa() -> None:
    clauses = [
        (
            "1. Definitions",
            ['"Services" means the data engineering services described in each Statement of Work (SOW).'],
        ),
        (
            "2. Services",
            [
                'Brightline Data Services, Inc. ("Provider") will perform the Services for Larkspur Analytics LLC ("Customer").'
            ],
        ),
        (
            "3. Fees and Payment",
            [
                "Fees are set out in each SOW. Invoices are due net 30 from receipt.",
                "Late amounts accrue interest at 1% per month.",
            ],
        ),
        (
            "4. Term and Renewal",
            [
                'This Agreement begins on January 1, 2025 and continues until December 31, 2026 (the "Initial Term").',
                "It then renews automatically for successive one-year terms unless either party gives written notice of "
                "non-renewal at least sixty (60) days before the end of the then-current term.",
            ],
        ),
        (
            "5. Termination for Cause",
            [
                "Either party may terminate on 30 days' notice if the other materially breaches and does not cure within that period."
            ],
        ),
        (
            "6. Confidentiality",
            ["Each party will protect the other's Confidential Information with at least reasonable care."],
        ),
        ("7. Data Protection", ["Provider processes Customer Data only on Customer's documented instructions."]),
        ("8. Intellectual Property", ["Customer owns all deliverables upon payment in full."]),
        (
            "9. Warranties",
            ["Provider warrants that the Services will be performed in a professional and workmanlike manner."],
        ),
        (
            "10. Indemnification",
            [
                "Provider will defend Customer against third-party claims that a deliverable infringes intellectual property rights."
            ],
        ),
        (
            "11. Limitation of Liability",
            [
                "Except for the Excluded Claims, each party's aggregate liability arising out of this Agreement will not "
                "exceed the fees paid or payable by Customer under this Agreement in the twelve (12) months preceding the "
                "event giving rise to the claim.",
                '"Excluded Claims" means breaches of Section 6 (Confidentiality) and Section 7 (Data Protection), for '
                "which the cap is three times (3x) those fees, and a party's indemnification obligations, which are uncapped.",
                "Neither party is liable for indirect, consequential or punitive damages.",
            ],
        ),
        ("12. Insurance", ["Provider maintains professional liability insurance of at least $2,000,000 per claim."]),
        (
            "13. Notices",
            ["Notices go to the addresses on the signature page, with a copy by email to legal@larkspur.example."],
        ),
        ("14. General", ["This Agreement is governed by the laws of the State of Oregon."]),
    ]
    pages = [
        [
            "# Master Services Agreement",
            "between Brightline Data Services, Inc. and Larkspur Analytics LLC",
            "Effective Date: January 1, 2025",
        ]
    ]
    toc = [(1, "Cover", 1)]
    page: list[str] = []
    for i, (title, body) in enumerate(clauses):
        if i % 2 == 0 and page:
            pages.append(page)
            page = []
        page.append(f"## {title}")
        toc.append((1, title, len(pages) + 1))
        page += body
        page.append(para(FILLER, 2))
    pages.append(page)
    pages.append(
        [
            "## Signatures",
            "Brightline Data Services, Inc. — By: Priya Natarajan, COO",
            "Larkspur Analytics LLC — By: Dana Whitfield, CEO",
        ]
    )
    pdf(ROOT / "contracts" / "Brightline_MSA_signed.pdf", pages, toc)
    sow = [
        [
            "# Statement of Work No. 3",
            "under the Master Services Agreement between Brightline Data Services, Inc. and Larkspur Analytics LLC",
            "Scope: maintain the demand-forecast data pipeline and the nightly retailer feeds.",
            "Fees: $18,400 per month, invoiced monthly in arrears.",
            "Service levels: nightly feeds delivered by 06:00 Pacific on 98% of days; a missed month earns a 5% credit.",
            para(FILLER, 4),
        ],
    ]
    pdf(ROOT / "contracts" / "Brightline_SOW_3.pdf", sow)
    ANSWERS["msa_cap"] = "twelve months of fees; 3x for confidentiality/data protection; indemnification uncapped"
    ANSWERS["msa_notice"] = "60 days before Dec 31 2026 (by Nov 1 2026)"


def memo() -> None:
    scanned_pdf(
        ROOT / "hr" / "memo_remote_stipend_scan.pdf",
        [
            "# MEMORANDUM",
            "To: All employees",
            "From: People Operations",
            "Date: March 9, 2026",
            "Re: Remote work stipend",
            "",
            "Effective April 1, 2026, the monthly remote work stipend",
            "increases from $60 to $85 per month. The new amount is paid",
            "with the first payroll of each month and replaces the",
            "amount stated in section 4 of the Employee Handbook.",
            "",
            "Questions: people-ops@larkspur.example",
        ],
    )
    ANSWERS["stipend"] = {"amount": 85, "since": "April 1, 2026"}


# ------------------------------------------------------------------ Word
def lease() -> None:
    d = docx.Document()
    d.add_heading("Commercial Lease Agreement — 418 Harbor Street, Suite 300", 0)
    d.add_paragraph(
        'This Lease is made on January 10, 2024 between Pier Nine Properties LP ("Landlord") and Larkspur Analytics LLC ("Tenant").'
    )
    clauses = [
        (
            "Premises",
            [
                "Landlord leases to Tenant approximately 6,200 rentable square feet on the third floor of 418 Harbor Street."
            ],
        ),
        ("Term", ["The Term is sixty (60) months, beginning February 1, 2024 and ending January 31, 2029."]),
        (
            "Base Rent",
            [
                "Base Rent is $14,250 per month for the first lease year and increases by three percent (3%) on each anniversary of the commencement date."
            ],
        ),
        (
            "Security Deposit",
            [
                "Tenant has paid a security deposit of $28,500, to be returned within 30 days after the end of the Term less any amounts owed."
            ],
        ),
        ("Use", ["The Premises may be used for general office purposes only."]),
        (
            "Maintenance and Repairs",
            [
                "Landlord maintains the roof, structure and building systems; Tenant maintains the interior of the Premises."
            ],
        ),
        ("Insurance", ["Tenant carries commercial general liability insurance of at least $1,000,000 per occurrence."]),
        (
            "Assignment and Subletting",
            ["Tenant may not assign or sublet without Landlord's consent, which will not be unreasonably withheld."],
        ),
        (
            "Early Termination",
            [
                "Tenant may terminate this Lease effective on any date after the thirty-sixth (36th) month of the Term by "
                "giving Landlord at least one hundred twenty (120) days' prior written notice.",
                "With the notice, Tenant must pay a termination fee equal to four (4) months of the then-current Base Rent, "
                "plus the unamortized portion of the leasing commissions paid by Landlord for this Lease.",
            ],
        ),
        (
            "Renewal Option",
            [
                "Tenant has one option to renew for three (3) years at 95% of fair market rent, exercised by notice at least nine (9) months before the Term ends."
            ],
        ),
        (
            "Default",
            [
                "If Tenant fails to pay rent within ten (10) days after notice, Landlord may pursue the remedies the law allows."
            ],
        ),
        ("Notices", ["Notices to Landlord go to Pier Nine Properties LP, 12 Wharf Road, Portland, OR 97209."]),
    ]
    for i, (title, body) in enumerate(clauses, 1):
        d.add_heading(f"{i}. {title}", 1)
        for b in body:
            d.add_paragraph(b)
        d.add_paragraph(para(FILLER, 3))
    t = d.add_table(rows=1, cols=2)
    t.rows[0].cells[0].text, t.rows[0].cells[1].text = "Lease year", "Monthly Base Rent"
    rent = 14250.0
    for y in range(1, 6):
        r = t.add_row().cells
        r[0].text, r[1].text = str(y), f"${rent:,.2f}"
        rent *= 1.03
    (ROOT / "contracts").mkdir(parents=True, exist_ok=True)
    d.save(ROOT / "contracts" / "Harbor_St_Lease_2024.docx")
    ANSWERS["lease_termination"] = {
        "notice_days": 120,
        "fee": "4 months of then-current Base Rent + unamortized commissions",
    }


# ------------------------------------------------------------------ spreadsheets and tables
def budget() -> None:
    wb = openpyxl.Workbook()
    depts = {
        "Engineering": [
            "Salaries",
            "Contractors",
            "Cloud hosting",
            "Software licenses",
            "Hardware",
            "Training",
            "Conferences",
        ],
        "Marketing": [
            "Salaries",
            "Paid search",
            "Events",
            "Conferences",
            "Content production",
            "Brand",
            "Software licenses",
        ],
        "Operations": ["Salaries", "Rent", "Utilities", "Insurance", "Office supplies", "Legal", "Accounting"],
    }
    totals = {}
    summary = wb.active
    summary.title = "Summary"
    summary.append(["Larkspur Analytics — FY2026 operating budget (USD)"])
    summary.append([])
    summary.append(["Department", "Q1", "Q2", "Q3", "Q4", "FY2026"])
    for dept, items in depts.items():
        ws = wb.create_sheet(dept)
        ws.append([f"FY2026 {dept} budget (USD) — approved 2025-12-04"])
        ws.append(["Line item", "Q1", "Q2", "Q3", "Q4", "Owner"])
        qs = [0, 0, 0, 0]
        for item in items:
            base = R.randrange(8, 160) * 500 if item != "Salaries" else R.randrange(380, 900) * 1000
            row = [base + R.randrange(-4, 5) * 500 for _ in range(4)]
            qs = [a + b for a, b in zip(qs, row, strict=True)]
            ws.append([item, *row, R.choice(["Dana", "Marco", "Aisha", "Wen"])])
        totals[dept] = qs
        summary.append([dept, *qs, sum(qs)])
    path = ROOT / "finance" / "Budget_FY2026.xlsx"
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    ANSWERS["budget_eng_q3"] = totals["Engineering"][2]
    ANSWERS["budget_mkt_conferences_q4_before"] = next(
        r[4].value for r in wb["Marketing"].iter_rows(min_row=3) if r[0].value == "Conferences"
    )


VENDORS = [
    ("Acme Supplies", "Rosa Delgado", "billing@acme-supplies.example", "net 30"),
    ("Northwind Cloud", "Ken Ito", "invoices@northwind.example", "net 15"),
    ("Brightline Data Services", "Priya Natarajan", "ar@brightline.example", "net 30"),
    ("Pier Nine Properties", "Tom Hale", "rent@piernine.example", "due 1st"),
    ("Cobalt Legal", "Ana Ruiz", "billing@cobaltlegal.example", "net 30"),
    ("Juniper Office Co", "Lee Park", "orders@juniper.example", "net 30"),
    ("Tern Travel", "Sam Okafor", "accounts@terntravel.example", "card"),
]


def tables() -> None:
    with (ROOT / "finance" / "vendors.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["vendor", "contact", "email", "terms"])
        w.writerows(VENDORS)
    cats = {
        "Acme Supplies": "Supplies",
        "Northwind Cloud": "Cloud",
        "Brightline Data Services": "Contractors",
        "Pier Nine Properties": "Rent",
        "Cobalt Legal": "Legal",
        "Juniper Office Co": "Supplies",
        "Tern Travel": "Travel",
    }
    rows, nw_h1 = [], 0.0
    day = dt.date(2026, 1, 1)
    while day <= dt.date(2026, 10, 31):
        for _ in range(R.randrange(10, 26)):
            vendor = R.choice([v[0] for v in VENDORS] + ["Tern Travel"] * 3 + ["Juniper Office Co"] * 2)
            amount = round(R.uniform(12, 900) if vendor != "Northwind Cloud" else R.uniform(40, 2400), 2)
            if vendor == "Northwind Cloud" and day < dt.date(2026, 7, 1):
                nw_h1 += amount
            rows.append(
                [
                    day.isoformat(),
                    vendor,
                    cats[vendor],
                    f"{amount:.2f}",
                    R.choice(["4471", "9023", "1188"]),
                    R.choice(["", "monthly", "q-end", "reimb", "card"]),
                ]
            )
        day += dt.timedelta(days=1)
    with (ROOT / "finance" / "transactions_2026.csv").open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "vendor", "category", "amount_usd", "card_last4", "memo"])
        w.writerows(rows)
    ANSWERS["northwind_h1"] = round(nw_h1, 2)

    teams = ["Data Science", "Engineering", "Sales", "Customer Success", "Operations", "Marketing"]
    people = []
    first = [
        "Ava",
        "Ben",
        "Chloe",
        "Dev",
        "Elena",
        "Femi",
        "Gus",
        "Hana",
        "Ivan",
        "Jia",
        "Kofi",
        "Lena",
        "Mo",
        "Nia",
        "Omar",
        "Pia",
    ]
    last = ["Ng", "Ortiz", "Patel", "Quinn", "Rossi", "Sato", "Tran", "Usman", "Vega", "Wolfe", "Xu", "Young", "Zhou"]
    for i in range(1, 121):
        team = R.choice(teams)
        salary = R.randrange(70, 210) * 1000 + (15000 if team == "Data Science" else 0)
        people.append(
            (
                f"E{i:04d}",
                f"{R.choice(first)} {R.choice(last)}",
                team,
                salary,
                (dt.date(2018, 1, 1) + dt.timedelta(days=R.randrange(0, 2900))).isoformat(),
            )
        )
    ds = [p[3] for p in people if p[2] == "Data Science"]
    ANSWERS["ds_avg_salary"] = round(sum(ds) / len(ds))
    con = duckdb.connect()
    con.execute(
        "CREATE TABLE p (employee_id VARCHAR, name VARCHAR, team VARCHAR, annual_salary_usd INTEGER, start_date DATE)"
    )
    con.executemany("INSERT INTO p VALUES (?, ?, ?, ?, ?)", people)
    con.execute(f"COPY p TO '{ROOT / 'finance' / 'payroll_2026Q1.parquet'}' (FORMAT parquet)")


def invoices(year: int = 2026) -> None:
    open_acme, n = [], 0
    for month in range(1, 11 if year == 2026 else 13):
        for vendor in ["Acme Supplies", "Juniper Office Co", "Cobalt Legal", "Northwind Cloud"]:
            if R.random() < 0.25 and vendor != "Acme Supplies":
                continue
            n += 1
            number = f"INV-{year}-{n:03d}"
            date = dt.date(year, month, R.randrange(1, 28))
            items = [
                (
                    R.choice(
                        [
                            "Printer paper (case)",
                            "Toner cartridge",
                            "Desk chair",
                            "Monitor arm",
                            "Coffee beans 5lb",
                            "Legal review hours",
                            "Cloud compute (TB-hours)",
                            "Storage (TB-month)",
                            "Whiteboard",
                        ]
                    ),
                    R.randrange(1, 12),
                    R.randrange(15, 420),
                )
                for _ in range(R.randrange(2, 6))
            ]
            total = sum(q * p for _, q, p in items)
            paid = year < 2026 or month <= 7 or R.random() < 0.35
            status = (
                f"PAID on {(date + dt.timedelta(days=R.randrange(5, 30))).isoformat()}"
                if paid
                else "OPEN — payment due " + (date + dt.timedelta(days=30)).isoformat()
            )
            if vendor == "Acme Supplies" and not paid:
                open_acme.append((number, total))
            lines = [
                f"# INVOICE {number}",
                f"From: {vendor}",
                "Bill to: Larkspur Analytics LLC, 418 Harbor Street, Suite 300, Portland, OR",
                f"Invoice date: {date.isoformat()}",
                f"Status: {status}",
                "",
                "Item | Qty | Unit price | Amount",
            ]
            lines += [f"{name} | {q} | ${p:,.2f} | ${q * p:,.2f}" for name, q, p in items]
            lines += [f"Total due: ${total:,.2f}", "Thank you for your business."]
            safe = vendor.split()[0]
            pdf(ROOT / "invoices" / str(year) / f"{number}_{safe}.pdf", [lines])
    if year == 2026:
        ANSWERS["acme_open"] = {"invoices": [i for i, _ in open_acme], "total": sum(t for _, t in open_acme)}


def archive() -> None:
    """The bulk a real shared drive has: board minutes, an old lease, quotes, a long report."""
    for month in range(1, 13):
        pdf(
            ROOT / "archive" / "board" / f"Board_minutes_2025-{month:02d}.pdf",
            [
                [
                    f"# Board of Directors — minutes, {dt.date(2025, month, 1):%B %Y}",
                    "Present: D. Whitfield (chair), M. Conti, A. Bello, W. Zhang; counsel by phone.",
                    f"Financials: revenue for the month was ${R.randrange(380, 720) * 1000:,}; cash runway {R.randrange(14, 30)} months.",
                    R.choice(
                        [
                            "The board approved the FY plan.",
                            "The board discussed the Brightline engagement.",
                            "The board reviewed hiring for Data Science.",
                            "No resolutions were passed.",
                        ]
                    ),
                    para(FILLER, 4),
                ]
            ],
        )
    d = docx.Document()
    d.add_heading("Office Lease — 77 Alder Avenue (expired)", 0)
    d.add_paragraph("Lease between Alder Holdings and Larkspur Analytics LLC, 2019-2023.")
    d.add_heading("Early Termination", 1)
    d.add_paragraph("Tenant may terminate on sixty (60) days' notice with a fee of two (2) months' rent.")
    d.add_paragraph(para(FILLER, 6))
    (ROOT / "archive").mkdir(parents=True, exist_ok=True)
    d.save(ROOT / "archive" / "Alder_Ave_Lease_2019.docx")
    for i, vendor in enumerate(
        ["Juniper Office Co", "Tern Travel", "Cobalt Legal", "Acme Supplies", "Northwind Cloud"]
    ):
        q = docx.Document()
        q.add_heading(f"Quote Q-2025-{i + 11} from {vendor}", 0)
        q.add_paragraph(f"Valid for 30 days. Total: ${R.randrange(2, 90) * 100:,}. {para(FILLER, 3)}")
        q.save(ROOT / "archive" / "quotes" / f"Quote_{vendor.split()[0]}_2025.docx") if (
            ROOT / "archive" / "quotes"
        ).mkdir(exist_ok=True) is None else None
    pages = [
        ["# Regional Retail Demand Report 2025", "Prepared by Larkspur Analytics for its clients", para(FILLER, 3)]
    ]
    regions = [
        "Pacific Northwest",
        "Northern California",
        "Mountain West",
        "Southwest",
        "Great Lakes",
        "Northeast",
        "Southeast",
        "Gulf Coast",
    ]
    for r in regions:
        for part in ("overview", "seasonality", "categories", "outlook"):
            pages.append(
                [
                    f"## {r}: {part}",
                    f"In 2025 the {r} region's demand {R.choice(['grew', 'fell', 'held steady'])} "
                    f"by {R.randrange(0, 9)}.{R.randrange(0, 9)}% year over year in the {part} we track.",
                    para(FILLER, 4),
                ]
            )
    pdf(ROOT / "archive" / "reports" / "Retail_Demand_Report_2025.pdf", pages)


def notes() -> None:
    folder = ROOT / "notes"
    folder.mkdir(parents=True, exist_ok=True)
    for date, items in [
        (
            "2026-10-02",
            [
                "Office move: decided to stay at Harbor St through at least 2027.",
                "Budget: Marketing asks for more conference money.",
            ],
        ),
        (
            "2026-10-16",
            ["Brightline: pipeline incidents down to one this month.", "Hiring: two Data Science offers out."],
        ),
        (
            "2026-10-30",
            [
                "Brightline: evaluate whether to renew the MSA or bring the pipeline in-house.",
                "IT: laptop refresh for the Sales team in November.",
            ],
        ),
    ]:
        (folder / f"{date}_ops_meeting.md").write_text(
            f"# Ops meeting {date}\n\nAttendees: Dana, Marco, Aisha, Wen\n\n## Discussion\n\n"
            + "".join(f"- {i}\n" for i in items)
            + "\n## Action items\n\n- Marco: update the vendor list\n- Wen: circulate the Q4 forecast\n"
        )
    (ROOT / "README.txt").write_text(
        "Larkspur Analytics shared drive.\n\ncontracts/  signed agreements\nfinance/    budgets, payroll, card transactions, vendor list\n"
        "hr/         handbook and HR memos\ninvoices/   supplier invoices by year\nnotes/      meeting notes\n"
    )


def main():
    global ROOT, FONT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="A new folder for the drive")
    parser.add_argument(
        "--font",
        default=str(ARIAL) if ARIAL.is_file() else "DejaVuSans.ttf",
        help="TrueType face for the scanned memo (the comparison used Arial)",
    )
    args = parser.parse_args()
    ROOT = args.output.absolute()
    answers = ROOT.with_name(ROOT.name + ".answers.json")
    if ROOT.exists() or ROOT.is_symlink() or answers.exists() or answers.is_symlink():
        parser.error("Choose an unused output path and answer key location")
    FONT = args.font
    ImageFont.truetype(FONT, 34)
    ROOT.mkdir(parents=True)
    handbook()
    msa()
    memo()
    lease()
    budget()
    tables()
    invoices(2026)
    invoices(2025)
    archive()
    notes()

    with answers.open("x", encoding="utf-8") as sink:
        json.dump(ANSWERS, sink, indent=1, default=str)
    print(f"Wrote {sum(p.is_file() for p in ROOT.rglob('*'))} files to {ROOT} and a separate key to {answers}")


if __name__ == "__main__":
    main()
