#!/bin/bash
# Nightly narration refresh. Runs the POST from inside the app container so it
# needs no host port publish and no secret on the command line.
set -euo pipefail
exec /usr/bin/podman exec fpna-app python -c "import os,urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8000/recompute', method='POST', headers={'Authorization':'Bearer '+os.environ['FPNA_INGEST_TOKEN']})).read()"
