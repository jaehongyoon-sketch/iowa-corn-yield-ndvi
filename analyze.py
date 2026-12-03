"""Show county-level errors or compare Iowa corn yield models."""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "iowa_corn_yield_ndvi_2016_2024.csv"
WEATHER_PATH = ROOT / "data" / "iowa_weather_2016_2024.csv"
OUTPUT_PATH = ROOT / "outputs" / "predictions.csv"
CORN_PREDICTIONS_PATH = OUTPUT_PATH.with_name("predictions_corn_ndvi.csv")
TEST_YEARS = (2022, 2023, 2024)
TARGET = "yield_bu_per_acre"
NDVI = "ndvi_jun_jul"
CORN_NDVI = "historical_corn_ndvi_jun_jul"
WEATHER = ("mean_temperature_jun_jul_f", "total_precipitation_jun_jul_in")
MODELS = (
    ("baseline", "Baseline", ()),
    ("ndvi", "+ NDVI", (NDVI,)),
    ("weather", "+ Weather", WEATHER),
    ("weather_ndvi", "+ Weather + NDVI", (*WEATHER, NDVI)),
)


def design_matrix(rows, training_counties, features):
    """Give each county its own intercept and share one year trend."""
    county = pd.Categorical(rows["county_fips"], categories=training_counties)
    if county.isna().any():
        raise ValueError("A test county has no observations in the training years.")

    # The first county is the reference. Its offset is included in the intercept.
    county_indicators = pd.get_dummies(county, drop_first=True, dtype=float)
    columns = [np.ones(len(rows)), rows["year"] - 2016, county_indicators]
    columns.extend(rows[feature] for feature in features)
    return np.column_stack(columns)


def predict(train, test, features):
    training_counties = sorted(train["county_fips"].unique())
    train_x = design_matrix(train, training_counties, features)
    test_x = design_matrix(test, training_counties, features)
    coefficients, _, _, _ = np.linalg.lstsq(train_x, train[TARGET], rcond=None)
    return (test_x * coefficients).sum(axis=1)


def merge_corn_ndvi(data, path):
    keys = ["county_fips", "year"]
    crop = pd.read_csv(path, usecols=[*keys, CORN_NDVI], dtype={"county_fips": str})
    merged = data.merge(crop, on=keys, how="outer", validate="one_to_one", indicator=True)
    if not merged["_merge"].eq("both").all():
        raise ValueError("The crop NDVI export must cover the same 891 county-year pairs as the project data.")

    observed = merged[CORN_NDVI].dropna()
    if observed.empty or not observed.between(-1, 1).all():
        raise ValueError("The crop NDVI export needs numeric NDVI values between -1 and 1.")
    return merged.drop(columns="_merge")


