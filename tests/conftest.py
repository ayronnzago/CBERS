import numpy as np
import pytest
from osgeo import gdal, ogr, osr

# Mesmo estado padrão do QGIS (exceções desligadas); evita o FutureWarning do GDAL 3.9.
for modulo in (gdal, ogr, osr):
    modulo.DontUseExceptions()

ORIGEM_206_133 = (149482.0, 8298876.0)


@pytest.fixture
def cena_sintetica(tmp_path):
    """Fábrica de GeoTIFFs no formato das cenas do INPE (COG-like, 3 bandas Byte, nodata 0).

    As overviews (fator 2 e 4) recebem valores próprios para os testes saberem de qual
    nível o GDAL leu.
    """

    def criar(nome="cena.tif", epsg=32723, origem=ORIGEM_206_133, tamanho=2048,
              valor=10, valores_overview=(200, 250), dados=None, ruido=False):
        caminho = str(tmp_path / nome)
        ds = gdal.GetDriverByName("GTiff").Create(
            caminho, tamanho, tamanho, 3, gdal.GDT_Byte,
            ["TILED=YES", "BLOCKXSIZE=512", "BLOCKYSIZE=512", "COMPRESS=DEFLATE",
             "INTERLEAVE=PIXEL"],
        )
        ds.SetGeoTransform((origem[0], 2.0, 0.0, origem[1], 0.0, -2.0))
        srs = osr.SpatialReference()
        srs.ImportFromEPSG(epsg)
        ds.SetSpatialRef(srs)
        if dados is None:
            if ruido:
                dados = np.random.default_rng(0).integers(1, 256, (tamanho, tamanho), dtype=np.uint8)
            else:
                dados = np.full((tamanho, tamanho), valor, dtype=np.uint8)
        for i in range(1, 4):
            banda = ds.GetRasterBand(i)
            banda.SetNoDataValue(0)
            banda.WriteArray(dados)
        ds.BuildOverviews("NEAREST", [2, 4])
        for i in range(1, 4):
            for nivel, valor_ov in enumerate(valores_overview):
                ds.GetRasterBand(i).GetOverview(nivel).Fill(valor_ov)
        ds = None
        return caminho

    return criar


@pytest.fixture
def poligono_de_pixels():
    """WKT em EPSG:4326 (lon/lat) do retângulo de pixels [col0, col1) x [lin0, lin1) da cena."""

    def criar(caminho, col0, lin0, col1, lin1):
        ds = gdal.Open(caminho)
        x0, dx, _, y0, _, dy = ds.GetGeoTransform()
        origem = ds.GetSpatialRef().Clone()
        origem.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        destino = osr.SpatialReference()
        destino.ImportFromEPSG(4326)
        destino.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        xa, xb = x0 + col0 * dx, x0 + col1 * dx
        ya, yb = y0 + lin0 * dy, y0 + lin1 * dy
        geom = ogr.CreateGeometryFromWkt(
            f"POLYGON(({xa} {ya}, {xb} {ya}, {xb} {yb}, {xa} {yb}, {xa} {ya}))"
        )
        geom.Transform(osr.CoordinateTransformation(origem, destino))
        return geom.ExportToWkt()

    return criar
