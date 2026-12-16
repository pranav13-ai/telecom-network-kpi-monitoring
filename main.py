#!/usr/bin/env python3
"""Entry point: generate synthetic KPI data, run the pipeline, write outputs.

Usage:
    python3 main.py                 # 7 days, seed 42, outputs/ directory
    python3 main.py --days 14 --seed 7 --output-dir outputs
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from telecom_kpi.dashboard import write_dashboard
from telecom_kpi.generator import generate_records
from telecom_kpi.pipeline import run_pipeline, write_outputs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=7, help="days of hourly data (default: 7)")
    parser.add_argument("--seed", type=int, default=42, help="random seed (default: 42)")
    parser.add_argument("--output-dir", default="outputs", help="output directory (default: outputs)")
    args = parser.parse_args()

    records = generate_records(days=args.days, seed=args.seed)
    result = run_pipeline(records)

    out = Path(args.output_dir)
    paths = write_outputs(result, out)
    paths["dashboard_html"] = write_dashboard(result, out)
    # Keep the raw synthetic input too, so results can be audited / replayed.
    raw_path = out / "synthetic_kpi_records.json"
    raw_path.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")
    paths["raw_records_json"] = raw_path

    print(f"Input records:        {result['input_records']}")
    print(f"Clean records:        {result['clean_records']}")
    print(f"Rejected (DQ):        {result['rejected_records']}")
    print(f"SLA breach records:   {result['sla_breach_records']}")
    print(f"Anomaly flags:        {result['anomaly_flags']}")
    if result["site_summary"]:
        worst = result["site_summary"][0]
        print(
            f"Worst site:           {worst['site_id']} ({worst['region']}, {worst['technology']}) "
            f"- {worst['sla_breach_rate_pct']}% breach rate, "
            f"avg latency {worst['avg_latency_ms']} ms"
        )
    print("Outputs written:")
    for path in paths.values():
        print(f"  {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
