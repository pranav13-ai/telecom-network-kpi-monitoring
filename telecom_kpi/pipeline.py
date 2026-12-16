"""Ingestion, data-quality checks, SLA / anomaly detection, aggregation.

The pipeline is intentionally plain: records are dicts, thresholds are
named constants, and every stage is a small function that can be unit
tested on its own. Standard library only.
"""

from __future__ import annotations

import csv
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

# --- SLA thresholds (a record breaches if any rule fails) -------------------
SLA = {
    "latency_ms_max": 100.0,          # round-trip latency ceiling
    "packet_loss_pct_max": 2.0,       # packet loss ceiling
    "throughput_mbps_min": 10.0,      # throughput floor
    "dropped_call_rate_pct_max": 2.0, # dropped-call ceiling
    "availability_pct_min": 99.5,     # availability floor
}

# Plausible physical ranges; anything outside is a data-quality failure,
# not an SLA breach (e.g. availability of 104% is a broken feed).
VALID_RANGES = {
    "latency_ms": (0.0, 5000.0),
    "packet_loss_pct": (0.0, 100.0),
    "throughput_mbps": (0.0, 10000.0),
    "dropped_call_rate_pct": (0.0, 100.0),
    "availability_pct": (0.0, 100.0),
}

REQUIRED_FIELDS = (
    "timestamp", "site_id", "cell_id", "region", "technology",
    *VALID_RANGES.keys(),
)

# Metrics watched for statistical anomalies, per cell.
ANOMALY_METRICS = ("latency_ms", "packet_loss_pct", "dropped_call_rate_pct")
Z_SCORE_THRESHOLD = 3.0


# --- Data quality ------------------------------------------------------------

def validate_record(record: dict) -> list[str]:
    """Return a list of data-quality problems; empty means the record is clean."""
    errors: list[str] = []
    for field in REQUIRED_FIELDS:
        if field not in record or record[field] in (None, ""):
            errors.append(f"missing field: {field}")
    if errors:
        return errors

    if record["technology"] not in ("4G", "5G"):
        errors.append(f"unknown technology: {record['technology']!r}")

    for field, (low, high) in VALID_RANGES.items():
        value = record[field]
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            errors.append(f"{field} is not numeric: {value!r}")
        elif math.isnan(value) or not (low <= value <= high):
            errors.append(f"{field} out of range [{low}, {high}]: {value}")
    return errors


