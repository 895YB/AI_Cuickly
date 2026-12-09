# Load tests (k6)

`read-paths.js` replays what people do most: open Overview, Cost, Adoption and
Optimization for the last 30 days, with an occasional CSV export, pausing 1–3 seconds
between pages. Each virtual user signs in as its own user and opens the **demo workspace**
(a year of invented data), so the queries do real work and no customer data is involved.

It signs in through the development sign-in, which exists only when `AUTH_PROVIDER=dev`.
It cannot run against production, by design.

```bash
docker compose up -d
docker run --rm -i -e BASE_URL=http://host.docker.internal:8000 \
  -e ORIGIN=http://localhost:5173 -e VUS=20 -e HOLD=1m \
  grafana/k6 run - < loadtest/read-paths.js
```

`VUS` (default 20) and `HOLD` (default `1m`) size the run. Each virtual user makes about
9 requests every 2–3 seconds, well under the 600 requests/minute per-session limit.

## Thresholds (the run fails if any is missed)

| Measure | Limit |
|---|---|
| Failed requests | under 1% |
| Page reads, p95 / p99 | under 800 ms / 2 s |
| CSV export, p95 | under 2 s |
| Checks passing | over 99% |

## Baseline (2026-12-09)

20 virtual users for 1m45s on a development laptop (Docker Desktop, 14 logical CPUs, the
whole stack on one machine). These are not production numbers; they are the reference
to compare later runs against.

| API setup | Requests/s | Read p95 | Read p99 | Export p95 | Errors | Result |
|---|---|---|---|---|---|---|
| 1 process, before Phase 12 fixes | ~10 | 3.39 s | 4.14 s | 1.93 s | 0% | fail |
| 1 process, after the fixes | 25.5 | 927 ms | 1.35 s | 674 ms | 0% | fail (p95) |
| 4 processes (`WEB_CONCURRENCY=4`) | 46.1 | 294 ms | 455 ms | 197 ms | 0% | pass |

The fixes: the demo ledger and demo adoption data are generated once per organization and
date range and cached (they are pure functions of those), and anomaly detection converts
each series to floats once instead of once per day.

The API is CPU-bound Python, so one process serves one request at a time between
database waits. Run about one worker per CPU core in production (`WEB_CONCURRENCY`);
rate limits are kept in Redis, so they hold across workers.
