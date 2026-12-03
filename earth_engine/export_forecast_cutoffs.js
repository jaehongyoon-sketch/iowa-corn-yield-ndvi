var counties = ee.FeatureCollection('TIGER/2018/Counties')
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
