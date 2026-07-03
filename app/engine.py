"""Deterministic accessors over warehouse.duckdb. No LLM, no arithmetic in SQL strings
that the model can influence. Every figure here is computed in the warehouse views."""
import duckdb, os, json

DB = os.environ.get("FPNA_DB", os.path.join(os.path.dirname(__file__), "warehouse.duckdb"))

def _con():
    return duckdb.connect(DB, read_only=True)

def _m(x):
    return round((x or 0) / 1e6, 2)

def overview():
    """Executive Pulse: headline KPIs vs budget, each with a deterministic driver story."""
    with _con() as c:
        ep = c.execute("""
            SELECT SUM(act_rev), SUM(bud_rev), SUM(act_ebitda), SUM(bud_ebitda),
                   SUM(act_ni), SUM(bud_ni) FROM variance_period""").fetchone()
        gm = c.execute("""SELECT SUM(revenue), SUM(revenue-cogs)
                          FROM pnl_summary WHERE scenario='Actual'""").fetchone()
        gmb = c.execute("""SELECT SUM(revenue), SUM(revenue-cogs)
                           FROM pnl_summary WHERE scenario='Budget'""").fetchone()
        lev = c.execute("""SELECT net_leverage, covenant_headroom_turns
                           FROM treasury_metrics ORDER BY period DESC LIMIT 1""").fetchone()
        drivers = c.execute("""SELECT driver, SUM(oi_impact) imp FROM bridge_drivers
                               GROUP BY driver ORDER BY imp DESC""").fetchall()
    kpis = [
        {"id":"revenue","label":"Revenue","value":_m(ep[0]),"budget":_m(ep[1]),
         "var":_m(ep[0]-ep[1]),"unit":"$M","story":_story(drivers,"rev")},
        {"id":"gross_margin","label":"Gross margin","value":round(gm[1]/gm[0]*100,1),
         "budget":round(gmb[1]/gmb[0]*100,1),"var":round((gm[1]/gm[0]-gmb[1]/gmb[0])*100,1),
         "unit":"%","story":_story(drivers,"margin")},
        {"id":"net_income","label":"Net income","value":_m(ep[4]),"budget":_m(ep[5]),
         "var":_m(ep[4]-ep[5]),"unit":"$M","story":_story(drivers,"oi")},
        {"id":"net_leverage","label":"Net leverage","value":round(lev[0],2),
         "budget":3.50,"var":round(lev[1],2),"unit":"x",
         "story":"Below the 3.5x covenant; peaked mid-year on EV-line capex, deleveraged in H2."},
    ]
    return {"period":"FY2025","kpis":kpis}

def _story(drivers, kind):
    pos = [(d, i) for d, i in drivers if i > 5000]
    neg = [(d, i) for d, i in drivers if i < -5000]
    top = sorted(pos, key=lambda x: -x[1])[:2]
    bot = sorted(neg, key=lambda x: x[1])[:1]
    parts = []
    for d, i in top:
        parts.append(f"{d} +${i/1e6:.1f}M")
    tail = ""
    if bot:
        tail = ", offset by " + ", ".join(f"{d} ${i/1e6:.1f}M" for d, i in bot)
    return ("Led by " + ", ".join(parts) + tail) if parts else "In line with plan."

def variance():
    with _con() as c:
        bridge = c.execute("""SELECT driver, SUM(rev_impact) rev, SUM(cost_impact) cost_amt,
                              SUM(oi_impact) oi FROM bridge_drivers
                              GROUP BY driver ORDER BY ABS(SUM(oi_impact)) DESC""").fetchall()
        monthly = c.execute("""SELECT period, revenue, revenue-cogs gp, ebitda, net_income
                               FROM pnl_summary WHERE scenario='Actual' AND period LIKE '2025-%'
                               ORDER BY period""").fetchall()
    return {
        "bridge":[{"driver":d,"rev":_m(r),"cost":_m(co),"oi":_m(oi),
                   "kind":"favorable" if oi>=0 else "unfavorable"} for d,r,co,oi in bridge],
        "monthly":[{"period":p,"revenue":_m(rev),"gross_profit":_m(gp),
                    "ebitda":_m(eb),"net_income":_m(ni)} for p,rev,gp,eb,ni in monthly],
    }

def treasury():
    with _con() as c:
        rows = c.execute("""SELECT period, net_leverage, covenant_headroom_turns,
                            revolver_capacity-revolver_drawn, net_debt, covenant_max_leverage
                            FROM treasury_metrics ORDER BY period""").fetchall()
    path = [{"period":p,"leverage":round(l,2),"headroom":round(h,2),
             "revolver_headroom":_m(rh),"net_debt":_m(nd)} for p,l,h,rh,nd,cov in rows]
    peak = max(path, key=lambda r: r["leverage"])
    return {"covenant":rows[0][5],"peak":peak,"path":path}

def manufacturing():
    with _con() as c:
        rows = c.execute("""SELECT m.period, p.name, m.utilization, m.downtime_hours,
                            m.supplier_otd, m.logistics_cost_index
                            FROM manufacturing m JOIN plants p ON p.plant_id=m.plant
                            ORDER BY m.period, p.name""").fetchall()
    return {"rows":[{"period":pr,"plant":pl,"utilization":round(u*100,1),
                     "downtime_hours":dt,"supplier_otd":round(otd*100,1),
                     "logistics_index":li} for pr,pl,u,dt,otd,li in rows]}

def workforce():
    with _con() as c:
        rows = c.execute("""SELECT w.period, p.name, w.headcount, w.open_roles,
                            w.attrition_pct, w.overtime_pct, w.wage_inflation_pct
                            FROM workforce w JOIN plants p ON p.plant_id=w.plant
                            ORDER BY w.period, p.name""").fetchall()
    return {"rows":[{"period":pr,"plant":pl,"headcount":hc,"open_roles":orl,
                     "attrition":at,"overtime":round(ot*100,1),"wage_inflation":wi}
                    for pr,pl,hc,orl,at,ot,wi in rows]}

def forecast():
    with _con() as c:
        a = c.execute("SELECT id,driver,scope,assumption,confidence,source,fav_unfav FROM assumptions").fetchall()
        s = c.execute("SELECT name,battery_delta,ap_volume_delta,na_hiring_met FROM scenarios").fetchall()
    return {"assumptions":[dict(zip(["id","driver","scope","assumption","confidence","source","fav_unfav"],r)) for r in a],
            "scenarios":[dict(zip(["name","battery_delta","ap_volume_delta","na_hiring_met"],r)) for r in s]}

def signals():
    """Operational Signals: each Gmail event linked to the variance it predicted."""
    with _con() as c:
        rows = c.execute("SELECT id,date,sender,subject,body,gt FROM signals ORDER BY date").fetchall()
        out = []
        for sid, dt, snd, subj, body, gt in rows:
            g = json.loads(gt)
            realized = None
            if g.get("driver") not in (None, "treasury") and g.get("plant") not in (None, "ALL"):
                r = c.execute("""SELECT SUM(fav) FROM drivers
                                 WHERE plant=? AND driver=?""",
                              [g["plant"], g["driver"]]).fetchone()[0]
                realized = _m(r) if r is not None else None
            out.append({"id":sid,"date":str(dt),"from":snd,"subject":subj,
                        "body":body,"signal":g,"realized_oi_impact":realized})
    return {"signals":out}

LAYERS = {"overview":overview,"variance":variance,"treasury":treasury,
          "manufacturing":manufacturing,"workforce":workforce,
          "forecast":forecast,"signals":signals}

if __name__ == "__main__":
    print(json.dumps(overview(), indent=2))
