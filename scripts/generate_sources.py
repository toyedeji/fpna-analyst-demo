#!/usr/bin/env python3
"""
Generate the three synthetic sources for the FP&A analyst sample tenant
(a fictional EV-components / battery-module manufacturer, "Voltare Components").

  data/drive/     -> financial reality   (actuals, budget, prior year, balance sheet)
  data/airtable/  -> forward assumptions  (the planning / reforecast layer)
  data/gmail/     -> operational signals  (inbox events that predict variance)

Design rule that makes the whole system trustworthy:
  actual = budget + sum(driver deltas)
so every variance bridge reconciles to the cent, and each Gmail "signal" is
authored to map onto a specific driver delta that later appears in actuals.
"""
import csv, json, os, random, math
from datetime import date

random.seed(20260619)
ROOT = os.path.join(os.path.dirname(__file__), "..", "data")
DRIVE = os.path.join(ROOT, "drive")
AIRTABLE = os.path.join(ROOT, "airtable")
GMAIL = os.path.join(ROOT, "gmail")
for d in (DRIVE, AIRTABLE, GMAIL):
    os.makedirs(d, exist_ok=True)

PLANTS = [
    {"plant_id": "PLT-NA", "name": "Sparta, MI (NA)",      "region": "North America"},
    {"plant_id": "PLT-EU", "name": "Wroclaw, PL (EU)",     "region": "Europe"},
    {"plant_id": "PLT-AP", "name": "Penang, MY (APAC)",    "region": "Asia Pacific"},
]
LINES = [
    {"line_id": "STD", "name": "Standard Modules", "ev": False},
    {"line_id": "EVP", "name": "EV Premium Packs", "ev": True},
]
MONTHS_2025 = [f"2025-{m:02d}" for m in range(1, 13)]
MONTHS_2024 = [f"2024-{m:02d}" for m in range(1, 13)]

# ---- P&L account structure (shared chart) ---------------------------------
ACCOUNTS = [
    ("4000", "Product Revenue",        "Revenue", "rev"),
    ("5000", "Materials (Cells/Battery)", "COGS",  "battery"),
    ("5100", "Other Materials",        "COGS",    "matl"),
    ("5200", "Direct Labor",           "COGS",    "labor"),
    ("5300", "Freight & Logistics",    "COGS",    "freight"),
    ("5400", "Plant Overhead",         "COGS",    "ovh"),
    ("6000", "Salaries & Admin",       "OpEx",    "sga"),
    ("6200", "Sales & Marketing",      "OpEx",    "sm"),
    ("6300", "R&D",                    "OpEx",    "rnd"),
    ("7000", "Depreciation & Amort.",  "Other",   "da"),
    ("8000", "Interest Expense",       "Other",   "int"),
    ("9000", "Income Tax",             "Other",   "tax"),
]

def seasonal(m):
    # mild seasonality: softer Q1, stronger Q4
    mi = int(m.split("-")[1])
    return 1.0 + 0.06 * math.sin((mi - 3) / 12 * 2 * math.pi)

# ---- Budget build (the plan, from Drive) ----------------------------------
# base monthly volume (units) and ASP per plant/line
BASE_VOL = {("PLT-NA","STD"):4200,("PLT-NA","EVP"):1800,
            ("PLT-EU","STD"):3600,("PLT-EU","EVP"):2100,
            ("PLT-AP","STD"):5200,("PLT-AP","EVP"):1500}
ASP = {"STD": 480.0, "EVP": 1150.0}            # avg selling price / unit
BATTERY_COST = {"STD": 165.0, "EVP": 540.0}    # budgeted cell cost / unit
OTHER_MATL = {"STD": 70.0, "EVP": 150.0}
LABOR = {"STD": 48.0, "EVP": 95.0}
FREIGHT = {"STD": 22.0, "EVP": 38.0}
OVH = {"STD": 35.0, "EVP": 60.0}

