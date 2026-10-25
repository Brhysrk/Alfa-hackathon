#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
command -v docker >/dev/null 2>&1 || { echo 'Docker is required; no container checks were run.' >&2; exit 2; }
docker info >/dev/null
smoke_env=$(mktemp)
smoke_id=$(mktemp)
smoke_project="alfa-smoke-$$"
cleanup() {
  docker compose --env-file "$smoke_env" -p "$smoke_project" down -v --remove-orphans
  rm -f "$smoke_env" "$smoke_id"
}
trap cleanup EXIT HUP INT TERM
python3 - "$smoke_env" <<'PY'
import secrets,sys
from pathlib import Path
Path(sys.argv[1]).write_text('POSTGRES_PASSWORD='+secrets.token_hex(24)+'\nSECRET_KEY='+secrets.token_hex(32)+
 '\nDEMO_PASSWORD='+secrets.token_hex(12)+'\nAPI_PORT=18000\nFRONTEND_PORT=15173\nCORS_ORIGIN=http://localhost:15173\n')
PY
chmod 600 "$smoke_env"
set -a
. "$smoke_env"
set +a
# Pull base images and rebuild every dependency layer instead of relying on a previous local build.
docker compose --env-file "$smoke_env" -p "$smoke_project" build --pull --no-cache
docker compose --env-file "$smoke_env" -p "$smoke_project" up --wait --wait-timeout 180
CHECK_CONCURRENCY=1 API_URL=http://localhost:18000 python3 scripts/smoke.py "$smoke_id"
docker compose --env-file "$smoke_env" -p "$smoke_project" restart backend
docker compose --env-file "$smoke_env" -p "$smoke_project" up --wait --wait-timeout 90
python3 - "$smoke_id" <<'PY'
import json,os,sys
from pathlib import Path
from urllib.request import Request,urlopen
base='http://localhost:18000'
auth=json.load(urlopen(Request(base+'/auth/login',data=json.dumps({'username':'demo01@alfa-demo.test','password':os.environ['DEMO_PASSWORD']}).encode(),headers={'Content-Type':'application/json'})))
saved=json.load(urlopen(Request(base+'/applications/'+Path(sys.argv[1]).read_text(),headers={'Authorization':'Bearer '+auth['access_token']})))
assert saved['status']=='issued'
assert saved['decision']['policy_version']
assert urlopen('http://localhost:15173').status==200
print('Docker restart and frontend availability passed.')
PY
