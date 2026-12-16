# Telecom Network KPI Monitoring

A small, dependency-free Python pipeline that ingests hourly telecom network
KPI records (latency, packet loss, throughput, dropped-call rate,
availability), runs data-quality checks, detects SLA breaches and statistical
anomalies, and produces a per-site KPI summary plus a static HTML dashboard.

> **Honest note on data:** every record in this project is **synthetic**,
> generated locally by `telecom_kpi/generator.py` with a fixed seed. No real
> network, site, customer, or company data is used, and this is not a
> production-deployed system. The project is inspired by my background
> building SQL/Python pipelines for network KPI reporting as a Graduate Data
> Engineering Trainee at Vodafone Idea, rebuilt here from scratch on invented
> data.

## Role this proves

- **Networking / NOC-style monitoring** — cell/site KPIs, SLA thresholds for
  latency, packet loss, throughput, dropped calls, and availability, and
  worst-site-first triage.
- **Data Engineering** — ingestion, data-quality validation, deduplication,
  deterministic synthetic data, CSV/JSON outputs, tests, and CI.
- **Data Analyst** — per-site aggregation, breach-rate ranking, and a
  dashboard a non-engineer can read.

## Problem

Network operations teams get a stream of hourly KPI counters per cell. Raw
counters do not answer the questions that matter: *Which sites are breaking
SLA? Is this spike normal for this cell, or a real fault? Can I trust this
feed at all?* This pipeline answers those three questions in order: reject
bad data first, flag SLA breaches against fixed thresholds, then flag
anomalies against each cell's own history.

## Architecture

```mermaid
flowchart LR
    A[Synthetic generator<br/>fixed seed, 24 cells] --> B[Ingest + data-quality checks<br/>required fields, valid ranges, duplicates]
    B -->|rejected with reasons| R[Rejected records]
    B -->|clean records| C[SLA breach detection<br/>latency / packet loss / throughput<br/>dropped calls / availability]
    B --> D[Anomaly detection<br/>per-cell z-score, threshold 3.0]
    C --> E[Per-site aggregation<br/>averages, min availability,<br/>breach rate, anomaly count]
    D --> E
    E --> F[site_kpi_summary.csv / .json]
    C --> G[sla_breaches.json]
    D --> H[anomalies.json]
    E --> I[dashboard.html<br/>static, no JavaScript]
```

## Tech stack

- Python 3.11+ — **standard library only** (`random`, `statistics`, `csv`,
  `json`, `argparse`, `unittest`). Nothing to install.
- GitHub Actions CI running the test suite on Python 3.11 and 3.12.

## Features

- **Synthetic data generator** — 12 sites × 2 cells, 4G/5G, 3 regions, hourly
  records with busy-hour load patterns and ~1.5% deliberately degraded hours
  (congestion-style spikes) so detection has something real to find. Fixed
  seed = fully reproducible.
- **Data-quality checks** — missing fields, non-numeric values, physically
  impossible ranges (e.g. availability > 100%), unknown technology, and
  duplicate `(timestamp, cell_id)` reports are rejected with reasons, kept
  separate from SLA breaches: a broken feed is not a network fault.
- **SLA breach detection** — latency > 100 ms, packet loss > 2%, throughput
  < 10 Mbps, dropped-call rate > 2%, availability < 99.5%. Each breach names
  the exact rules broken.
- **Anomaly detection** — per-cell z-score on latency, packet loss, and
  dropped-call rate (flag at z ≥ 3.0). A cell is judged against its own
  history, not a global average, so a busy urban cell is not flagged for
  being busy.
- **Aggregated outputs** — per-site summary sorted worst-first by breach
  rate, as CSV and JSON, plus breach/anomaly detail JSON and the raw
  synthetic input for audit/replay.
- **Static HTML dashboard** — KPI cards and the site table in one
  self-contained file, no JavaScript or external assets.

## Quick start

Requires Python 3.11 or newer. No dependencies to install.

```bash
git clone https://github.com/pranav13-ai/telecom-network-kpi-monitoring.git
cd telecom-network-kpi-monitoring

# Run the pipeline (7 days of hourly data, seed 42)
python3 main.py

# Options: more days, different seed, custom output folder
python3 main.py --days 14 --seed 7 --output-dir outputs

# Run the tests
python3 -m unittest discover -s tests -v

# View the dashboard
open outputs/dashboard.html   # or just open the file in a browser
```

## Sample output (actual run)