def budget_pnl():
    rows = []
    for m in MONTHS_2025:
        s = seasonal(m)
        for p in PLANTS:
            for l in LINES:
                key = (p["plant_id"], l["line_id"])
                vol = BASE_VOL[key] * s
                rev = vol * ASP[l["line_id"]]
                bat = vol * BATTERY_COST[l["line_id"]]
                matl = vol * OTHER_MATL[l["line_id"]]
                lab = vol * LABOR[l["line_id"]]
                fr = vol * FREIGHT[l["line_id"]]
                ov = vol * OVH[l["line_id"]]
                rows.append(dict(period=m, plant=p["plant_id"], line=l["line_id"],
                                 volume=round(vol), rev=rev, battery=bat, matl=matl,
                                 labor=lab, freight=fr, ovh=ov))
    return rows

# ---- Driver deltas (why actual != budget). These are the *ground truth*.----
# Each entry: month, plant, line, driver, amount (impact on the named line item).
# Revenue drivers move 4000; cost drivers move the relevant COGS account.
# Sign convention: positive driver = favorable to operating income.
DRIVERS = []
def add(period, plant, line, driver, account, fav_amount, note):
    DRIVERS.append(dict(period=period, plant=plant, line=line, driver=driver,
                        account=account, fav=round(fav_amount, 2), note=note))

# Hero storyline 1: EU supplier (cell) delay in May -> APAC backfill, output cut
#   -> volume shortfall on EU EVP in May/Jun (unfavorable revenue), and
#      expedited freight (unfavorable). Signaled in Gmail in late April.
add("2025-05","PLT-EU","EVP","volume", "4000", -1150*420, "Cell supplier delay: 420 EVP units not built")
add("2025-06","PLT-EU","EVP","volume", "4000", -1150*260, "Residual catch-up shortfall, 260 units")
add("2025-05","PLT-EU","EVP","freight","5300", -38*1.9*680, "Expedited air freight to hold key OEM program")
# Hero storyline 2: battery cell cost deflation across H2 (favorable) -> Airtable plan
for i,m in enumerate(["2025-07","2025-08","2025-09","2025-10","2025-11","2025-12"]):
    for p in PLANTS:
        add(m, p["plant_id"], "EVP","battery","5000", 540*0.07*BASE_VOL[(p["plant_id"],"EVP")]*seasonal(m),
            "Cell cost deflation ~7% vs plan")
# Hero storyline 3: NA overtime spike Q3 (hiring gap) -> labor unfavorable
for m in ["2025-07","2025-08","2025-09"]:
    add(m, "PLT-NA","STD","labor","5200", -48*0.18*BASE_VOL[("PLT-NA","STD")]*seasonal(m),
        "Overtime to cover 22 open roles (hiring gap)")
# Hero storyline 4: EU pricing pressure (EUR weakness + customer concessions)
for m in ["2025-03","2025-04","2025-05","2025-06"]:
    add(m, "PLT-EU","STD","price","4000", -480*0.04*BASE_VOL[("PLT-EU","STD")]*seasonal(m),
        "Price concession + EUR/USD headwind")
# Hero storyline 5: APAC EV mix shift up (favorable) + volume recovery
for m in MONTHS_2025[5:]:
    add(m, "PLT-AP","EVP","mix","4000", 1150*0.05*BASE_VOL[("PLT-AP","EVP")]*seasonal(m),
        "Premium/EV mix richer than plan")
    add(m, "PLT-AP","STD","volume","4000", 480*0.06*BASE_VOL[("PLT-AP","STD")]*seasonal(m),
        "Demand recovery in APAC standard line")
# Background noise drivers so the bridge isn't only hero items
for m in MONTHS_2025:
    for p in PLANTS:
        for l in LINES:
            if random.random() < 0.5:
                add(m, p["plant_id"], l["line_id"], "volume","4000",
                    random.uniform(-1,1)*ASP[l["line_id"]]*0.01*BASE_VOL[(p["plant_id"],l["line_id"])],
                    "ordinary volume variance")

def write_csv(path, rows, fields):
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader()
        for r in rows: w.writerow(r)

# ---------- DRIVE: financial reality ----------
bud = budget_pnl()
write_csv(os.path.join(DRIVE, "budget_2025.csv"), bud,
          ["period","plant","line","volume","rev","battery","matl","labor","freight","ovh"])
write_csv(os.path.join(DRIVE, "driver_ledger_2025.csv"), DRIVERS,
          ["period","plant","line","driver","account","fav","note"])

# Actuals = budget rolled into account rows + driver deltas applied.
# Build long-format actual GL: one row per period/plant/line/account.
acct_for = {"rev":"4000","battery":"5000","matl":"5100","labor":"5200",
            "freight":"5300","ovh":"5400"}
