"""Render a small static HTML dashboard from pipeline results.

No JavaScript, no external assets: one self-contained file that can be
opened in any browser or attached to a report.
"""

from __future__ import annotations

import html
from pathlib import Path


def _card(label: str, value: object) -> str:
    return (
        f'<div class="card"><div class="value">{html.escape(str(value))}</div>'
        f'<div class="label">{html.escape(label)}</div></div>'
    )


def render_dashboard(result: dict) -> str:
    summary = result["site_summary"]
    rows = "\n".join(
        "<tr>"
        f"<td>{html.escape(s['site_id'])}</td>"
        f"<td>{html.escape(s['region'])}</td>"
        f"<td>{html.escape(s['technology'])}</td>"
        f"<td>{s['avg_latency_ms']}</td>"
        f"<td>{s['avg_packet_loss_pct']}</td>"
        f"<td>{s['avg_throughput_mbps']}</td>"
        f"<td>{s['avg_dropped_call_rate_pct']}</td>"
        f"<td>{s['min_availability_pct']}</td>"
        f"<td>{s['sla_breach_records']} ({s['sla_breach_rate_pct']}%)</td>"
        f"<td>{s['anomaly_flags']}</td>"
        "</tr>"
        for s in summary
    )
    worst = summary[0]["site_id"] if summary else "n/a"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Telecom Network KPI Dashboard (synthetic data)</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #1a1a1a; }}
  .cards {{ display: flex; flex-wrap: wrap; gap: 1rem; margin: 1rem 0; }}
  .card {{ border: 1px solid #ccc; border-radius: 8px; padding: 1rem 1.25rem; min-width: 9rem; }}
  .value {{ font-size: 1.6rem; font-weight: 700; }}
  .label {{ color: #555; font-size: 0.85rem; }}
  table {{ border-collapse: collapse; width: 100%; }}
  th, td {{ border: 1px solid #ccc; padding: 0.4rem 0.6rem; text-align: right; }}
  th:first-child, td:first-child, th:nth-child(2), td:nth-child(2) {{ text-align: left; }}
  thead {{ background: #f0f0f0; }}
  .note {{ color: #555; font-size: 0.9rem; }}
</style>
</head>
<body>
<h1>Telecom Network KPI Dashboard</h1>
<p class="note">Synthetic data only &mdash; generated locally, no real network data.
Sites are sorted worst-first by SLA breach rate.</p>
<div class="cards">
{_card("Records processed", result["clean_records"])}
{_card("Rejected (data quality)", result["rejected_records"])}
{_card("SLA breach records", result["sla_breach_records"])}
{_card("Anomaly flags", result["anomaly_flags"])}
{_card("Worst site (breach rate)", worst)}
</div>
<table>
<thead><tr>
<th>Site</th><th>Region</th><th>Tech</th><th>Avg latency (ms)</th>
<th>Avg packet loss (%)</th><th>Avg throughput (Mbps)</th>
<th>Avg dropped calls (%)</th><th>Min availability (%)</th>
<th>SLA breaches</th><th>Anomalies</th>
</tr></thead>
<tbody>
{rows}
</tbody>
</table>
</body>
</html>
"""


def write_dashboard(result: dict, output_dir: str | Path) -> Path:
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / "dashboard.html"
    path.write_text(render_dashboard(result), encoding="utf-8")
    return path