From `python3 main.py` with the defaults (7 days, seed 42):

```text
Input records:        4032
Clean records:        4032
Rejected (DQ):        0
SLA breach records:   191
Anomaly flags:        204
Worst site:           SITE-007 (North, 4G) - 6.25% breach rate, avg latency 31.07 ms
Outputs written:
  outputs/site_kpi_summary.csv
  outputs/site_kpi_summary.json
  outputs/sla_breaches.json
  outputs/anomalies.json
  outputs/dashboard.html
  outputs/synthetic_kpi_records.json
```

Top of `outputs/site_kpi_summary.csv` (worst sites first):

| site_id | region | tech | avg_latency_ms | avg_packet_loss_pct | avg_throughput_mbps | min_availability_pct | sla_breach_rate_pct | anomaly_flags |
|---|---|---|---|---|---|---|---|---|
| SITE-007 | North | 4G | 31.07 | 0.482 | 45.54 | 97.951 | 6.25 | 22 |
| SITE-003 | South | 4G | 26.54 | 0.463 | 41.66 | 98.207 | 6.25 | 21 |
| SITE-004 | North | 5G | 27.45 | 0.464 | 136.46 | 98.153 | 5.65 | 24 |
| SITE-006 | South | 5G | 26.74 | 0.461 | 84.59 | 97.89 | 5.06 | 18 |

Strongest anomaly found: `SITE-006-C2` latency hit **175.98 ms** against a
cell mean of 26.8 ms (z-score **11.12**) — exactly the kind of spike an
operator would want paged, and one a simple daily average would hide.

Tests: `python3 -m unittest discover -s tests -v` → **11 tests, all passing**.

## Project structure

```text
telecom-network-kpi-monitoring/
├── main.py                        # CLI entry point
├── telecom_kpi/
│   ├── __init__.py
│   ├── generator.py               # deterministic synthetic KPI data
│   ├── pipeline.py                # DQ checks, SLA + anomaly detection, aggregation, writers
│   └── dashboard.py               # static HTML dashboard renderer
├── tests/
│   └── test_pipeline.py           # unittest suite (11 tests)
├── .github/workflows/ci.yml       # tests + smoke run on push / PR
├── .gitignore
├── LICENSE                        # MIT
└── README.md
```

Generated files land in `outputs/` (git-ignored).

## Design decisions and tradeoffs

- **Standard library only.** No pandas/numpy means the project runs anywhere
  with zero setup and every calculation is visible in the code. The tradeoff
  is no vectorized speed — fine at thousands of records, wrong at millions;
  at that scale I would move ingestion to a warehouse and keep the same
  checks as SQL/dbt tests.
- **Data-quality failures ≠ SLA breaches.** Availability of 104% is a broken
  feed, not a network outage. Keeping them separate stops bad data from
  paging an operator or polluting the averages.
- **Per-cell z-score instead of one global threshold.** Cells have different
  normal baselines. Z-score is simple and explainable; its weakness is that
  a long degradation inflates the mean/std-dev and can mask itself, which is
  why the fixed SLA thresholds run alongside it. A production version would
  use a rolling baseline window.
- **Deterministic synthetic data.** A fixed seed makes results, tests, and
  this README reproducible byte-for-byte. The cost is realism: real counters
  have gaps, clock skew, and late arrivals that a generator only imitates.
- **Static HTML over a dashboard framework.** One file, no server, easy to
  attach to a report. It does not auto-refresh or drill down — deliberate
  scope for a portfolio project.

## How to explain this in an interview

"In my trainee role I worked on pipelines that extracted network KPIs, so I
rebuilt that idea as a clean-room project on synthetic data. It generates
hourly KPI records for 24 cells, validates them — missing fields, impossible
ranges, duplicates — then checks two different things: fixed SLA thresholds,
like latency over 100 ms or availability under 99.5%, and per-cell z-score
anomalies, so a cell is compared to its own history rather than a global
average. The output is a worst-site-first summary in CSV/JSON and a static
dashboard. On the default run that's 4,032 records, 191 SLA breach records,
and 204 anomaly flags, with the worst site at a 6.25% breach rate. I kept it
standard-library only so anyone can run it with no setup, and there are 11
unit tests plus CI. The honest limits: the data is synthetic, z-score can
mask a long degradation, and at real scale I'd move this into a warehouse
with a rolling baseline."

## License

MIT — see [LICENSE](LICENSE).
