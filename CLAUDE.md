# CLAUDE.md — FP&A Analyst Environment

## Operating principle (apply every session)
Before assigning any task to the owner, check whether it can be done directly via connected
tools / MCP / API, Claude Code, Claude Cowork, or a combination — and just do it. Only
surface tasks that require physical access, OAuth browser consent, credentials only the owner
holds, or legal signatures.

## What this is
A connected finance-intelligence environment for a sample manufacturer tenant ("Voltare
Components"). Seven analytical layers over one financial backbone. Live data arrives from
n8n (Gmail = operational signals, Airtable = forward assumptions, Drive = financial
reality) via authenticated webhooks; the engine is deterministic and Claude only narrates.

## Hard rules
- **All math is computed in the warehouse / engine. Claude never does arithmetic.** Claude
  only writes driver stories and commentary over numbers the engine produced.
- **Variance bridges must reconcile**: actual = budget + Σ drivers. `scripts/selftest.py`
  asserts this; keep it green.
- **Secrets never enter the repo.** `.env`, `app/users.json`, `app/warehouse.duckdb` are
  gitignored. Passwords are set via `scripts/seed_users.py`.

## Project map
```
scripts/generate_sources.py  synthetic Gmail/Airtable/Drive sources (sample tenant)
scripts/build_warehouse.py   load sources -> app/warehouse.duckdb + reconciling views
scripts/selftest.py          asserts bridges reconcile; prints the backbone (MUST PASS)
scripts/seed_users.py        create the two product logins
app/engine.py                deterministic per-layer accessors (read-only DuckDB)
app/extractor.py             pod-side email -> structured signal (Anthropic; key here)
app/analyst.py               narration hook (driver stories / commentary)   [to expand]
app/auth.py                  scrypt password hashing + user store
app/main.py                  FastAPI: session login, /api/{layer}, /ingest/*, /recompute
app/templates/               login.html, index.html (the 7-layer environment)
deploy/                      Containerfile, fpna.container quadlet, nftables, timer
n8n/                         importable workflow JSON (Gmail signal done; 3 more same shape)
```

## Build & test (local or on the box)
```
pip install -r requirements.txt
python3 scripts/generate_sources.py
python3 scripts/build_warehouse.py
python3 scripts/selftest.py            # must print ALL CHECKS PASSED
python3 scripts/seed_users.py          # set FPNA_OWNER_PW / FPNA_ANALYST_PW first
uvicorn app.main:app --port 8077       # open http://127.0.0.1:8077
```

## Ingest contract (n8n -> pod)
```
POST /ingest/signal       {source,msg_id,ts,from,subject,body}        # pod extracts
POST /ingest/assumptions  {record_id,driver,scope,assumption,confidence,fav_unfav}
POST /ingest/financials   {file_id,period,rows:[{plant,line,account,amount,scenario}]}
POST /recompute           (nightly narration refresh)
```
Auth: `Authorization: Bearer ${FPNA_INGEST_TOKEN}`. UI routes use session cookies.

## Deploy (OCI A1, rootless pod, Tailscale-only) — see HANDOFF.md for the full runbook.
