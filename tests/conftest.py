from osgeo import gdal, ogr, osr

# Mesmo estado padrão do QGIS (exceções desligadas); evita o FutureWarning do GDAL 3.9.
for modulo in (gdal, ogr, osr):
    modulo.DontUseExceptions()
