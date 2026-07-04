# HANDOFF — running this with Claude Code + Cowork

The repo is built and tested locally. These are the steps to take it live on your infra.
Most are delegated to Claude Code / Cowork; a short list at the end is yours alone.

> **Deployment update (2026-06):** Tailscale exposure now uses a **sidecar-in-pod**
> design, not host-level `tailscale serve`. See "Step 2" below for the current
> source-of-truth setup; the old host-serve / `:8077` / `:8443` approach is marked
> **superseded** and kept only for history.

## Claude Code — run these prompts (in order) from the repo on each box

**1. Deploy the engine on the OCI A1 (Claude Code on the OCI host)**
> "Create a dedicated `fpna` user. Clone this repo to ~/fpna. Build the image from
> deploy/Containerfile as localhost/fpna:latest with rootless podman. Copy .env.example
> to .env and fill SECRET_KEY + INGEST_TOKEN (generate strong values). Run
> generate_sources.py, build_warehouse.py, then selftest.py and confirm ALL CHECKS PASSED.
> Run seed_users.py. Install deploy/fpna.container as a quadlet, daemon-reload, start it,
> and curl http://127.0.0.1:8077/healthz to confirm. Then install the recompute timer."

**Note (2026-06):** the `http://127.0.0.1:8077/healthz` curl above was the old
loopback check against the host-published port, which no longer exists. The current
verification is over the tailnet: `curl https://<TAILSCALE_HOST>/healthz` ->
`{"ok":true}` (see Step 2 / sidecar). Use that instead.

**2. Lock egress + expose only over Tailscale (Claude Code on the OCI host)**

**CURRENT — sidecar-in-pod (source of truth):**
The app no longer publishes a host port and there is no host-level `tailscale serve`.
A shared-network-namespace pod runs the app alongside a Tailscale userspace sidecar that
terminates HTTPS on 443 and proxies into the pod. Managed by hand-written rootless-user
systemd units (NOT a quadlet) in `~/.config/systemd/user/`:

```
fpna-pod.service   podman pod create/start fpna-pod (k8s.gcr.io/pause infra; shared netns)
fpna.service       fpna-app — uvicorn :8000, joins --pod fpna-pod, --env-file ~/fpna/.env,
                             mounts warehouse.duckdb + users.json ro. NO PublishPort:
                             reachable only inside the pod netns (127.0.0.1:8000).
fpna-ts.service    fpna-ts — docker.io/tailscale/tailscale, TS_USERSPACE=true,
                             TS_HOSTNAME=fpna, TS_STATE_DIR=/var/lib/tailscale
                             (persisted in ~/tailscale-state), TS_SERVE_CONFIG=/config/serve.json
                             (from ~/tailscale-serve.json), --env-file ~/tailscale.env.
```

- **Serve config** (`~/tailscale-serve.json`): TCP 443 HTTPS, `${TS_CERT_DOMAIN}:443` `/`
  proxy → `http://127.0.0.1:8000`. Result: `https://<TAILSCALE_HOST>` (tailnet only),
  valid MagicDNS TLS cert, no public ingress.
- **Env split:** app secrets live in `~/fpna/.env`; the sidecar reads **only** `TS_AUTHKEY`
  from `~/tailscale.env`. (A copy of TS_AUTHKEY also sits in `~/fpna/.env` but the sidecar
  does not read it — rotate the live key in `~/tailscale.env`.)
- **Persistence:** `fpna-pod`, `fpna`, `fpna-ts` (+ `fpna-recompute.timer`) are
  `enabled` with user **lingering on**, so the pod comes back on reboot.
- **Egress:** still apply `deploy/nftables-fpna.nft` (fix the uid to match the fpna user,
  e.g. 10002). Verify reachability from another tailnet device:
  `curl https://<TAILSCALE_HOST>/healthz` → `{"ok":true}`.

**SUPERSEDED — original host-serve approach (kept for history; do not use):**
> "Apply deploy/nftables-fpna.nft (fix the uid to match the fpna user). Confirm the box is
> on the tailnet. Run `tailscale serve --bg 8077` so the environment is reachable at the
> box's MagicDNS name over HTTPS, with no public ingress. Verify from another tailnet device."
This relied on `deploy/fpna.container` publishing `127.0.0.1:8077:8000` and the host's own
`tailscaled`. Replaced by the sidecar above. `deploy/fpna.container` carries the same
SUPERSEDED notice.

**3. Wire the live sources on the testlab (Claude Code on CT 116 / n8n host)**
> "Import n8n/wf_gmail_signal.json. Build the three sibling workflows it documents:
> Airtable Trigger -> POST /ingest/assumptions; Google Drive Trigger on the financials
> folder -> download+parse -> POST /ingest/financials; nightly Schedule -> POST /recompute.
> Point OCI_TAILNET_HOST at the pod's MagicDNS name. Set FPNA_INGEST_TOKEN in n8n env.
> Activate. Send a test email and confirm it appears in /api/signals."

**Ingest base (current):** `https://<TAILSCALE_HOST>/ingest/*` on plain **443**
(e.g. `/ingest/signal`, `/ingest/assumptions`, `/ingest/financials`, and `/recompute`).
No `:8077` / `:8443` — the sidecar terminates HTTPS on the standard port and proxies to
the app. Auth header is unchanged: `Authorization: Bearer ${FPNA_INGEST_TOKEN}`.

**4. Finish the environment UI (Claude Code, any machine)**
> "Using the frontend-design skill, build out manufacturing, workforce and forecast layers
> to the same quality as executive pulse, and add Claude-written commentary per layer via
> app/analyst.py over the engine numbers (never recomputing them). Keep selftest green."

## Cowork — the browser / human-in-the-loop steps
Cowork (with Claude in Chrome) can drive these while you approve each consent screen:
- Google OAuth consent for the n8n Gmail + Drive nodes.
- Creating the Airtable Personal Access Token and the assumptions base.
- Tailscale admin console: share the pod node with the second user's Tailscale account.

## Yours alone (cannot be delegated)
- Approving the OAuth consent screens above.
- The Airtable PAT and the Anthropic API key (paste into .env / n8n, never the repo).
- Setting the two real login passwords (`FPNA_OWNER_PW`, `FPNA_ANALYST_PW`).
- Deciding the second user's access path: Tailscale node-share (recommended) vs public
  Caddy + the same app auth.

## Status
Built & tested here: engine, reconciling warehouse, 7 layer endpoints, two-user auth,
the ingest path (live signal posted -> visible in the API). **Live on infra:** deployed
on the OCI A1 as a rootless shared-netns pod (fpna-app + Tailscale sidecar fpna-ts),
exposed tailnet-only at https://<TAILSCALE_HOST> (valid TLS, no public ingress),
units enabled with lingering. Pending: n8n wiring of the 3 sibling workflows, UI buildout
of the last three layers + narration (app/analyst.py).
