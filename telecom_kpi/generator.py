"""Deterministic synthetic telecom KPI data generator.

All records are invented for demonstration. No real network, site, or
company data is used. A fixed seed makes every run reproducible.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

REGIONS = ("North", "Central", "South")
TECHNOLOGIES = ("4G", "5G")

# 12 sites, 2 cells per site = 24 cells.
SITES = [
    {
        "site_id": f"SITE-{i:03d}",
        "region": REGIONS[(i - 1) % len(REGIONS)],
        "technology": TECHNOLOGIES[(i - 1) % len(TECHNOLOGIES)],
    }
    for i in range(1, 13)
]


def generate_records(days: int = 7, seed: int = 42) -> list[dict]:
    """Generate hourly KPI records per cell for ``days`` days.

    A small share of records are deliberately degraded (latency / packet-loss
    spikes, throughput drops) so SLA and anomaly detection have something
    realistic to find. The same seed always produces the same records.
    """
    if days <= 0:
        raise ValueError("days must be positive")

    rng = random.Random(seed)
    start = datetime(2026, 1, 5, tzinfo=timezone.utc)  # a Monday
    records: list[dict] = []

    for site in SITES:
        # Each site has a slightly different healthy baseline.
        base_latency = rng.uniform(22, 45)
        base_throughput = rng.uniform(85, 160) if site["technology"] == "5G" else rng.uniform(35, 80)
        for cell_index in (1, 2):
            cell_id = f"{site['site_id']}-C{cell_index}"
            for hour in range(days * 24):
                ts = start + timedelta(hours=hour)
                # Busy-hour load: latency up, throughput down in the evening.
                busy = 1.35 if 18 <= ts.hour <= 22 else 1.0

                latency = max(5.0, rng.gauss(base_latency * busy, 6))
                packet_loss = max(0.0, rng.gauss(0.35 * busy, 0.25))
                throughput = max(2.0, rng.gauss(base_throughput / busy, base_throughput * 0.12))
                dropped = max(0.0, rng.gauss(0.45 * busy, 0.3))
                availability = min(100.0, max(97.0, rng.gauss(99.85, 0.18)))

                # ~1.5% degraded hours: congestion / backhaul trouble.
                if rng.random() < 0.015:
                    latency *= rng.uniform(2.5, 4.5)
                    packet_loss += rng.uniform(1.5, 5.0)
                    throughput *= rng.uniform(0.25, 0.55)
                    dropped += rng.uniform(1.0, 3.5)
                    availability -= rng.uniform(0.6, 1.8)

                records.append(
                    {
                        "timestamp": ts.isoformat(),
                        "site_id": site["site_id"],
                        "cell_id": cell_id,
                        "region": site["region"],
                        "technology": site["technology"],
                        "latency_ms": round(latency, 2),
                        "packet_loss_pct": round(packet_loss, 3),
                        "throughput_mbps": round(throughput, 2),
                        "dropped_call_rate_pct": round(dropped, 3),
                        "availability_pct": round(min(100.0, availability), 3),
                    }
                )

    records.sort(key=lambda r: (r["timestamp"], r["cell_id"]))
    return records