def analyze_county_errors(path, year):
    """Compare paired county errors and measure the impact of the five largest increases."""
    weather_error = "weather_absolute_error"
    corn_error = "weather_corn_ndvi_absolute_error"
    weather_prediction = "weather_prediction"
    corn_prediction = "weather_corn_ndvi_prediction"
    columns = [
        "year", "county_fips", "county", TARGET, weather_prediction,
        corn_prediction, weather_error, corn_error,
    ]
    predictions = pd.read_csv(path, usecols=columns, dtype={"county_fips": str})
    results = predictions.loc[predictions["year"].eq(year)].copy()
    if results.empty or results["county_fips"].duplicated().any():
        raise ValueError(f"Expected one prediction per county for {year}.")
    if not np.isfinite(results[columns[3:]].to_numpy()).all():
        raise ValueError(f"Missing or invalid yields, predictions, or absolute errors for {year}.")

    effect = "corn_ndvi_effect"
    change = "prediction_change"
    results[effect] = results[weather_error] - results[corn_error]
    results[change] = results[corn_prediction] - results[weather_prediction]
    results = results.sort_values([effect, "county_fips"])
    tied = np.isclose(results[effect], 0, atol=1e-9, rtol=0)
    improved = results.loc[~tied & results[effect].gt(0)]
    worsened = results.loc[~tied & results[effect].lt(0)]
    largest_increases = worsened.head(5)
    remaining = results.drop(index=largest_increases.index)

    print(f"{year}: {len(results)} counties | Improved: {len(improved)} | "
          f"Worsened: {len(worsened)} | Tied: {tied.sum()}")
    print(f"MAE (weather -> weather + corn NDVI): "
          f"{results[weather_error].mean():.2f} -> {results[corn_error].mean():.2f} bu/acre")
    print(f"Prediction increased in {results[change].gt(0).sum()} counties and "
          f"decreased in {results[change].lt(0).sum()} (mean change: {results[change].mean():+.2f} bu/acre).")
    if not largest_increases.empty:
        share = largest_increases[effect].sum() / worsened[effect].sum()
        print(f"Top {len(largest_increases)} counties account for {share:.1%} "
              "of the total absolute-error increase among worsened counties.")
        if not remaining.empty:
            print(f"MAE excluding those counties ({len(remaining)} left): "
                  f"{remaining[weather_error].mean():.2f} -> {remaining[corn_error].mean():.2f} bu/acre")
    display = [
        "county", TARGET, weather_prediction, corn_prediction,
        weather_error, corn_error, effect,
    ]
    for label, rows in [("Most worsened", largest_increases), ("Most improved", improved.tail(5).iloc[::-1])]:
        if not rows.empty:
            print(f"\n{label} (bu/acre)")
            print(rows[display].to_string(index=False, float_format=lambda value: f"{value:.2f}"))

    output_path = path.with_name(f"county_ndvi_effect_{year}.csv")
    results[[*columns, change, effect]].to_csv(output_path, index=False)
    print(f"\nCounty-level results: {output_path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--summary", action="store_true", help="Fit and compare the four original models")
    inputs.add_argument("--corn-ndvi", type=Path, help="CSV exported by export_historical_corn_ndvi.js")
    inputs.add_argument("--county-errors", type=Path, help="Existing predictions_corn_ndvi.csv to compare")
    parser.add_argument("--year", type=int, default=2023, help="Test year for --county-errors (default: 2023)")
    args = parser.parse_args()

    if not args.summary and args.corn_ndvi is None:
        path = args.county_errors or CORN_PREDICTIONS_PATH
        if not path.is_file():
            parser.error(f"Prediction CSV not found at {path}. "
                         "Run with --corn-ndvi and the Earth Engine CSV to generate it.")
        analyze_county_errors(path, args.year)
        return

    data = pd.read_csv(DATA_PATH, dtype={"county_fips": str})
    weather = pd.read_csv(WEATHER_PATH, dtype={"county_fips": str})
    data = data.merge(weather, on=["county_fips", "year"], how="left", validate="one_to_one")

    usable = data.dropna(subset=[TARGET, NDVI])
    if usable[list(WEATHER)].isna().any().any():
        raise ValueError("Missing weather data for county-years in the original analysis.")

    models = MODELS
    comparisons = (("baseline", "ndvi"), ("weather", "weather_ndvi"))
    output_path = OUTPUT_PATH
    if args.corn_ndvi is not None:
        data = merge_corn_ndvi(data, args.corn_ndvi)
        original_count = len(usable)
        usable = data.dropna(subset=[TARGET, NDVI, CORN_NDVI])
        models = (*models, ("weather_corn_ndvi", "+ Weather + Corn NDVI", (*WEATHER, CORN_NDVI)))
        comparisons = (*comparisons, ("weather", "weather_corn_ndvi"), ("weather_ndvi", "weather_corn_ndvi"))
        output_path = CORN_PREDICTIONS_PATH
        print(f"Rows excluded for missing historical corn NDVI: {original_count - len(usable)}")

    print(f"County-year rows: {len(data)} | usable: {len(usable)}")
    print("MAE in bushels per acre")
    print(f"{'Year':<8}{'Train':>7}{'Test':>7}" + "".join(f"{label:>24}" for _, label, _ in models))

    annual_predictions = []
    for year in TEST_YEARS:
        train = usable.loc[usable["year"] < year]
        test = usable.loc[usable["year"] == year].copy()
        if train.empty or test.empty:
            raise ValueError(f"Not enough complete rows to compare the models in {year}.")
        annual_maes = []
        for key, _, features in models:
            prediction = predict(train, test, features)
            errors = (test[TARGET] - prediction).abs()
            test[f"{key}_prediction"] = prediction
            test[f"{key}_absolute_error"] = errors
            annual_maes.append(errors.mean())
        print(f"{year:<8}{len(train):>7}{len(test):>7}" + "".join(f"{mae:>24.2f}" for mae in annual_maes))
        annual_predictions.append(test)

    predictions = pd.concat(annual_predictions, ignore_index=True)
    pooled = {key: predictions[f"{key}_absolute_error"].mean() for key, _, _ in models}
    print(f"{'Pooled':<8}{'':>7}{len(predictions):>7}" + "".join(f"{pooled[key]:>24.2f}" for key, _, _ in models))
    for without_ndvi, with_ndvi in comparisons:
        before, after = pooled[without_ndvi], pooled[with_ndvi]
        reduction = (before - after) / before * 100
        print(f"Relative MAE reduction ({without_ndvi} -> {with_ndvi}): {reduction:.2f}%")

    output_path.parent.mkdir(exist_ok=True)
    predictions.to_csv(output_path, index=False)
    print(f"Predictions and absolute errors: {output_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