actual = {}
for r in bud:
    base = {"4000": r["rev"], "5000": r["battery"], "5100": r["matl"],
            "5200": r["labor"], "5300": r["freight"], "5400": r["ovh"]}
    key=(r["period"],r["plant"],r["line"])
    actual[key]=base
# OpEx / below-the-line modeled at plant level via simple ratios on revenue
for d in DRIVERS:
    key=(d["period"],d["plant"],d["line"]); acct=d["account"]
    # favorable revenue driver => +revenue; favorable cost driver => -cost (lower expense)
    if acct=="4000":
        actual[key]["4000"] += d["fav"]
    else:
        actual[key][acct] -= d["fav"]   # fav cost reduces the expense

gl_rows=[]
for (period,plant,line),accts in actual.items():
    rev=accts["4000"]
    for acct,val in accts.items():
        gl_rows.append(dict(period=period,plant=plant,line=line,account=acct,amount=round(val,2),scenario="Actual"))
    # OpEx + below the line as ratios of revenue (deterministic)
    for acct,ratio in [("6000",0.055),("6200",0.035),("6300",0.045),
                       ("7000",0.040),("8000",0.018),("9000",0.020)]:
        gl_rows.append(dict(period=period,plant=plant,line=line,account=acct,
                            amount=round(rev*ratio,2),scenario="Actual"))
# Budget GL (same OpEx ratios on budget revenue, no driver deltas)
for r in bud:
    rev=r["rev"]
    for acct,val in [("4000",r["rev"]),("5000",r["battery"]),("5100",r["matl"]),
                     ("5200",r["labor"]),("5300",r["freight"]),("5400",r["ovh"])]:
        gl_rows.append(dict(period=r["period"],plant=r["plant"],line=r["line"],account=acct,amount=round(val,2),scenario="Budget"))
    for acct,ratio in [("6000",0.055),("6200",0.035),("6300",0.045),
                       ("7000",0.040),("8000",0.018),("9000",0.020)]:
        gl_rows.append(dict(period=r["period"],plant=r["plant"],line=r["line"],account=acct,
                            amount=round(rev*ratio,2),scenario="Budget"))
# Prior year (2024) actuals ~ 92% of 2025 budget with noise
for r in bud:
    pm = "2024-"+r["period"][5:]
    f = 0.92*random.uniform(0.97,1.03)
    for acct,val in [("4000",r["rev"]),("5000",r["battery"]),("5100",r["matl"]),
                     ("5200",r["labor"]),("5300",r["freight"]),("5400",r["ovh"])]:
        gl_rows.append(dict(period=pm,plant=r["plant"],line=r["line"],account=acct,amount=round(val*f,2),scenario="Actual"))
    for acct,ratio in [("6000",0.055),("6200",0.035),("6300",0.045),
                       ("7000",0.040),("8000",0.018),("9000",0.020)]:
        gl_rows.append(dict(period=pm,plant=r["plant"],line=r["line"],account=acct,
                            amount=round(r["rev"]*f*ratio,2),scenario="Actual"))
write_csv(os.path.join(DRIVE,"gl_2024_2025.csv"), gl_rows,
          ["period","plant","line","account","amount","scenario"])
write_csv(os.path.join(DRIVE,"chart_of_accounts.csv"),
          [dict(account=a,name=n,category=c,tag=t) for a,n,c,t in ACCOUNTS],
          ["account","name","category","tag"])
write_csv(os.path.join(DRIVE,"plants.csv"), PLANTS, ["plant_id","name","region"])

# Balance sheet / treasury (monthly). Authored net-debt curve scaled to a
# ~$150M revenue / ~$27M EBITDA company: leverage peaks near the 3.5x covenant
# mid-year (front-loaded EV-line capex) then deleverages in H2 as cash builds.
treasury=[]
term_debt=45_000_000; revolver_cap=90_000_000; covenant_max_leverage=3.50
net_debt_path=[70,72,74,77,79,80,76,72,68,65,62,60]  # $M, peaks Jun
for i,m in enumerate(MONTHS_2025):
    nd = net_debt_path[i]*1_000_000 + random.uniform(-0.4e6,0.4e6)
    cash = random.uniform(8_000_000,13_000_000)
    revolver_drawn = nd - term_debt + cash
    treasury.append(dict(period=m, total_debt=term_debt, revolver_capacity=revolver_cap,
                         revolver_drawn=round(max(revolver_drawn,0)),
                         cash=round(cash), net_debt=round(nd),
                         covenant_max_leverage=covenant_max_leverage))
