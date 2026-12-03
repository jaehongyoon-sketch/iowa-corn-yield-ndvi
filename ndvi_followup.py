"""Analyze county prediction bias, plot paired errors, and compare forecast dates."""

from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

def find_project_folder():
    """Find analyze.py beside this script or in the open terminal folder."""
    for folder in (Path(__file__).resolve().parent, Path.cwd()):
        if (
            (folder / "analyze.py").is_file()
            and (folder / "data" / "iowa_corn_yield_ndvi_2016_2024.csv").is_file()
        ):
            return folder
    raise SystemExit(
        "Iowa corn project folder not found. Open the folder containing analyze.py "
        "and data/ in VS Code, then run ndvi_followup.py from that folder."
    )


# A downloaded preview may run from a temporary directory.
sys.path.insert(0, str(find_project_folder()))
from analyze import DATA_PATH, ROOT, TARGET, TEST_YEARS, predict


OUTPUTS = ROOT / "outputs"
PREDICTIONS = OUTPUTS / "predictions_corn_ndvi.csv"
CUTOFF_DATA = ROOT / "data" / "iowa_forecast_cutoffs_2016_2024.csv"
HOLDOUT_FEATURES = ROOT / "data" / "iowa_forecast_cutoffs_2025.csv"
HOLDOUT_YIELDS = ROOT / "data" / "iowa_corn_yields_2025.csv"
EARTH_ENGINE_SCRIPT = ROOT / "earth_engine" / "export_forecast_cutoffs.js"
KEYS = ["county_fips", "year"]
WEATHER = ("mean_temp_f", "total_precip_in")
NDVI = "corn_ndvi"
CUTOFFS = ("June 30", "July 31")

# Both cutoffs use the same data products and the same historical crop mask.
EXPORT_JS = """var counties = ee.FeatureCollection('TIGER/2018/Counties')
  .filter(ee.Filter.eq('STATEFP', '19'));
var modis = ee.ImageCollection('MODIS/061/MOD13Q1');
var crop = ee.ImageCollection('USDA/NASS/CDL').select('cropland');
var gridmet = ee.ImageCollection('IDAHO_EPSCOR/GRIDMET');

var tables = ee.List.sequence(2016, 2024).map(function (year) {
  year = ee.Number(year);
  var start = ee.Date.fromYMD(year, 6, 1);
  var ndviProjection = ee.Image(modis.filterDate(start, start.advance(1, 'month')).first())
    .select('NDVI').projection();
  var cropHistory = crop.filterDate(
    ee.Date.fromYMD(year.subtract(2), 1, 1), ee.Date.fromYMD(year, 1, 1)
  );
  var cropProjection = ee.Image(cropHistory.first()).projection();
  var cornMask = cropHistory.map(function (image) {
    return image.eq(1);
  }).max().setDefaultProjection(cropProjection)
    .reduceResolution({reducer: ee.Reducer.mean(), maxPixels: 512})
    .reproject({crs: ndviProjection, scale: 250}).gte(0.5);

  return ee.FeatureCollection(ee.List([7, 8]).map(function (endMonth) {
    endMonth = ee.Number(endMonth);
    var end = ee.Date.fromYMD(year, endMonth, 1);
    // Retain only MODIS composites whose full 16-day window ends by the cutoff.
    var scenes = modis.filterDate(start, end.advance(-15, 'day'));
    var ndvi = scenes.map(function (image) {
      return image.select('NDVI').multiply(0.0001)
        .updateMask(image.select('SummaryQA').eq(0));
    }).mean().updateMask(cornMask).rename('corn_ndvi');
    var ndviRows = ndvi.reduceRegions({
      collection: counties,
      reducer: ee.Reducer.mean().setOutputs(['corn_ndvi']),
      crs: ndviProjection, scale: 250, tileScale: 4
    });

    var days = gridmet.filterDate(start, end);
    var weatherProjection = ee.Image(days.first()).select('tmmx').projection();
    var kelvin = days.select('tmmx').mean().add(days.select('tmmn').mean()).divide(2);
    var weather = kelvin.subtract(273.15).multiply(1.8).add(32).rename('mean_temp_f')
      .addBands(days.select('pr').sum().divide(25.4).rename('total_precip_in'));
    var weatherRows = weather.reduceRegions({
      collection: counties, reducer: ee.Reducer.mean(), crs: weatherProjection,
      scale: weatherProjection.nominalScale()
    });

    var joined = ee.Join.saveFirst('ndvi_row').apply({
      primary: weatherRows, secondary: ndviRows,
      condition: ee.Filter.equals({leftField: 'GEOID', rightField: 'GEOID'})
    });
    return ee.FeatureCollection(joined).map(function (county) {
      return ee.Feature(null, {
        county_fips: county.get('GEOID'),
        year: year,
        cutoff: ee.Algorithms.If(endMonth.eq(7), 'June 30', 'July 31'),
        mean_temp_f: county.get('mean_temp_f'),
        total_precip_in: county.get('total_precip_in'),
        corn_ndvi: ee.Feature(county.get('ndvi_row')).get('corn_ndvi')
      });
    });
  })).flatten();
});

Export.table.toDrive({
  collection: ee.FeatureCollection(tables).flatten(),
  description: 'iowa_forecast_cutoffs_2016_2024',
  fileFormat: 'CSV',
  selectors: ['county_fips', 'year', 'cutoff', 'mean_temp_f', 'total_precip_in', 'corn_ndvi']
});
"""


