import os

import pytest
from osgeo import ogr

from conftest import envelope, gravar_vetor, retangulo_wkt, srs_wkt_de

BRASILIA = retangulo_wkt(-47.80, -15.80, -47.78, -15.78)
LONGE = retangulo_wkt(-47.70, -15.70, -47.68, -15.68)


@pytest.fixture
def ler(qgis_app):
    from qgis.core import QgsVectorLayer
    from cbers4a_recorte_mosaico.processamento.entrada_qgis import caminho_kml, poligono_da_fonte

    def abrir(uri):
        camada = QgsVectorLayer(uri, "teste", "ogr")
        assert camada.isValid(), uri
        return poligono_da_fonte(camada, camada.name(), caminho_kml(camada))

    return abrir


def test_qgis_shapefile_sem_prj_gera_erro_claro(tmp_path, ler):
    shp = gravar_vetor(tmp_path / "sem.shp", "ESRI Shapefile", {"sem": [BRASILIA]}, srs_wkt_de(4674))
    os.remove(tmp_path / "sem.prj")
    with pytest.raises(ValueError, match="não tem sistema de coordenadas"):
        ler(shp)


def test_qgis_graus_com_prj_utm_gera_erro_claro(tmp_path, ler):
    shp = gravar_vetor(tmp_path / "df.shp", "ESRI Shapefile", {"df": [BRASILIA]}, srs_wkt_de(31983))
    with pytest.raises(ValueError, match="parecem estar em graus"):
        ler(shp)


def test_qgis_sad69(tmp_path, ler):
    shp = gravar_vetor(tmp_path / "sad.shp", "ESRI Shapefile", {"sad": [BRASILIA]}, srs_wkt_de(4618))
    resultado = envelope(ler(shp).wkt)
    assert resultado != pytest.approx(envelope(BRASILIA), abs=1e-5)
    assert resultado == pytest.approx(envelope(BRASILIA), abs=0.003)


def test_qgis_kmz_usa_todas_as_pastas(tmp_path, ler):
    poligono_z = ogr.CreateGeometryFromWkt(BRASILIA)
    poligono_z.Set3D(True)
    kmz = gravar_vetor(tmp_path / "pastas.kmz", "LIBKML",
                       {"pasta1": [poligono_z.ExportToWkt(), "POINT (-47.79 -15.79)"], "pasta2": [LONGE]},
                       srs_wkt_de(4326))
    resultado = ler(kmz)  # o QGIS abre só a primeira pasta; o plugin lê o arquivo todo
    assert ogr.CreateGeometryFromWkt(resultado.wkt).GetGeometryCount() == 2


def test_qgis_gpkg_usa_a_camada_escolhida(tmp_path, ler):
    gpkg = gravar_vetor(tmp_path / "varias.gpkg", "GPKG", {"a": [BRASILIA], "b": [LONGE]}, srs_wkt_de(4326))
    assert envelope(ler(f"{gpkg}|layername=b").wkt) == pytest.approx(envelope(LONGE))


def test_qgis_so_feicoes_selecionadas(tmp_path, qgis_app):
    from qgis.core import QgsVectorLayer, QgsVectorLayerSelectedFeatureSource
    from cbers4a_recorte_mosaico.processamento.entrada_qgis import poligono_da_fonte

    gpkg = gravar_vetor(tmp_path / "duas.gpkg", "GPKG", {"duas": [BRASILIA, LONGE]}, srs_wkt_de(4326))
    camada = QgsVectorLayer(gpkg, "duas", "ogr")
    # allFeatureIds() não tem ordem garantida: escolher a feição pela posição.
    longe = [f.id() for f in camada.getFeatures() if f.geometry().boundingBox().xMinimum() > -47.75]
    camada.selectByIds(longe)
    resultado = poligono_da_fonte(QgsVectorLayerSelectedFeatureSource(camada), "duas", None)
    assert envelope(resultado.wkt) == pytest.approx(envelope(LONGE))