def ingest(records: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split raw records into (clean, rejected).

    Rejected entries keep the original record plus its ``errors`` list.
    Exact duplicates on (timestamp, cell_id) are rejected too: the same
    cell cannot report twice for the same hour.
    """
    clean: list[dict] = []
    rejected: list[dict] = []
    seen: set[tuple[str, str]] = set()

    for record in records:
        errors = validate_record(record)
        key = (str(record.get("timestamp")), str(record.get("cell_id")))
        if not errors and key in seen:
            errors = [f"duplicate record for {key[1]} at {key[0]}"]
        if errors:
            rejected.append({"record": record, "errors": errors})
        else:
            seen.add(key)
            clean.append(record)
    return clean, rejected


# --- SLA breach detection ----------------------------------------------------

def sla_breaches_for(record: dict) -> list[str]:
    """Names of SLA rules this (clean) record breaks."""
    breaches = []
    if record["latency_ms"] > SLA["latency_ms_max"]:
        breaches.append("latency")
    if record["packet_loss_pct"] > SLA["packet_loss_pct_max"]:
        breaches.append("packet_loss")
    if record["throughput_mbps"] < SLA["throughput_mbps_min"]:
        breaches.append("throughput")
    if record["dropped_call_rate_pct"] > SLA["dropped_call_rate_pct_max"]:
        breaches.append("dropped_calls")
    if record["availability_pct"] < SLA["availability_pct_min"]:
        breaches.append("availability")
    return breaches


# --- Anomaly detection (per-cell z-score) ------------------------------------

def detect_anomalies(records: list[dict], threshold: float = Z_SCORE_THRESHOLD) -> list[dict]:
    """Flag records whose metric is ``threshold``+ std-devs from its cell mean.

    Comparing a cell against its own history matters: a busy urban cell and
    a quiet rural cell have different normal latency, so a single global
    threshold would flag the wrong one. Cells with <8 records or zero
    variance are skipped (not enough history to judge).
    """
    by_cell: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        by_cell[record["cell_id"]].append(record)

    anomalies: list[dict] = []
    for cell_id, cell_records in by_cell.items():
        if len(cell_records) < 8:
            continue
        for metric in ANOMALY_METRICS:
            values = [r[metric] for r in cell_records]
            mean = statistics.fmean(values)
            stdev = statistics.pstdev(values)
            if stdev == 0:
                continue
            for record in cell_records:
                z = (record[metric] - mean) / stdev
                if z >= threshold:  # only high-side spikes hurt subscribers
                    anomalies.append(
                        {
                            "timestamp": record["timestamp"],
                            "site_id": record["site_id"],
                            "cell_id": cell_id,
                            "metric": metric,
                            "value": record[metric],
                            "cell_mean": round(mean, 3),
                            "z_score": round(z, 2),
                        }
                    )
    anomalies.sort(key=lambda a: (-a["z_score"], a["timestamp"]))
    return anomalies


# --- Aggregation -------------------------------------------------------------

def aggregate_by_site(
    records: list[dict], breaches: list[dict], anomalies: list[dict]
) -> list[dict]:
    """One summary row per site: averages, worst availability, breach/anomaly counts."""
    breach_count: dict[str, int] = defaultdict(int)
    for breach in breaches:
        breach_count[breach["site_id"]] += 1
    anomaly_count: dict[str, int] = defaultdict(int)
    for anomaly in anomalies:
        anomaly_count[anomaly["site_id"]] += 1

    by_site: dict[str, list[dict]] = defaultdict(list)
    for record in records:
        by_site[record["site_id"]].append(record)

    summary = []
    for site_id in sorted(by_site):
        rows = by_site[site_id]
        n = len(rows)
        summary.append(
            {
                "site_id": site_id,
                "region": rows[0]["region"],
                "technology": rows[0]["technology"],
                "records": n,
                "avg_latency_ms": round(statistics.fmean(r["latency_ms"] for r in rows), 2),
                "avg_packet_loss_pct": round(statistics.fmean(r["packet_loss_pct"] for r in rows), 3),
                "avg_throughput_mbps": round(statistics.fmean(r["throughput_mbps"] for r in rows), 2),
                "avg_dropped_call_rate_pct": round(
                    statistics.fmean(r["dropped_call_rate_pct"] for r in rows), 3
                ),
                "min_availability_pct": round(min(r["availability_pct"] for r in rows), 3),
                "sla_breach_records": breach_count[site_id],
                "sla_breach_rate_pct": round(100.0 * breach_count[site_id] / n, 2),
                "anomaly_flags": anomaly_count[site_id],
            }
        )
    # Worst offenders first: highest breach rate, then most anomalies.
    summary.sort(key=lambda s: (-s["sla_breach_rate_pct"], -s["anomaly_flags"], s["site_id"]))
    return summary


def run_pipeline(records: list[dict]) -> dict:
    """Run every stage and return all results as one dict."""
    clean, rejected = ingest(records)

    breaches = []
    for record in clean:
        broken = sla_breaches_for(record)
        if broken:
            breaches.append(
                {
                    "timestamp": record["timestamp"],
                    "site_id": record["site_id"],
                    "cell_id": record["cell_id"],
                    "breached_rules": broken,
                }
            )

    anomalies = detect_anomalies(clean)
    summary = aggregate_by_site(clean, breaches, anomalies)

    return {
        "input_records": len(records),
        "clean_records": len(clean),
        "rejected_records": len(rejected),
        "rejected": rejected,
        "sla_breach_records": len(breaches),
        "breaches": breaches,
        "anomaly_flags": len(anomalies),
        "anomalies": anomalies,
        "site_summary": summary,
    }


# --- Output writers ----------------------------------------------------------

def write_outputs(result: dict, output_dir: str | Path) -> dict[str, Path]:
    """Write summary CSV/JSON and breach/anomaly JSON; return the paths."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    paths: dict[str, Path] = {}

    summary = result["site_summary"]
    csv_path = out / "site_kpi_summary.csv"
    if summary:
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(summary[0].keys()))
            writer.writeheader()
            writer.writerows(summary)
    else:
        csv_path.write_text("", encoding="utf-8")
    paths["summary_csv"] = csv_path

    for name, payload in (
        ("summary_json", summary),
        ("breaches_json", result["breaches"]),
        ("anomalies_json", result["anomalies"]),
    ):
        filename = {
            "summary_json": "site_kpi_summary.json",
            "breaches_json": "sla_breaches.json",
            "anomalies_json": "anomalies.json",
        }[name]
        path = out / filename
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        paths[name] = path
    return paths
