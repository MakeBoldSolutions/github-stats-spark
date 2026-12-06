#!/bin/sh
# Smoke check for a running stack: the page and health endpoint load, generated data
# and the admin API need sign-in, and (given credentials) the data loads once signed in.
# Usage: docker/smoke.sh [base-url] [github-user-slug]
set -eu
BASE="${1:-http://127.0.0.1:8086}"
SLUG="${2:-$(printf '%s' "${SPARK_USER:-makeboldsolutions}" | tr '[:upper:]' '[:lower:]')}"

JAR="$(mktemp)"
trap 'rm -f "$JAR"' EXIT

check() { # $1=path $2=pattern (sends the session cookie once signed in)
    body="$(curl -fsS -b "$JAR" "$BASE$1")" || { echo "FAIL $1 (request)"; exit 1; }
    printf '%s' "$body" | grep -q "$2" || { echo "FAIL $1 (missing '$2')"; exit 1; }
    echo "ok   $1"
}
status() { # $1=path $2=expected HTTP status, without signing in
    code="$(curl -s -o /dev/null -w '%{http_code}' "$BASE$1")"
    [ "$code" = "$2" ] && echo "ok   $1 answers $2" || { echo "FAIL $1 answered $code, expected $2"; exit 1; }
}
check /healthz '^ok'
check / '<div id="root"'
check /api/health '"ok"'
# Generated data and the admin API need sign-in.
for path in /data/status.json /data/portfolio.json "/data/users/$SLUG/repositories.json"     /output/ /api/sources /api/connections /api/repositories; do
    status "$path" 401
done
status /data/.releases/ 404
# With administrator credentials, sign in and read the data.
if [ -n "${SPARK_ADMIN_USER:-}" ] && [ -n "${SPARK_ADMIN_PASSWORD:-}" ]; then
    curl -fsS -c "$JAR" -H 'Content-Type: application/json'         -d "{\"username\":\"$SPARK_ADMIN_USER\",\"password\":\"$SPARK_ADMIN_PASSWORD\"}"         "$BASE/api/session" >/dev/null || { echo "FAIL sign-in"; exit 1; }
    check "/data/users/$SLUG/repositories.json" '"repositories"'
    check /data/status.json '"schema_version"'
    check /data/status.json '"backup"'
else
    echo "skip signed-in data checks (set SPARK_ADMIN_USER and SPARK_ADMIN_PASSWORD)"
fi
echo "smoke passed"
