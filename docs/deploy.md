# Deploying syrth-web

Two shapes are supported. The first is what this directory can do today and is
verified; the second is the design in the plan and is not built here.

## 1. One Linux host behind Cloudflare (what is ready)

The service is a single Python process with a filesystem store. It needs git,
2 vCPU and 2 GiB to run comfortably, and a persistent `/data` volume.

1. **Build the SYRTH wheel** from the pinned commit of `Division-36/Syrth`:
   `python -m build --wheel` in the SYRTH checkout, then copy
   `dist/syrth-*.whl` into this directory.
2. **Build and run** on the host:
   `docker compose up -d --build`.
   The container listens on `127.0.0.1:8765` only.
3. **Put Cloudflare in front** (orange-cloud DNS record for the service
   domain, origin on the host's loopback via `cloudflared` or a firewall rule
   that only accepts Cloudflare ranges). In that shape set
   `SYRTH_WEB_TRUST_PROXY=1`, because the socket address is then Cloudflare's
   edge and every user would share one rate-limit bucket otherwise.
4. **Turn on WAF rate limiting** for `POST /v1/analyses` and `POST /analyze`
   in Cloudflare. The in-process limiter is a second line, not the first.
5. **Turnstile** for the HTML form is a Cloudflare-side addition; the code does
   not verify tokens yet (it needs a site key and a secret).
6. **TLS and HSTS** are Cloudflare's. The origin needs no certificate if it is
   reached through `cloudflared`.

Data: `/data/jobs/<id>/` holds one row and its artifacts, deleted after 24 hours
by the janitor (or immediately by the owner token). Back the volume up only if
you want to keep *usage* data; reports are intentionally not backed up.

## 2. Cloudflare-native (the plan's design)

Workers (web, dispatch, completion, janitor, canary), Queues, D1, R2 with a
24-hour lifecycle, Containers for the scanner, Turnstile, WAF. It is a larger
build and is not implemented in this slice. The plan's reasoning still applies:
the web tier never sees repository bytes, the scanner is the only component that
touches untrusted code, and completion is event-driven.

## Observability: Sentry, Bugsnag, bump.sh

| Tool | Decision | Why |
|---|---|---|
| **Sentry** | **Use it** for service errors and performance. `SENTRY_DSN` enables it; `send_default_pii=false`; no repository URLs or IPs in events. | It is the mature product for this job and has Cloudflare Workers support if the front-end moves to Workers. |
| **Bugsnag** | **Do not use it.** | It duplicates Sentry's role. Two error trackers split the on-call signal and double the configuration; the support is appreciated, not a reason to install it. |
| **bump.sh** | **Use it** for the API docs. `openapi.yaml` is the source; bump.sh hosts it and diffs each release. | The API is the product; the description is already written and validated. |

Are these companies strong? Yes: Sentry, Bugsnag and bump.sh are established
developer-tools companies, and each product is competent. The question is not
whether they are good but which ones the service needs. One error tracker
(Sentry), one API documentation host (bump.sh), and no second tracker
(Bugsnag).

Publish the API docs to bump.sh from CI on a release tag (it needs the
`BUMP_TOKEN` secret and the documentation slug):

```console
npx bump-cli deploy openapi.yaml --doc <slug> --token "$BUMP_TOKEN"
```

Sentry is enabled only by configuration, so a deployment without `SENTRY_DSN`
behaves exactly like the local one.

## What must be true before the public launch

- [ ] WAF rate limits + Turnstile in front of submissions.
- [ ] `SYRTH_WEB_TRUST_PROXY=1` only behind the proxy.
- [ ] A monitored host, with the container restart policy and the Sentry DSN set.
- [ ] Disk alert: the store is on `/data`, and a full disk fails jobs, not the host.
- [ ] The retention janitor running (it starts with the server).
- [ ] A privacy note: repository URLs, reports and evidence snippets are kept 24 hours.
- [ ] A security contact (`security.txt`).
