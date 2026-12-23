# syrth-web

The hosted analysis service around **SYRTH**, the open-source Python static
analyser: <https://github.com/Division-36/Syrth>. SYRTH is the analyser that reads
a repository and reports trace certificates; this repository is the web service
that queues a scan, runs it in isolation and shows the report.

The service is a separate project on purpose: it is deployed (Cloudflare in front,
a Linux worker for the scanner), it is not part of the `syrth` package, and it
does not change the analyser's offline contract.

## What works locally now

- **Intake** (`syrth_web/intake.py`): repository URL and ref validation. The raw
  user string is never passed to git, a shell or a filesystem path; the clone
  URL is rebuilt from validated segments.
- **Clone** (`clone.py`): https-only shallow clone with hard caps, an optional
  GitHub/GitLab token that never appears in the command line (it travels in the
  child environment through a credential helper), and a watchdog that kills the
  clone when it exceeds its size or file cap.
- **Scan** (`scan.py`): SYRTH in-process, offline: no `--patch-command`, no
  `--fix`, no `--model`, no suppression. It reports exactly what SYRTH reported.
- **Jobs** (`jobs.py`): a bounded background queue with the plan's lifecycle
  (`queued` -> `starting` -> `done`/`failed`). The clone token is kept in memory
  only.
- **Store** (`store.py`): SQLite rows, one directory per job for the served
  artifacts, 24-hour retention for those artifacts, and a durable open dataset
  for collected public-repository results (removed only by the owner).
- **Server** (`server.py`): HTML pages and the JSON API.
  - `GET /` form, `POST /analyze`, `GET /jobs/<id>`, `GET /jobs/<id>/report`
  - `POST /v1/analyses`, `GET /v1/analyses/<id>`, `.../report?page=N`,
    `.../artifacts/{json,sarif}`, `DELETE /v1/analyses/<id>` (Bearer owner token)
  - `POST /v1/analyses/<id>/feedback`, `GET /v1/stats`, `GET /v1/dataset.jsonl`,
    `GET /v1/dataset/results/<id>.json`
  - `GET /stats` (dataset page), `GET /v1/meta`, `GET /healthz`
  - per-IP rate limiting, escaped output, CSP/nosniff headers.
- **Tests**: `tests/` covers intake, the clone command and token placement, the
  scan wrapper, the full job lifecycle over HTTP with a stubbed scanner, and the
  trusted-proxy rate-limit behaviour.
- **API description**: `openapi.yaml` (OpenAPI 3.1, validated), ready to publish
  on bump.sh.
- **Deployment**: `Dockerfile`, `docker-compose.yml` and `docs/deploy.md`; the
  image's install steps are verified in a clean environment (the Docker daemon
  itself needs permissions this machine does not have). `docs/neon.md` records
  where Neon Postgres fits (the deployed service's database, not the scanner)
  and `infra/neon/schema.sql` is its schema; the runtime adapter is pending a
  testable Neon branch. The public front door is a Cloudflare Pages Worker
  (`cloudflare/pages/_worker.js`, project `syrth`, `syrth-a38.pages.dev`); see
  `docs/pages.md` for why Pages hosts the edge and not the scanner.

Not here yet: Cloudflare deployment (Workers/Queues/D1/R2/Containers),
Turnstile, Sentry, and bump.sh. Those are the deployed design; this slice is
the local service. `docs/deploy.md` explains both shapes.

## Run it locally

The web service imports `syrth`, so make it importable first (either
`pip install -e ..` from the SYRTH checkout, or prefix `PYTHONPATH`):

```console
cd syrth-web
PYTHONPATH=.. python -m syrth_web.server --port 8765
```

Then open `http://127.0.0.1:8765/`. The local server scans synchronously in a
background queue; `docs/deploy.md` describes the deployed design.

## Private repositories

The optional token field is used only for the clone, passed to git through a
credential helper that reads it from the child process environment. It is never
written to disk, never put in the URL or the command line, and never stored in a
report. Without a token only public repositories can be cloned.

## The dataset

A public-repository analysis is kept in the open dataset (the full SYRTH result,
including the code snippets it reports) for research and model training, unless
the submitter ticks the opt-out box. It outlives the 24-hour served report and is
removed only when the owner deletes the job. Private-repository analyses (a token
was used) are never kept. Note that public code is not all permissively licensed:
any downstream training use must respect each repository's licence; that is the
operator's responsibility, and the dataset records the repository URL so it can
be audited.

## Tests

```console
PYTHONPATH=.. python -m pytest tests -q -o addopts=
```
