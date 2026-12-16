"""Unit tests: python3 -m unittest discover -s tests -v"""

import csv
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from telecom_kpi.dashboard import render_dashboard
from telecom_kpi.generator import generate_records
from telecom_kpi.pipeline import (
    aggregate_by_site,
    detect_anomalies,
    ingest,
    run_pipeline,
    sla_breaches_for,
    validate_record,
    write_outputs,
)


def make_record(**overrides):
    record = {
        "timestamp": "2026-01-05T00:00:00+00:00",
        "site_id": "SITE-001",
        "cell_id": "SITE-001-C1",
        "region": "North",
        "technology": "5G",
        "latency_ms": 30.0,
        "packet_loss_pct": 0.2,
        "throughput_mbps": 120.0,
        "dropped_call_rate_pct": 0.3,
        "availability_pct": 99.9,
    }
    record.update(overrides)
    return record


class TestGenerator(unittest.TestCase):
    def test_deterministic_with_fixed_seed(self):
        self.assertEqual(generate_records(days=2, seed=42), generate_records(days=2, seed=42))

    def test_record_count_and_shape(self):
        records = generate_records(days=1, seed=1)
        self.assertEqual(len(records), 24 * 24)  # 24 cells x 24 hours
        self.assertEqual(validate_record(records[0]), [])


class TestDataQuality(unittest.TestCase):
    def test_valid_record_passes(self):
        self.assertEqual(validate_record(make_record()), [])

    def test_out_of_range_and_missing_fields_rejected(self):
        self.assertTrue(validate_record(make_record(availability_pct=104.0)))
        broken = make_record()
        del broken["latency_ms"]
        self.assertTrue(any("latency_ms" in e for e in validate_record(broken)))

    def test_ingest_rejects_duplicates(self):
        clean, rejected = ingest([make_record(), make_record()])
        self.assertEqual(len(clean), 1)
        self.assertEqual(len(rejected), 1)
        self.assertIn("duplicate", rejected[0]["errors"][0])


class TestSlaAndAnomalies(unittest.TestCase):
    def test_healthy_record_has_no_breaches(self):
        self.assertEqual(sla_breaches_for(make_record()), [])

    def test_breach_rules_named(self):
        breaches = sla_breaches_for(
            make_record(latency_ms=250.0, packet_loss_pct=5.0, availability_pct=98.0)
        )
        self.assertEqual(set(breaches), {"latency", "packet_loss", "availability"})

    def test_zscore_flags_spike_not_normal_hours(self):
        records = [
            make_record(timestamp=f"2026-01-05T{h:02d}:00:00+00:00", latency_ms=30.0 + (h % 3))
            for h in range(20)
        ]
        records.append(make_record(timestamp="2026-01-06T00:00:00+00:00", latency_ms=400.0))
        anomalies = detect_anomalies(records)
        latency_flags = [a for a in anomalies if a["metric"] == "latency_ms"]
        self.assertEqual(len(latency_flags), 1)
        self.assertEqual(latency_flags[0]["value"], 400.0)
        self.assertGreaterEqual(latency_flags[0]["z_score"], 3.0)


class TestAggregationAndOutputs(unittest.TestCase):
    def test_aggregate_math(self):
        records = [make_record(latency_ms=20.0), make_record(
            timestamp="2026-01-05T01:00:00+00:00", latency_ms=40.0)]
        summary = aggregate_by_site(records, breaches=[], anomalies=[])
        self.assertEqual(len(summary), 1)
        self.assertEqual(summary[0]["avg_latency_ms"], 30.0)
        self.assertEqual(summary[0]["sla_breach_rate_pct"], 0.0)

    def test_end_to_end_and_outputs(self):
        result = run_pipeline(generate_records(days=3, seed=42))
        self.assertEqual(result["clean_records"], 24 * 72)
        self.assertEqual(result["rejected_records"], 0)
        self.assertEqual(len(result["site_summary"]), 12)
        # Degraded synthetic hours should produce some breaches/anomalies.
        self.assertGreater(result["sla_breach_records"], 0)

        with tempfile.TemporaryDirectory() as tmp:
            paths = write_outputs(result, tmp)
            with paths["summary_csv"].open(newline="", encoding="utf-8") as fh:
                rows = list(csv.DictReader(fh))
            self.assertEqual(len(rows), 12)
            loaded = json.loads(paths["summary_json"].read_text(encoding="utf-8"))
            self.assertEqual(loaded[0]["site_id"], result["site_summary"][0]["site_id"])

    def test_dashboard_contains_summary(self):
        result = run_pipeline(generate_records(days=1, seed=42))
        page = render_dashboard(result)
        self.assertIn("Telecom Network KPI Dashboard", page)
        self.assertIn(result["site_summary"][0]["site_id"], page)
        self.assertIn("Synthetic data only", page)


if __name__ == "__main__":
    unittest.main()
