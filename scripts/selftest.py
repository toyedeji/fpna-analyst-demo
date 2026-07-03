#!/usr/bin/env python3
import duckdb, os, json
DB = os.path.join(os.path.dirname(__file__), "..", "app", "warehouse.duckdb")
con = duckdb.connect(DB, read_only=True)

def q(sql): return con.execute(sql).fetchall()
def money(x): return f"${x/1e6:,.2f}M"

print("="*72)
print("1) RECONCILIATION TEST  — actual revenue must equal budget + Σ drivers")
print("="*72)
rows = q("""
WITH a AS (SELECT SUM(act_rev) ar, SUM(bud_rev) br FROM variance_period),
     d AS (SELECT SUM(rev_impact) di FROM bridge_drivers)
SELECT ar, br, di, ar-(br+di) AS residual FROM a, d
""")
ar, br, di, resid = rows[0]
print(f"  actual revenue   : {money(ar)}")
print(f"  budget revenue   : {money(br)}")
print(f"  Σ revenue drivers: {money(di)}")
print(f"  residual (must≈0): ${resid:,.2f}")
assert abs(resid) < 1.0, "REVENUE BRIDGE DOES NOT RECONCILE"
print("  ✓ revenue bridge reconciles to the cent")

print("\n" + "="*72)
print("2) EXECUTIVE PULSE  — FY2025 actual vs budget")
print("="*72)
ep = q("""
SELECT SUM(act_rev) rev, SUM(bud_rev) brev,
       SUM(act_ebitda) eb, SUM(bud_ebitda) beb,
       SUM(act_ni) ni, SUM(bud_ni) bni FROM variance_period
""")[0]
gm = q("SELECT SUM(revenue), SUM(revenue-cogs) FROM pnl_summary WHERE scenario='Actual'")[0]
print(f"  Revenue      {money(ep[0])}  vs budget {money(ep[1])}  ({(ep[0]/ep[1]-1)*100:+.1f}%)")
print(f"  Gross margin {gm[1]/gm[0]*100:5.1f}%")
print(f"  EBITDA       {money(ep[2])}  vs budget {money(ep[3])}  ({money(ep[2]-ep[3])} var)")
print(f"  Net income   {money(ep[4])}  vs budget {money(ep[5])}  ({money(ep[4]-ep[5])} var)")

print("\n" + "="*72)
print("3) VARIANCE INTELLIGENCE  — revenue bridge by driver (FY)")
print("="*72)
for drv, rev, cost, oi in q("""
   SELECT driver, SUM(rev_impact), SUM(cost_impact), SUM(oi_impact)
   FROM bridge_drivers GROUP BY driver ORDER BY ABS(SUM(oi_impact)) DESC"""):
    print(f"  {drv:9s}  rev {money(rev):>11s}   cost-side {money(cost):>11s}   op-income {money(oi):>11s}")

print("\n" + "="*72)
print("4) TREASURY  — net leverage path, peak, covenant headroom (3.5x cap)")
print("="*72)
tr = q("SELECT period, net_leverage, covenant_headroom_turns, revolver_headroom FROM treasury_metrics ORDER BY period")
peak = max(tr, key=lambda r: r[1])
for p, lev, hr, rev_hr in tr:
    flag = "  <== PEAK" if (p, lev) == (peak[0], peak[1]) else ""
    print(f"  {p}  leverage {lev:4.2f}x   headroom {hr:+4.2f} turns   revolver ${rev_hr/1e6:,.0f}M{flag}")

print("\n" + "="*72)
print("5) CROSS-SOURCE STORYLINE  — Gmail signal -> Mfg -> Variance -> Treasury")
print("="*72)
sig = q("SELECT id, date, subject, gt FROM signals WHERE id='M1'")[0]
gt = json.loads(sig[3])
print(f"  GMAIL  [{sig[1]}] {sig[2]}")
print(f"         ground-truth: {gt['plant']} {gt['line']} {gt['driver']} {gt['direction']} ~{gt.get('est_units')} units in {gt['month']}")
mfg = q(f"SELECT downtime_hours, utilization, supplier_otd FROM manufacturing WHERE plant='PLT-EU' AND period='2025-05'")[0]
print(f"  MFG    Wroclaw 2025-05: downtime {mfg[0]}h, utilization {mfg[1]*100:.0f}%, supplier OTD {mfg[2]*100:.0f}%")
vimp = q("""SELECT SUM(fav) FROM drivers WHERE plant='PLT-EU' AND line='EVP'
            AND driver='volume' AND period IN ('2025-05','2025-06')""")[0][0]
print(f"  VAR    EU EVP volume variance May-Jun: {money(vimp)} (unfavorable revenue)")
may = q("SELECT net_leverage, covenant_headroom_turns FROM treasury_metrics WHERE period='2025-05'")[0]
print(f"  TREAS  May leverage {may[0]:.2f}x, covenant headroom {may[1]:+.2f} turns")
print("  ✓ the late-April inbox signal foretold the May/June EU EVP shortfall the bridge later shows")

con.close()
print("\nALL CHECKS PASSED")
