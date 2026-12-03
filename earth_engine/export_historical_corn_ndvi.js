var counties = ee.FeatureCollection('TIGER/2018/Counties')
  .filter(ee.Filter.eq('STATEFP', '19'));
var modis = ee.ImageCollection('MODIS/061/MOD13Q1');
var cropland = ee.ImageCollection('USDA/NASS/CDL').select('cropland');
var cornClass = 1;
var minCornFraction = 0.5;
var scale = 250;

var annualTables = ee.List.sequence(2016, 2024).map(function (year) {
  year = ee.Number(year);
  var cutoff = ee.Date.fromYMD(year, 8, 1);
  var scenes = modis.filterDate(
    ee.Date.fromYMD(year, 6, 1), cutoff.advance(-15, 'day')
  );
  var modisProjection = ee.Image(scenes.first()).select('NDVI').projection();
  var summerNdvi = scenes.map(function (image) {
    var goodQuality = image.select('SummaryQA').eq(0);
    return image.select('NDVI').updateMask(goodQuality).multiply(0.0001);
  }).mean();

  // Use only the two crop maps from before the prediction year.
  var cropHistory = cropland.filterDate(
    ee.Date.fromYMD(year.subtract(2), 1, 1), ee.Date.fromYMD(year, 1, 1)
  );
  var cropProjection = ee.Image(cropHistory.first()).select('cropland').projection();
  var cornFootprint = cropHistory.map(function (image) {
    return image.eq(cornClass);
  }).max().setDefaultProjection(cropProjection);

  // Convert the finer crop map into a fraction for each coarser NDVI pixel.
  var cornFraction = cornFootprint.reduceResolution({
    reducer: ee.Reducer.mean(),
    maxPixels: 512
  }).reproject({crs: modisProjection, scale: scale});

  var cropNdvi = summerNdvi.updateMask(cornFraction.gte(minCornFraction))
    .rename('historical_corn_ndvi_jun_jul');
  return cropNdvi.reduceRegions({
    collection: counties,
    reducer: ee.Reducer.mean().setOutputs(['historical_corn_ndvi_jun_jul']),
    crs: modisProjection,
    scale: scale,
    tileScale: 4
  }).map(function (county) {
    return ee.Feature(null, {
      county_fips: county.get('GEOID'),
      year: year,
      historical_corn_ndvi_jun_jul: county.get('historical_corn_ndvi_jun_jul')
    });
  });
});

Export.table.toDrive({
  collection: ee.FeatureCollection(annualTables).flatten(),
  description: 'iowa_historical_corn_ndvi_2016_2024',
  fileFormat: 'CSV',
  selectors: ['county_fips', 'year', 'historical_corn_ndvi_jun_jul']
});