def analyze_bias():
    """Summarize historical signed errors and plot the paired errors by year."""
    rows = pd.read_csv(PREDICTIONS, usecols=[
        *KEYS, TARGET, "weather_prediction", "weather_corn_ndvi_prediction",
    ])
    rows["weather_error"] = rows["weather_prediction"] - rows[TARGET]
    rows["weather_corn_ndvi_error"] = rows["weather_corn_ndvi_prediction"] - rows[TARGET]
    summary = rows.groupby("year").agg(
        counties=("county_fips", "size"),
        weather_bias=("weather_error", "mean"),
        weather_corn_ndvi_bias=("weather_corn_ndvi_error", "mean"),
    )
    summary["bias_change"] = summary["weather_corn_ndvi_bias"] - summary["weather_bias"]
    summary.to_csv(OUTPUTS / "annual_signed_errors.csv")
    print("\nAnnual mean signed error (predicted minus actual, bu/acre)")
    print(summary.to_string(float_format=lambda value: f"{value:+.2f}"))

    plot_rows = rows.loc[rows["year"].isin([2023, 2024])]
    error_cols = ["weather_error", "weather_corn_ndvi_error"]
    limit = max(1, np.max(np.abs(plot_rows[error_cols].to_numpy())) * 1.08)
    fig, axes = plt.subplots(1, 2, figsize=(10, 5), sharex=True, sharey=True,
                            constrained_layout=True)
    for year, ax in zip((2023, 2024), axes):
        year_rows = plot_rows.loc[plot_rows["year"].eq(year)]
        ax.scatter(year_rows["weather_error"], year_rows["weather_corn_ndvi_error"],
                   color="#176b75", alpha=0.72, s=31, edgecolors="white", linewidths=0.35)
        ax.plot([-limit, limit], [-limit, limit], linestyle="--", color="#59636f", linewidth=1)
        ax.axhline(0, color="#a2aab3", linewidth=0.8)
        ax.axvline(0, color="#a2aab3", linewidth=0.8)
        ax.set(xlim=(-limit, limit), ylim=(-limit, limit),
               title=f"{year} | {len(year_rows)} counties", aspect="equal")
        ax.spines[["top", "right"]].set_visible(False)
    fig.suptitle("County-level forecast errors with and without corn NDVI", fontsize=14)
    fig.supxlabel("Weather model error (bu/acre)")
    fig.supylabel("Weather + corn NDVI model error (bu/acre)")
    fig.savefig(OUTPUTS / "county_signed_error_scatter.png", dpi=180)
    plt.close(fig)


