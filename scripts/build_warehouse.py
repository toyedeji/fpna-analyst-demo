#!/usr/bin/env python3
"""Build warehouse.duckdb from data/{drive,airtable,gmail}. Deterministic; no LLM."""
import duckdb, os, json

HERE = os.path.dirname(__file__)
DATA = os.path.join(HERE, "..", "data")
DB = os.path.join(HERE, "..", "app", "warehouse.duckdb")
if os.path.exists(DB):
    os.remove(DB)
con = duckdb.connect(DB)

drive = os.path.join(DATA, "drive")
con.execute(f"""
CREATE TABLE plants AS SELECT * FROM read_csv_auto('{drive}/plants.csv');
CREATE TABLE coa    AS SELECT * FROM read_csv_auto('{drive}/chart_of_accounts.csv');
CREATE TABLE gl     AS SELECT * FROM read_csv_auto('{drive}/gl_2024_2025.csv');
CREATE TABLE budget AS SELECT * FROM read_csv_auto('{drive}/budget_2025.csv');
CREATE TABLE drivers AS SELECT * FROM read_csv_auto('{drive}/driver_ledger_2025.csv');
CREATE TABLE treasury AS SELECT * FROM read_csv_auto('{drive}/treasury_2025.csv');
CREATE TABLE workforce AS SELECT * FROM read_csv_auto('{drive}/workforce_2025.csv');
CREATE TABLE manufacturing AS SELECT * FROM read_csv_auto('{drive}/manufacturing_2025.csv');
""")

# Airtable assumptions -> flat table
at = json.load(open(os.path.join(DATA, "airtable", "planning_assumptions.json")))
con.execute("CREATE TABLE assumptions(id VARCHAR, driver VARCHAR, scope VARCHAR, assumption VARCHAR, confidence VARCHAR, source VARCHAR, fav_unfav VARCHAR)")
for r in at["records"]:
    con.execute("INSERT INTO assumptions VALUES (?,?,?,?,?,?,?)",
                [r["id"], r["driver"], r["scope"], r["assumption"], r["confidence"], r["source"], r["fav_unfav"]])
con.execute("CREATE TABLE scenarios(name VARCHAR, battery_delta DOUBLE, ap_volume_delta DOUBLE, na_hiring_met BOOLEAN)")
for s in at["scenarios"]:
    con.execute("INSERT INTO scenarios VALUES (?,?,?,?)",
                [s["name"], s["battery_delta"], s["ap_volume_delta"], s["na_hiring_met"]])

# Gmail signals -> table (with ground_truth JSON kept for the relationship engine)
em = json.load(open(os.path.join(DATA, "gmail", "operational_signals.json")))
con.execute("CREATE TABLE signals(id VARCHAR, date DATE, sender VARCHAR, subject VARCHAR, body VARCHAR, gt JSON)")
for e in em:
    con.execute("INSERT INTO signals VALUES (?,?,?,?,?,?)",
                [e["id"], e["date"], e["from"], e["subject"], e["body"], json.dumps(e["ground_truth"])])

# ---- Reconciling P&L views (the financial backbone) ----
# Categorize each account with a sign: revenue positive, all costs reduce income.
con.execute("""
CREATE VIEW pnl_lines AS
SELECT g.scenario, g.period, g.plant, g.line, g.account, c.name AS account_name,
       c.category,
       CASE WHEN c.category='Revenue' THEN g.amount ELSE -g.amount END AS signed_amount,
       g.amount AS gross_amount
FROM gl g JOIN coa c USING(account);
""")

# Monthly P&L metrics per scenario (company-wide and by plant/line available by grouping)
con.execute("""
CREATE VIEW pnl_metrics AS
SELECT scenario, period,
  SUM(CASE WHEN category='Revenue' THEN gross_amount ELSE 0 END) AS revenue,
  SUM(CASE WHEN category='COGS' THEN gross_amount ELSE 0 END)    AS cogs,
  SUM(CASE WHEN category='OpEx' THEN gross_amount ELSE 0 END)    AS opex,
  SUM(CASE WHEN account='7000' THEN gross_amount ELSE 0 END)     AS da,
  SUM(CASE WHEN account='8000' THEN gross_amount ELSE 0 END)     AS interest,
  SUM(CASE WHEN account='9000' THEN gross_amount ELSE 0 END)     AS tax
FROM pnl_lines GROUP BY scenario, period;
""")
con.execute("""
CREATE VIEW pnl_summary AS
SELECT scenario, period, revenue, cogs, opex, da, interest, tax,
  revenue - cogs                         AS gross_profit,
  (revenue - cogs) / NULLIF(revenue,0)   AS gross_margin,
  revenue - cogs - opex                  AS operating_income,
  revenue - cogs - opex + da             AS ebitda,
  revenue - cogs - opex - interest - tax AS net_income
FROM pnl_metrics;
""")

# Variance: Actual vs Budget by period (company level)
con.execute("""
CREATE VIEW variance_period AS
SELECT a.period,
  a.revenue AS act_rev, b.revenue AS bud_rev, a.revenue-b.revenue AS rev_var,
  a.ebitda  AS act_ebitda, b.ebitda AS bud_ebitda, a.ebitda-b.ebitda AS ebitda_var,
  a.net_income AS act_ni, b.net_income AS bud_ni, a.net_income-b.net_income AS ni_var
FROM (SELECT * FROM pnl_summary WHERE scenario='Actual') a
JOIN (SELECT * FROM pnl_summary WHERE scenario='Budget') b USING(period);
""")

# Revenue/cost bridge from the driver ledger (the *why*)
con.execute("""
CREATE VIEW bridge_drivers AS
SELECT period, driver,
  SUM(CASE WHEN account='4000' THEN fav ELSE 0 END) AS rev_impact,
  SUM(CASE WHEN account<>'4000' THEN fav ELSE 0 END) AS cost_impact,
  SUM(fav) AS oi_impact
FROM drivers GROUP BY period, driver;
""")

# Treasury leverage
con.execute("""
CREATE VIEW treasury_metrics AS
WITH ttm AS (
  SELECT period, ebitda,
    SUM(ebitda) OVER (ORDER BY period ROWS BETWEEN 11 PRECEDING AND CURRENT ROW) AS ttm_ebitda
  FROM pnl_summary WHERE scenario='Actual'
)
SELECT t.period, t.net_debt, t.cash, t.revolver_capacity, t.revolver_drawn,
       t.revolver_capacity - t.revolver_drawn AS revolver_headroom,
       m.ttm_ebitda,
       t.net_debt / NULLIF(m.ttm_ebitda,0) * 1.0 AS net_leverage,
       t.covenant_max_leverage,
       t.covenant_max_leverage - (t.net_debt / NULLIF(m.ttm_ebitda,0)) AS covenant_headroom_turns
FROM treasury t JOIN ttm m USING(period);
""")

con.close()
print("OK: warehouse built ->", os.path.relpath(DB))
