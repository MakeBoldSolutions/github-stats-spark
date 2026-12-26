"""Read-only Cloudflare collection on an independent timer; never exported publicly."""

import json
import os
import re
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from spark.infrastructure.sync import stamp
from spark.registry import Registry


def cloud_get(path, token):
    request = Request(
        "https://api.cloudflare.com/client/v4" + path,
        headers={"Authorization": "Bearer " + token},
    )
    with urlopen(request, timeout=20) as response:
        result = json.load(response)
    if not result.get("success"):
        raise RuntimeError("Cloudflare refused collection")
    return result


def collect(registry, zones, token, get=cloud_get):
    for zone in zones:
        if not re.fullmatch(r"[a-f0-9]{32}", zone):
            raise ValueError("Cloudflare zones must be zone IDs")
        records = []
        page = 1
        while True:
            response = get(f"/zones/{zone}/dns_records?per_page=100&page={page}", token)
            records.extend(response["result"])
            if page >= response.get("result_info", {}).get("total_pages", 1):
                break
            page += 1
        # Absence of a redirect entrypoint is valid; other failures must not be
        # disguised as fresh observations. Rules read permission is required.
        try:
            rules = get(
                f"/zones/{zone}/rulesets/phases/http_request_dynamic_redirect/entrypoint",
                token,
            )["result"].get("rules", [])
        except HTTPError as error:
            if error.code != 404:
                raise
            rules = []
        observed = stamp()
        safe_rules = [
            {
                k: r.get(k)
                for k in (
                    "id",
                    "description",
                    "enabled",
                    "expression",
                    "action",
                    "action_parameters",
                )
            }
            for r in rules
            if r.get("action") == "redirect"
        ]
        hosts = {}
        for record in records:
            if record["type"] in ("A", "AAAA", "CNAME"):
                hosts.setdefault(record["name"].lower().rstrip("."), []).append(
                    {k: record.get(k) for k in ("type", "content", "proxied", "ttl")}
                )
        with registry.conn:
            registry.conn.execute(
                "DELETE FROM infrastructure_cloud WHERE zone_id=?", (zone,)
            )
            for host, values in hosts.items():
                registry.conn.execute(
                    "INSERT OR REPLACE INTO infrastructure_cloud(hostname,zone_id,observed_at,record) VALUES(?,?,?,?)",
                    (
                        host,
                        zone,
                        observed,
                        json.dumps(
                            {"dns_records": values, "redirect_rules": safe_rules}
                        ),
                    ),
                )
            registry.conn.execute(
                "INSERT OR REPLACE INTO infrastructure_collector(name,last_success_at,last_attempt_at,status) VALUES(?,?,?,?)",
                ("cloudflare:" + zone, observed, observed, "success"),
            )


def collect_all(registry, zones, token, log, get=cloud_get):
    """Collect each zone on its own, so one failing zone does not mark or skip the rest."""
    for zone in zones:
        try:
            collect(registry, [zone], token, get)
        except Exception as error:
            # The type only: messages could carry request details.
            log(
                f"Cloudflare collection failed for zone {zone} ({type(error).__name__});"
                " previous observations retained."
            )
            with registry.conn:
                registry.conn.execute(
                    "INSERT INTO infrastructure_collector(name,last_attempt_at,status) VALUES(?,?,'failed') ON CONFLICT(name) DO UPDATE SET last_attempt_at=excluded.last_attempt_at,status='failed'",
                    ("cloudflare:" + zone, stamp()),
                )


def start(settings, stop_event, log):
    zones = [
        z.strip()
        for z in os.environ.get("SPARK_CLOUDFLARE_ZONE_IDS", "").split(",")
        if z.strip()
    ]
    token = os.environ.get("SPARK_CLOUDFLARE_TOKEN", "")
    if not zones or not token:
        return
    interval = max(60, int(os.environ.get("SPARK_CLOUDFLARE_INTERVAL_SECONDS", "1800")))

    def run():
        while not stop_event.is_set():
            registry = None
            try:
                registry = Registry.open(settings.registry_path)
                collect_all(registry, zones, token, log)
            except Exception:
                log("Cloudflare collection could not open or update the registry.")
            finally:
                if registry:
                    registry.close()
            stop_event.wait(interval)

    threading.Thread(target=run, name="cloudflare-inventory", daemon=True).start()