def compare_cutoffs(holdout=False):
    """Refit the two models at each cutoff on identical complete county-years."""
    feature_names = [*WEATHER, NDVI]
    features = pd.read_csv(CUTOFF_DATA, usecols=[*KEYS, "cutoff", *feature_names],
                           dtype={"county_fips": str})
    yields = pd.read_csv(DATA_PATH, usecols=[*KEYS, "county", TARGET], dtype={"county_fips": str})
    test_years = TEST_YEARS
    suffix = ""
    if holdout:
        new_features = pd.read_csv(HOLDOUT_FEATURES, usecols=[*KEYS, "cutoff", *feature_names],
                                   dtype={"county_fips": str})
        new_yields = pd.read_csv(HOLDOUT_YIELDS, usecols=[*KEYS, "county", TARGET],
                                 dtype={"county_fips": str})
        if not new_features["year"].eq(2025).all() or not new_yields["year"].eq(2025).all():
            raise ValueError("Holdout files must contain only 2025 rows.")
        features = pd.concat([features, new_features], ignore_index=True)
        yields = pd.concat([yields, new_yields], ignore_index=True)
        test_years = (2025,)
        suffix = "_2025"
    if set(features["cutoff"]) != set(CUTOFFS):
        raise ValueError("The Earth Engine CSV must contain June 30 and July 31.")
    features[feature_names] = features[feature_names].apply(pd.to_numeric, errors="raise")
    features[feature_names] = features[feature_names].replace([np.inf, -np.inf], np.nan)
    by_cutoff = features.pivot(index=KEYS, columns="cutoff", values=feature_names)
    by_cutoff.columns = [f"{feature}_{cutoff}" for feature, cutoff in by_cutoff.columns]
    complete = yields.merge(by_cutoff.reset_index(), on=KEYS, how="left", validate="one_to_one")
    complete = complete.dropna(subset=[TARGET, *by_cutoff.columns])

    results = []
    for year in test_years:
        train = complete.loc[complete["year"].lt(year)]
        test = complete.loc[complete["year"].eq(year)]
        if train.empty or test.empty:
            raise ValueError(f"No complete training or evaluation rows for {year}.")
        for cutoff in CUTOFFS:
            weather_features = tuple(f"{feature}_{cutoff}" for feature in WEATHER)
            ndvi_features = (*weather_features, f"{NDVI}_{cutoff}")
            result = test[[*KEYS, "county", TARGET]].copy()
            result["cutoff"] = cutoff
            for label, inputs in [("weather", weather_features), ("weather_corn_ndvi", ndvi_features)]:
                result[f"{label}_prediction"] = predict(train, test, inputs)
                result[f"{label}_absolute_error"] = (result[f"{label}_prediction"] - result[TARGET]).abs()
            results.append(result)

    predictions = pd.concat(results, ignore_index=True)
    error_reduction = predictions["weather_absolute_error"] - predictions["weather_corn_ndvi_absolute_error"]
    predictions["ndvi_improved"] = error_reduction.gt(1e-9)
    predictions["ndvi_worsened"] = error_reduction.lt(-1e-9)
    metrics = dict(
        counties=(TARGET, "size"),
        weather_mae=("weather_absolute_error", "mean"),
        weather_corn_ndvi_mae=("weather_corn_ndvi_absolute_error", "mean"),
        improved=("ndvi_improved", "sum"),
        worsened=("ndvi_worsened", "sum"),
    )
    annual = predictions.groupby(["cutoff", "year"], sort=False).agg(**metrics).reset_index()
    pooled = predictions.groupby("cutoff", sort=False).agg(**metrics).reset_index()
    pooled.insert(1, "year", "Pooled")
    summary = annual if holdout else pd.concat([annual, pooled], ignore_index=True)
    summary["tied"] = summary["counties"] - summary["improved"] - summary["worsened"]
    summary["mae_reduction"] = summary["weather_mae"] - summary["weather_corn_ndvi_mae"]
    predictions.to_csv(OUTPUTS / f"forecast_cutoff_predictions{suffix}.csv", index=False)
    summary.to_csv(OUTPUTS / f"forecast_cutoff_mae{suffix}.csv", index=False)
    print(f"\nCommon county-years with actual yields and both cutoffs: {len(complete)}")
    print("June 30 vs July 31 (MAE, bu/acre)")
    print(summary.to_string(index=False, float_format=lambda value: f"{value:.2f}"))


def main():
    OUTPUTS.mkdir(exist_ok=True)
    if PREDICTIONS.is_file():
        analyze_bias()
    else:
        print(f"Signed errors and plot require {PREDICTIONS}.")
    if CUTOFF_DATA.is_file():
        compare_cutoffs()
        if HOLDOUT_FEATURES.is_file() and HOLDOUT_YIELDS.is_file():
            compare_cutoffs(holdout=True)
    else:
        EARTH_ENGINE_SCRIPT.parent.mkdir(exist_ok=True)
        EARTH_ENGINE_SCRIPT.write_text(EXPORT_JS, encoding="utf-8")
        print(f"\nJune/July comparison requires {CUTOFF_DATA.name}.")
        print(f"Run the generated script in Earth Engine Code Editor: {EARTH_ENGINE_SCRIPT}")
        print(f"Put the resulting CSV in {CUTOFF_DATA.parent} and rerun this file.")


if __name__ == "__main__":
    main()
