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
              valor=10, valores_overview=(200, 250), dados=None, ruido=False,
              niveis_overview=(2, 4)):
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
        ds.BuildOverviews("NEAREST", list(niveis_overview))
        # valores_overview=None mantém as overviews calculadas a partir dos dados.
        for i in range(1, 4):
            for nivel, valor_ov in enumerate(valores_overview or ()):
                ds.GetRasterBand(i).GetOverview(nivel).Fill(valor_ov)
        ds = None
        return caminho

    return criar


def _srs(epsg):
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(epsg)
    srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return srs


def wkt_para_4326(wkt, epsg):
    """Converte um WKT em coordenadas do EPSG dado para EPSG:4326 (lon/lat)."""
    geom = ogr.CreateGeometryFromWkt(wkt)
    geom.Transform(osr.CoordinateTransformation(_srs(epsg), _srs(4326)))
    return geom.ExportToWkt()


def ponto_utm(lon, lat, epsg):
    """Coordenadas UTM (x, y) de um ponto lon/lat."""
    x, y, _ = osr.CoordinateTransformation(_srs(4326), _srs(epsg)).TransformPoint(lon, lat)
    return x, y


def retangulo_wkt(xa, ya, xb, yb):
    return f"POLYGON(({xa} {ya}, {xb} {ya}, {xb} {yb}, {xa} {yb}, {xa} {ya}))"


@pytest.fixture
def poligono_de_pixels():
    """WKT em EPSG:4326 (lon/lat) do retângulo de pixels [col0, col1) x [lin0, lin1) da cena."""

    def criar(caminho, col0, lin0, col1, lin1):
        ds = gdal.Open(caminho)
        x0, dx, _, y0, _, dy = ds.GetGeoTransform()
        epsg = int(ds.GetSpatialRef().GetAuthorityCode(None))
        wkt = retangulo_wkt(x0 + col0 * dx, y0 + lin0 * dy, x0 + col1 * dx, y0 + lin1 * dy)
        return wkt_para_4326(wkt, epsg)

    return criar


def gravar_vetor(caminho, driver, camadas, srs_wkt=None):
    """Grava um arquivo vetorial de teste. camadas: {nome: [wkt, ...]} (WKT nas coordenadas do SRC)."""
    ds = ogr.GetDriverByName(driver).CreateDataSource(str(caminho))
    srs = None
    if srs_wkt:
        srs = osr.SpatialReference()
        srs.ImportFromWkt(srs_wkt)
        srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    for nome, wkts in camadas.items():
        camada = ds.CreateLayer(nome, srs, ogr.wkbUnknown)
        for wkt in wkts:
            feicao = ogr.Feature(camada.GetLayerDefn())
            feicao.SetGeometry(ogr.CreateGeometryFromWkt(wkt))
            camada.CreateFeature(feicao)
    ds = None
    return str(caminho)


def srs_wkt_de(epsg):
    return _srs(epsg).ExportToWkt()


def envelope(wkt):
    """(min_x, min_y, max_x, max_y) de um WKT."""
    x0, x1, y0, y1 = ogr.CreateGeometryFromWkt(wkt).GetEnvelope()
    return x0, y0, x1, y1


@pytest.fixture(scope="session")
def qgis_app():
    """QGIS sem interface, para testar a leitura de camadas como o plugin faz."""
    from qgis.core import QgsApplication

    app = QgsApplication([], False)
    app.initQgis()
    return app
