# ps-011 Website registry and availability monitoring

**Status**: Complete

Implemented and merged 2026-12-05 (PR #11, merge f9cad45); not yet deployed.

## Intended outcome
The administrator registers environments (production, staging, dev, each with a URL) on an
application and sees, in the Sites section, whether each one is up: status code, response time,
redirect chain, TLS certificate expiry, failure class, uptime and incidents, scoped by client,
project and application. Uptime is labelled "observed from this host", not an SLA.

## Acceptance evidence
- pytest: failure classification (DNS, connect, TLS, timeout, HTTP error), uptime and incident
  math, the target guard (private, loopback, link-local, metadata addresses rejected at
  registration, after DNS resolution and after every redirect), certificate expiry levels,
  retention compaction.
- vitest: the Sites section appears only when site data exists and follows the scope selector.
- Post-deploy (stage: post-deploy, evidence_class: deployed): on the server, register one real
  site and one stopped test site; the test site shows down with the correct failure class and
  then recovers; registering `http://localhost` or an internal IP is refused, including via a
  redirect.

## Material exclusions
Lighthouse and screenshots (ps-012), authenticated checks (ps-014), notifications (ps-008),
publishing site data to the public Pages export.

## Operating assumptions
Single administrator; self-hosted stack on the home server (192.168.1.197); probes run from the
home network only. Time-based checks are permitted by constitution Principle IV's self-hosted
exception (v1.2.0).

## Decisions (developer, 2026-12-05)
- Default interval 5 minutes (configurable), bounded concurrency.
- Up = final response 2xx or 3xx within a 10-second timeout.
- Incident opens after 2 consecutive failures, closes on the first success.
- TLS expiry: warning at 21 days, critical at 7 days.
- Retention: raw results 30 days, then daily summaries kept indefinitely.
- HTTP via the existing `requests` dependency plus stdlib `ssl`; no new HTTP library (the PS
  named `httpx`).

## Invariants
- Domain invariant: only administrator-registered URLs are ever requested, from first request to
  final redirect.
- Domain invariant: removing an environment never deletes its recorded history.

## Implementation notes
- Checks run on their own worker thread so a long GitHub collection cannot delay them.
- Redirects are followed by hand; every hop is re-validated and the connection is pinned to the
  checked address (urllib3 with server_hostname), closing the DNS-rebinding gap.
- No delete route: environments are paused or retired.
- Local evidence (2026-12-05): pytest 702 passed; vitest 234 passed; black, flake8, eslint, prettier
  clean; vite build ok; mypy has only the pre-existing missing PyYAML stubs. End-to-end against real
  sites with a scratch registry: up, redirect to HTTPS, DNS failure with an incident after two
  failures, 192.168.1.197 refused at registration.
- Frontend tests on this Windows machine must run from a `C:\` (uppercase) working directory;
  from `c:\` vitest loads twice and every suite fails with "reading 'config'".

## Post-deploy obligations (stage: post-deploy, evidence_class: deployed)
1. Back up the registry, redeploy the stack (migration 5 runs on the API/worker start).
2. Admin → Lists: make sure an application exists; Admin → Sites: register one real production
   URL and one test URL that can be stopped.
3. Evidence: `/data/sites/sites.json` exists and the Sites section appears; the stopped test site
   shows Down with the right failure class and an incident after two rounds, then Up after it is
   started again; registering `http://localhost/` or `http://192.168.1.197:8086/` is refused.

## Next useful action
Merged 2026-12-05 (PR #11, merge f9cad45). Deploy, then the post-deploy obligations above.