write_csv(os.path.join(DRIVE,"treasury_2025.csv"), treasury,
          ["period","total_debt","revolver_capacity","revolver_drawn","cash","net_debt","covenant_max_leverage"])

# Workforce (monthly by plant) — ties overtime to the NA hiring-gap storyline
workforce=[]
for m in MONTHS_2025:
    for p in PLANTS:
        base_hc={"PLT-NA":640,"PLT-EU":520,"PLT-AP":710}[p["plant_id"]]
        open_roles = 22 if (p["plant_id"]=="PLT-NA" and m in ["2025-06","2025-07","2025-08","2025-09"]) else random.randint(2,8)
        ot_pct = 0.18 if (p["plant_id"]=="PLT-NA" and m in ["2025-07","2025-08","2025-09"]) else random.uniform(0.03,0.07)
        workforce.append(dict(period=m,plant=p["plant_id"],headcount=base_hc-open_roles,
                              open_roles=open_roles, attrition_pct=round(random.uniform(0.8,1.9),2),
                              overtime_pct=round(ot_pct,3), wage_inflation_pct=round(random.uniform(3.0,5.5),2)))
write_csv(os.path.join(DRIVE,"workforce_2025.csv"), workforce,
          ["period","plant","headcount","open_roles","attrition_pct","overtime_pct","wage_inflation_pct"])

# Manufacturing (monthly by plant) — downtime ties to EU supplier-delay storyline
mfg=[]
for m in MONTHS_2025:
    for p in PLANTS:
        downtime = 96 if (p["plant_id"]=="PLT-EU" and m=="2025-05") else random.uniform(4,20)
        otd = 0.71 if (p["plant_id"]=="PLT-EU" and m in ["2025-04","2025-05"]) else random.uniform(0.93,0.99)
        util = 0.74 if (p["plant_id"]=="PLT-EU" and m=="2025-05") else random.uniform(0.86,0.95)
        mfg.append(dict(period=m,plant=p["plant_id"],utilization=round(util,3),
                        downtime_hours=round(downtime,1), supplier_otd=round(otd,3),
                        logistics_cost_index=round(random.uniform(0.98,1.06),3)))
write_csv(os.path.join(DRIVE,"manufacturing_2025.csv"), mfg,
          ["period","plant","utilization","downtime_hours","supplier_otd","logistics_cost_index"])

# ---------- AIRTABLE: forward assumption layer ----------
assumptions = {
    "table": "Planning Assumptions",
    "as_of": "2025-09-30 (Q3 reforecast)",
    "records": [
        {"id":"A1","driver":"battery_cost","scope":"EVP all plants","assumption":"-7% vs budget H2","confidence":"High","source":"Supplier contract repricing","fav_unfav":"Favorable"},
        {"id":"A2","driver":"volume","scope":"PLT-AP STD","assumption":"+6% demand recovery from Jun","confidence":"Medium","source":"Sales pipeline","fav_unfav":"Favorable"},
        {"id":"A3","driver":"mix","scope":"PLT-AP EVP","assumption":"+5% premium mix","confidence":"Medium","source":"OEM program ramp","fav_unfav":"Favorable"},
        {"id":"A4","driver":"price","scope":"PLT-EU STD","assumption":"-4% concession + FX","confidence":"High","source":"Renegotiated EU contracts","fav_unfav":"Unfavorable"},
        {"id":"A5","driver":"hiring","scope":"PLT-NA","assumption":"22 roles filled by Oct; OT normalizes","confidence":"Low","source":"Recruiting plan","fav_unfav":"Favorable (if met)"},
        {"id":"A6","driver":"capex","scope":"PLT-EU EV line","assumption":"$48M, front-loaded H1","confidence":"High","source":"Board-approved capex","fav_unfav":"Leverage pressure H1"},
    ],
    "scenarios": [
        {"name":"Base","battery_delta":-0.07,"ap_volume_delta":0.06,"na_hiring_met":True},
        {"name":"Downside","battery_delta":-0.02,"ap_volume_delta":0.01,"na_hiring_met":False},
        {"name":"Upside","battery_delta":-0.10,"ap_volume_delta":0.10,"na_hiring_met":True},
    ],
}
with open(os.path.join(AIRTABLE,"planning_assumptions.json"),"w") as f:
    json.dump(assumptions,f,indent=2)

