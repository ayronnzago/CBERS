"""Área real com imagem de uma cena (pixel != 0), lida de um overview pequeno.

A geometria do item STAC é um retângulo; a imagem válida é inclinada dentro dele. Esta área
serve para a seleção automática, a % de cobertura e o descarte de cenas sem dados.
"""

import numpy as np
from osgeo import gdal, ogr, osr

from .estimativa import envelope_na_cena
from .gdal_ambiente import ambiente_gdal

# Overview usado: o mais grosso com pixel <= 128 m (nível 5 nas cenas do INPE, ~128,03 m).
PIXEL_ALVO_M = 128
FOLGA_PIXEL = 1.01


def _nivel_e_pixel(ds: gdal.Dataset) -> tuple[int | str, float]:
    banda = ds.GetRasterBand(1)
    pixel_cheio = ds.GetGeoTransform()[1]
    escolhido = ("NONE", pixel_cheio)
    for nivel in range(banda.GetOverviewCount()):
        pixel = pixel_cheio * ds.RasterXSize / banda.GetOverview(nivel).XSize
        if pixel <= PIXEL_ALVO_M * FOLGA_PIXEL:
            escolhido = (nivel, pixel)
    return escolhido


def _vetorizar(mascara: np.ndarray, geotransform, srs: osr.SpatialReference) -> ogr.Geometry | None:
    raster = gdal.GetDriverByName("MEM").Create("", mascara.shape[1], mascara.shape[0], 1, gdal.GDT_Byte)
    raster.SetGeoTransform(geotransform)
    banda = raster.GetRasterBand(1)
    banda.WriteArray(mascara)
    vetor = ogr.GetDriverByName("Memory").CreateDataSource("")
    camada = vetor.CreateLayer("area", srs, ogr.wkbPolygon)
    # A própria máscara como máscara: só os pixels com imagem viram polígonos.
    gdal.Polygonize(banda, banda, camada, -1)
    juntos = ogr.Geometry(ogr.wkbMultiPolygon)
    for feicao in camada:
        juntos.AddGeometry(feicao.GetGeometryRef())
    return juntos.UnionCascaded() if juntos.GetGeometryCount() else None


def area_com_imagem(caminho: str, poligono_wkt: str) -> str:
    """WKT (EPSG:4326, lon/lat) da área com imagem dentro do envelope do polígono; "" se não há."""
    try:
        with ambiente_gdal():
            ds = gdal.Open(caminho)
            nivel, pixel = _nivel_e_pixel(ds)
            min_x, max_x, min_y, max_y = envelope_na_cena(ds, poligono_wkt)
            recorte = gdal.Warp(
                "", ds, format="MEM", overviewLevel=nivel, xRes=pixel, yRes=pixel,
                outputBounds=(min_x - pixel, min_y - pixel, max_x + pixel, max_y + pixel),
                srcNodata=0, dstNodata=0, resampleAlg="near",
            )
            mascara = recorte.ReadAsArray().any(axis=0).astype(np.uint8)
            srs = ds.GetSpatialRef().Clone()
            srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
            area = _vetorizar(mascara, recorte.GetGeoTransform(), srs)
            if area is None:
                return ""
            wgs84 = osr.SpatialReference()
            wgs84.ImportFromEPSG(4326)
            wgs84.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
            area.Transform(osr.CoordinateTransformation(srs, wgs84))
            return area.ExportToWkt()
    except RuntimeError as erro:
        raise RuntimeError(f"Não foi possível ler a área com imagem da cena: {erro}") from erro
