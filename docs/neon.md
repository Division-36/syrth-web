# Neon in this project

Short answer: Neon has a real job in the **deployed** service and no job in the
**scanner**. That is a decision, not an excuse to use or avoid it.

## Where it fits

| Part | Database | Why |
|---|---|---|
| `syrth` (the analyser) | none | It is an offline CLI. It reads a tree and writes a report; it has no database, and adding one would break its contract. |
| `syrth-web` local development and tests | SQLite | One process, one filesystem, zero services to start. Fast and fully tested. |
| `syrth-web` production | **Neon Postgres** | The deployed service has several instances and workers writing job rows, feedback and dataset aggregates at once. SQLite on one volume is a single writer; Postgres is built for this. |

## Why Postgres for the deployed service

- **Concurrent writers.** The API Worker/instance, the dispatcher and the completion handler all write job state. One SQLite file does not survive that.
- **The dataset is relational and analytical.** Collected results, licences, CWE counts and feedback are queried across jobs. Postgres gives `jsonb` (the SYRTH report per job), GIN indexes on it, and ordinary SQL for the aggregates.
- **Neon specifics that help here:** database branching lets each pull request or CI run get an isolated database copy; scale-to-zero fits a service with bursts; the pooled connection string works with serverless clients.
- **The alternative** is Cloudflare D1 if the control plane moves fully to Workers. D1 is SQLite with the same single-writer shape; Neon is the better fit for the analytical dataset. Pick one per deployment, not both.

## What exists now, and what is pending

- `infra/neon/schema.sql`: the production schema (jobs, feedback, events, meta) with `uuid`, `timestamptz`, `jsonb` and the indexes the queries need.
- **Pending:** the runtime adapter. The store interface is already narrow (`JobStore` in `syrth_web/store.py`), but writing a Postgres adapter without a Neon branch to test it against would produce unverified code, and this project does not ship that. When a branch and `DATABASE_URL` exist, the adapter is written and the same test suite runs against both stores.

## Configuration (when the adapter lands)

```console
DATABASE_URL=postgresql://user:password@ep-...-pooler.eu-central-1.aws.neon.tech/syrth?sslmode=require
SYRTH_WEB_STORE=postgres
```

Secrets stay in the deployment's secret store, never in the repository. The
connection string is a credential: it is never logged, and the app never writes
it into a job row.

## What Neon does not do here

It does not replace the object storage for reports and scanned inputs (R2 or any
S3-compatible bucket), it is not used by the analyser, and it is not needed for
the local service.