# ---------- GMAIL: operational signal layer ----------
# Each email carries a hidden ground_truth mapping to a driver so we can test that
# signal extraction predicts the variance that later appears in the bridge.
emails = [
 {"id":"M1","date":"2025-04-24","from":"ops-procurement@voltare.example",
  "subject":"[URGENT] Cell supplier Hanwa — 2-week delay on EU EVP allocation",
  "body":"Hanwa flagged a 2-week slip on prismatic cell shipments to Wroclaw. We will be ~420 EVP units short in May and likely ~260 in June unless we expedite. Recommending air freight on the Daimler program to protect the OEM commitment.",
  "ground_truth":{"plant":"PLT-EU","line":"EVP","driver":"volume","month":"2025-05","direction":"unfavorable","est_units":420}},
 {"id":"M2","date":"2025-05-02","from":"logistics@voltare.example",
  "subject":"Air freight authorization — Wroclaw EVP (Daimler hold)",
  "body":"Approved expedited air freight to cover the cell delay. Incremental freight ~1.9x standard lane on ~680 units. Will hit May logistics cost.",
  "ground_truth":{"plant":"PLT-EU","line":"EVP","driver":"freight","month":"2025-05","direction":"unfavorable"}},
 {"id":"M3","date":"2025-06-18","from":"hr-na@voltare.example",
  "subject":"Sparta hiring gap — 22 open roles, overtime running hot",
  "body":"We're still 22 heads short on the STD line at Sparta. Overtime is tracking ~18% of hours through Q3 to hold throughput. Recruiting expects to close the gap by October.",
  "ground_truth":{"plant":"PLT-NA","line":"STD","driver":"labor","month":"2025-07","direction":"unfavorable"}},
 {"id":"M4","date":"2025-06-30","from":"category-mgmt@voltare.example",
  "subject":"Cell cost repricing — H2 deflation ~7%",
  "body":"Closed the H2 cell repricing. Expect ~7% lower battery cost per EVP unit across all plants for Jul–Dec vs budget. Booking to the reforecast.",
  "ground_truth":{"plant":"ALL","line":"EVP","driver":"battery","month":"2025-07","direction":"favorable"}},
 {"id":"M5","date":"2025-03-11","from":"sales-eu@voltare.example",
  "subject":"EU standard pricing — concession + EUR weakness",
  "body":"Two EU accounts pushed back on price; agreed ~4% concession on STD. With EUR softness this is a revenue headwind Mar–Jun.",
  "ground_truth":{"plant":"PLT-EU","line":"STD","driver":"price","month":"2025-03","direction":"unfavorable"}},
 {"id":"M6","date":"2025-06-05","from":"sales-ap@voltare.example",
  "subject":"APAC recovery + richer EV mix",
  "body":"APAC standard demand recovering (~+6% from June) and OEM ramp is pulling a richer premium mix (~+5%). Updating the pipeline.",
  "ground_truth":{"plant":"PLT-AP","line":"EVP","driver":"mix","month":"2025-06","direction":"favorable"}},
 {"id":"M7","date":"2025-08-21","from":"treasury@voltare.example",
  "subject":"Revolver / leverage check — peak behind us",
  "body":"With H1 EV-line capex done, net leverage peaked mid-year. H2 cash build should restore headroom under the 3.5x covenant. Watching closely.",
  "ground_truth":{"plant":"ALL","line":"ALL","driver":"treasury","month":"2025-08","direction":"context"}},
]
with open(os.path.join(GMAIL,"operational_signals.json"),"w") as f:
    json.dump(emails,f,indent=2)

print("OK: sources written")
print("  drive   :", sorted(os.listdir(DRIVE)))
print("  airtable:", sorted(os.listdir(AIRTABLE)))
print("  gmail   :", sorted(os.listdir(GMAIL)))
print("  driver ledger rows:", len(DRIVERS), "| gl rows:", len(gl_rows))
