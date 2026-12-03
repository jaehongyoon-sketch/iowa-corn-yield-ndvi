"""Plot June 30 and July 31 forecast MAE from the analysis output."""

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd


CSV_NAME = "forecast_cutoff_mae.csv"
CUTOFFS = ("June 30", "July 31")
MODELS = (
    ("weather_mae", "Weather only", "#27698C"),
    ("weather_corn_ndvi_mae", "Weather + corn NDVI", "#C6772F"),
)


def main():
    script_folder = Path(__file__).resolve().parent
    candidates = (
        script_folder / "outputs" / CSV_NAME,
        Path.cwd() / "outputs" / CSV_NAME,
    )
    source = next((path for path in candidates if path.is_file()), None)
    if source is None:
        raise SystemExit(
            f"Could not find outputs/{CSV_NAME}. Open the project folder that contains "
            "the CSV in VS Code or place this script next to ndvi_followup.py."
        )

    plot_mae(source)
    holdout = source.with_name("forecast_cutoff_mae_2025.csv")
    if holdout.is_file():
        plot_mae(holdout)


def plot_mae(source):
    results = pd.read_csv(source, dtype={"year": str})
    columns = [column for column, _, _ in MODELS]
    by_cutoff = results.set_index(["cutoff", "year"], verify_integrity=True)
    years = sorted(set(results["year"]) - {"Pooled"}, key=int)
    if results["year"].eq("Pooled").any():
        years.append("Pooled")
    expected = pd.MultiIndex.from_product([CUTOFFS, years], names=["cutoff", "year"])
    values = by_cutoff.reindex(expected)[columns]
    if not np.isfinite(values.to_numpy()).all() or values.lt(0).any().any():
        raise SystemExit("Expected a finite, nonnegative MAE for each date, year, and model.")

    positions = np.arange(len(years))
    width = 0.34
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.8), sharey=True, constrained_layout=True)
    for cutoff, ax in zip(CUTOFFS, axes):
        for offset, (column, label, color) in zip((-width / 2, width / 2), MODELS):
            bars = ax.bar(positions + offset, values.loc[cutoff, column], width,
                          label=label, color=color)
            ax.bar_label(bars, fmt="%.2f", padding=3, fontsize=8)
        ax.set_title(cutoff)
        ax.set_xticks(positions, years)
        ax.set_ylim(0, max(1, values.to_numpy().max() * 1.20))
        ax.set_axisbelow(True)
        ax.grid(axis="y", alpha=0.25)
    axes[0].set_ylabel("MAE (bushels per acre)")
    axes[0].legend(loc="upper left", frameon=False)
    fig.suptitle("Iowa corn yield forecast error by cutoff date")
    destination = source.with_suffix(".png")
    fig.savefig(destination, dpi=180)
    plt.close(fig)
    print(f"Saved {destination}")


if __name__ == "__main__":
    main()
