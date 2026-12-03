# Iowa Corn Yield Forecasting with Satellite NDVI

**When does satellite vegetation data improve an Iowa county's corn yield forecast beyond temperature and rainfall?** In this retrospective evaluation, adding corn-area NDVI lowered June 30 mean absolute error (MAE) in all four test years. On the separate 2025 holdout, June 30 MAE fell from **13.13 to 7.79 bushels per acre**, a **40.7% reduction** across 79 counties. July 31 results varied by year.

## How the project developed

### 1. Start with a historical baseline

I began by joining USDA county corn yields with satellite vegetation measurements in Python. The first model learned a separate intercept for each county and a shared linear trend across years. I evaluated 2022, 2023, and 2024 in order, fitting each year’s model using only earlier years. This gave me a simple reference for judging whether satellite data added information.

### 2. Compare satellite NDVI with weather

I first added a county-wide June–July average of the Normalized Difference Vegetation Index (NDVI), a satellite measure of vegetation greenness. It took pooled MAE from **16.11 to 15.51** across 257 county-years. The weather model, using June–July temperature and precipitation, reached **13.77**. Adding county-wide NDVI to that model raised MAE to **14.38**. That result changed the question I wanted to answer. The useful comparison was whether satellite data could improve a model that already had weather information.

### 3. Focus on corn areas and inspect individual errors

County-wide NDVI averages include vegetation outside corn fields. In Earth Engine, I built a mask from the previous two annual Cropland Data Layer maps to measure greenness in areas with a recent history of corn planting. At the July-end summer-average stage, using this feature with weather produced a pooled MAE of **14.65** compared with **13.77** for weather alone. The mask identifies historical corn areas and may include fields rotated to another crop.

I then compared absolute errors on the same county-years. In 2023, errors grew in 61 of 87 counties. Removing the five largest increases still left MAE rising from **13.30 to 15.58**. I also checked the direction of the errors. The 2023 mean signed error increased from **+5.43 to +12.08** after adding corn-area NDVI. Positive signed error means the model predicted too high on average. These checks led me to test whether NDVI might be more useful earlier in the season.

### 4. Compare forecast dates

I recreated the features as of June 30 and July 31, using the same gridMET weather source and MODIS quality filter at both dates. Weather was summarized from June 1 through each cutoff. MODIS composites were included when their full observation windows fell within that interval. I fit a weather model and a weather-plus-corn-NDVI model at each cutoff and evaluated all four on the same county-years.

| Evaluation | Cutoff | Samples | Weather MAE | Weather + corn NDVI MAE | Effect of adding NDVI |
| --- | --- | ---: | ---: | ---: | --- |
| 2022–2024 pooled | June 30 | 257 | 16.43 | **14.25** | 13.3% lower MAE |
| 2022–2024 pooled | July 31 | 257 | **14.47** | 14.86 | 2.7% higher MAE |
| 2025 holdout | June 30 | 79 | 13.13 | **7.79** | 40.7% lower MAE |
| 2025 holdout | July 31 | 79 | 16.90 | **13.22** | 21.8% lower MAE |

MAE is the mean of the county-level absolute errors in bushels per acre. The 2022–2024 pooled result gives each county-year equal weight. The earlier summer-average experiment used NOAA nClimDiv weather, so its MAEs and the gridMET timing MAEs come from separate experiments.

### 5. Check the finding on 2025

I kept 2025 separate and trained the cutoff models on 2016–2024 records. At the June cutoff, NDVI reduced absolute error in **65 of 79** counties. The July result also improved in 2025. Across the four evaluated years, June MAE improved in all four and July MAE improved in two. The observed benefit was more consistent at the earlier cutoff.

![2025 holdout comparison for June 30 and July 31](outputs/forecast_cutoff_mae_2025.png)

See the [2022–2024 cutoff chart](outputs/forecast_cutoff_mae.png), [signed-error scatter plot](outputs/county_signed_error_scatter.png), and [2025 county predictions](outputs/forecast_cutoff_predictions_2025.csv).

## Reproduce the results

The inputs are included, so the Python analysis can run without signing in to Earth Engine. From the project folder, use Python 3.9 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

python analyze.py --summary
python analyze.py --corn-ndvi data/iowa_historical_corn_ndvi_2016_2024.csv
python analyze.py --year 2023
python analyze.py --year 2024
python ndvi_followup.py
python plot_forecast_cutoffs.py
```

- [`analyze.py`](analyze.py) fits the original models and reports county-level predictions and absolute errors.
- [`ndvi_followup.py`](ndvi_followup.py) compares signed errors and evaluates the June and July cutoffs.
- [`plot_forecast_cutoffs.py`](plot_forecast_cutoffs.py) builds the MAE charts from the generated tables.
- [`earth_engine/`](earth_engine/) contains the scripts that regenerate the satellite and cutoff features.
- [`data/`](data/) contains the model inputs. [`outputs/`](outputs/) contains the generated tables and figures.

To regenerate features, paste the applicable JavaScript file into the [Earth Engine Code Editor](https://code.earthengine.google.com/), start its export in **Tasks**, and place the resulting CSV in `data/`.

## Scope and limitations

The evaluation covers published yields for Iowa counties in four test years. Missing yield records reduce the evaluated county count. The cutoff experiments use observations dated through each cutoff. Original publication timestamps and first-release versions were not verified, so these figures describe retrospective forecast performance. The 2025 result is one held-out year, and the size of the improvement can vary by year and region.

## Data sources

- [USDA NASS Iowa county yields, compiled by Iowa State University Extension](https://www.extension.iastate.edu/agdm/crops/pdf/a1-12.pdf)
- [NASA MODIS MOD13Q1 Version 6.1 vegetation indices](https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MOD13Q1)
- [USDA NASS Cropland Data Layer](https://developers.google.com/earth-engine/datasets/catalog/USDA_NASS_CDL)
- [gridMET daily meteorological data](https://developers.google.com/earth-engine/datasets/catalog/IDAHO_EPSCOR_GRIDMET)
- [NOAA NCEI nClimDiv county weather data](https://www.ncei.noaa.gov/monitoring-content/data/us/climdiv/monthly/current/)
- [U.S. Census TIGER county boundaries](https://developers.google.com/earth-engine/datasets/catalog/TIGER_2018_Counties)
