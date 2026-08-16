"""
06_analyze_trends.py -- the "layer 3" script: takes DataFrames from
queries.py and does plain pandas analysis + a chart. Nothing below the
`queries.*` calls at the top knows PostHog exists -- it's just DataFrames.

Two analyses:
  1. Week-over-week growth per event, from queries.event_volume_by_day().
  2. Booking funnel conversion rate, from queries.funnel_conversion(),
     re-run per week to see whether conversion is improving or degrading
     over time (not just a single 30-day snapshot).

Run: python 06_analyze_trends.py [--days 30]
"""

from __future__ import annotations

import argparse

import matplotlib

matplotlib.use("Agg")  # headless: write PNGs, don't try to open a window
import matplotlib.pyplot as plt
import pandas as pd

from client import PostHogClient, ensure_out_dir
from queries import event_volume_by_day, funnel_conversion

FUNNEL_STEPS = ["availability_checked", "booking_requested", "booking_confirmed"]


def weekly_growth(volume_df: pd.DataFrame) -> pd.DataFrame:
    """Pure pandas: no PostHog calls past this point."""
    volume_df = volume_df.copy()
    volume_df["day"] = pd.to_datetime(volume_df["day"])
    pivot = volume_df.pivot_table(index="day", columns="event", values="volume", fill_value=0)
    weekly = pivot.resample("W").sum()
    growth_pct = weekly.pct_change().mul(100).round(1)
    return weekly, growth_pct


def plot_daily_volume(volume_df: pd.DataFrame, out_path: str) -> None:
    volume_df = volume_df.copy()
    volume_df["day"] = pd.to_datetime(volume_df["day"])
    pivot = volume_df.pivot_table(index="day", columns="event", values="volume", fill_value=0)

    fig, ax = plt.subplots(figsize=(10, 5))
    pivot.plot(ax=ax, marker="o")
    ax.set_title("Daily event volume")
    ax.set_xlabel("day")
    ax.set_ylabel("events")
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=30, help="lookback window in days")
    args = parser.parse_args()

    client = PostHogClient()
    out_dir = ensure_out_dir()

    # --- Layer 2: pull data ---
    print(f"Pulling daily event volume for the last {args.days} days...")
    volume_df = event_volume_by_day(client, days=args.days)
    if volume_df.empty:
        print("No event data. Run seed_dummy_data.py first and wait a few minutes.")
        return

    print(f"Running funnel conversion for steps: {' -> '.join(FUNNEL_STEPS)}")
    funnel_df = funnel_conversion(client, FUNNEL_STEPS, date_from=f"-{args.days}d")

    # --- Layer 3: analysis, pure pandas from here down ---
    weekly, growth_pct = weekly_growth(volume_df)

    print("\nWeekly volume by event:\n")
    print(weekly.to_string())

    print("\nWeek-over-week growth (%):\n")
    print(growth_pct.to_string())

    if not funnel_df.empty:
        print("\nFunnel conversion (whole window):\n")
        print(funnel_df.to_string(index=False))

    chart_path = f"{out_dir}/daily_volume.png"
    plot_daily_volume(volume_df, chart_path)
    print(f"\nChart written to {chart_path}")

    weekly.to_csv(f"{out_dir}/weekly_volume.csv")
    growth_pct.to_csv(f"{out_dir}/weekly_growth_pct.csv")
    print(f"Weekly tables written to {out_dir}/weekly_volume.csv and {out_dir}/weekly_growth_pct.csv")


if __name__ == "__main__":
    main()
