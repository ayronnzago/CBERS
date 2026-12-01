def test_gdal_do_qgis():
    from osgeo import gdal

    assert gdal.__version__.startswith("3.9")


def test_numpy_disponivel():
    import numpy

    assert numpy.__version__.startswith("1.26")
