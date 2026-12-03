var counties = ee.FeatureCollection('TIGER/2018/Counties')
  .filter(ee.Filter.eq('STATEFP', '19'));
var modis = ee.ImageCollection('MODIS/061/MOD13Q1');

var annualTables = ee.List.sequence(2016, 2024).map(function (year) {
  year = ee.Number(year);
  var cutoff = ee.Date.fromYMD(year, 8, 1);
  // filterDate excludes the end date. Only keep full 16-day windows through July 31.
  var scenes = modis.filterDate(
    ee.Date.fromYMD(year, 6, 1), cutoff.advance(-15, 'day')
  );
  var meanNdvi = scenes.map(function (image) {
    var goodQuality = image.select('SummaryQA').eq(0);
    return image.select('NDVI').updateMask(goodQuality).multiply(0.0001);
  }).mean().rename('ndvi_jun_jul');

  var projection = ee.Image(scenes.first()).select('NDVI').projection();
  return meanNdvi.reduceRegions({
    collection: counties,
    reducer: ee.Reducer.mean().setOutputs(['ndvi_jun_jul']),
    crs: projection,
    scale: 250
  }).map(function (county) {
    return ee.Feature(null, {
      county_fips: county.get('GEOID'),
      year: year,
      ndvi_jun_jul: county.get('ndvi_jun_jul')
    });
  });
});

Export.table.toDrive({
  collection: ee.FeatureCollection(annualTables).flatten(),
  description: 'iowa_ndvi_2016_2024',
  fileFormat: 'CSV',
  selectors: ['county_fips', 'year', 'ndvi_jun_jul']
});
