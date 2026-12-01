import os
import zipfile

import pytest
from osgeo import ogr

from conftest import envelope, gravar_vetor, ponto_utm, retangulo_wkt, srs_wkt_de
from cbers4a_recorte_mosaico.core.entrada import geometrias_do_arquivo, preparar_poligono

# ~2 km em Brasília, lon/lat
BRASILIA = retangulo_wkt(-47.80, -15.80, -47.78, -15.78)
LONGE = retangulo_wkt(-47.70, -15.70, -47.68, -15.68)


def deslocamento_m(wkt_a, wkt_b):
    (xa, ya), (xb, yb) = (ponto_utm(*envelope(w)[:2], 32723) for w in (wkt_a, wkt_b))
    return ((xa - xb) ** 2 + (ya - yb) ** 2) ** 0.5


def preparar_arquivo(caminho, camada=None, nome="teste"):
    return preparar_poligono(*geometrias_do_arquivo(caminho, camada), nome)


@pytest.mark.parametrize("epsg", [4618, 4225], ids=["SAD69", "Corrego Alegre"])
def test_datum_antigo_transforma_para_4326(tmp_path, epsg):
    shp = gravar_vetor(tmp_path / "antigo.shp", "ESRI Shapefile", {"antigo": [BRASILIA]}, srs_wkt_de(epsg))
    resultado = preparar_arquivo(shp)
    assert 10 < deslocamento_m(resultado.wkt, BRASILIA) < 200


def test_shapefile_sem_prj_gera_erro_claro(tmp_path):
    shp = gravar_vetor(tmp_path / "sem.shp", "ESRI Shapefile", {"sem": [BRASILIA]}, srs_wkt_de(4674))
    os.remove(tmp_path / "sem.prj")
    with pytest.raises(ValueError, match="não tem sistema de coordenadas"):
        preparar_arquivo(shp)


def test_graus_com_prj_utm_gera_erro_claro(tmp_path):
    # Caso real DF_Mun97_region.shp: coordenadas em graus, .prj SIRGAS 2000 / UTM 23S.
    shp = gravar_vetor(tmp_path / "df.shp", "ESRI Shapefile", {"df": [BRASILIA]}, srs_wkt_de(31983))
    with pytest.raises(ValueError, match="parecem estar em graus"):
        preparar_arquivo(shp)


@pytest.mark.parametrize("wkt", [retangulo_wkt(10, 45, 11, 46), retangulo_wkt(-31.0, -10.0, -30.9, -9.9)],
                         ids=["Europa", "leste da coleção"])
def test_fora_da_colecao_gera_erro_claro(wkt):
    # A coleção vai até -33,98 de longitude; -31 é oceano fora dela.
    with pytest.raises(ValueError, match="fora da área coberta pela coleção"):
        preparar_poligono([wkt], srs_wkt_de(4326), "fora")


def test_pais_vizinho_dentro_da_colecao_e_aceito():
    # A coleção cobre partes de países vizinhos (ex.: Assunção, Paraguai).
    assert preparar_poligono([retangulo_wkt(-57.6, -25.3, -57.5, -25.2)], srs_wkt_de(4326), "py").wkt


def kml_misto(tmp_path, nome_arquivo):
    poligono_z = ogr.CreateGeometryFromWkt(BRASILIA)
    poligono_z.Set3D(True)
    return gravar_vetor(
        tmp_path / nome_arquivo, "LIBKML",
        {"pasta1": [poligono_z.ExportToWkt(), "POINT (-47.79 -15.79)"],
         "pasta2": [LONGE, "LINESTRING (-47.8 -15.8, -47.7 -15.7)"]},
        srs_wkt_de(4326),
    )


def test_kml_com_z_pastas_e_geometrias_mistas(tmp_path):
    resultado = preparar_arquivo(kml_misto(tmp_path, "misto.kml"))
    geometria = ogr.CreateGeometryFromWkt(resultado.wkt)
    assert not geometria.Is3D()
    assert geometria.GetGeometryCount() == 2
    assert any("ignorad" in aviso for aviso in resultado.avisos)


def test_kmz_igual_ao_kml(tmp_path):
    kml = preparar_arquivo(kml_misto(tmp_path, "misto.kml"))
    kmz = preparar_arquivo(kml_misto(tmp_path, "misto.kmz"))
    assert zipfile.is_zipfile(tmp_path / "misto.kmz")
    assert ogr.CreateGeometryFromWkt(kmz.wkt).Equals(ogr.CreateGeometryFromWkt(kml.wkt))


def test_gpkg_usa_a_camada_escolhida(tmp_path):
    gpkg = gravar_vetor(tmp_path / "varias.gpkg", "GPKG", {"a": [BRASILIA], "b": [LONGE]}, srs_wkt_de(4326))
    resultado = preparar_arquivo(gpkg, "b")
    assert envelope(resultado.wkt) == pytest.approx(envelope(LONGE))


def test_geometria_invalida_corrigida_com_aviso():
    gravata = "POLYGON((-47.80 -15.80, -47.78 -15.78, -47.78 -15.80, -47.80 -15.78, -47.80 -15.80))"
    resultado = preparar_poligono([gravata], srs_wkt_de(4326), "gravata")
    assert ogr.CreateGeometryFromWkt(resultado.wkt).IsValid()
    assert any("corrigida" in aviso for aviso in resultado.avisos)


def test_sem_poligonos_gera_erro_claro():
    with pytest.raises(ValueError, match="não tem polígonos"):
        preparar_poligono(["POINT (-47.79 -15.79)"], srs_wkt_de(4326), "pontos")


def test_dissolve_varias_feicoes():
    vizinho = retangulo_wkt(-47.78, -15.80, -47.76, -15.78)
    resultado = preparar_poligono([BRASILIA, vizinho], srs_wkt_de(4326), "vizinhos")
    assert ogr.CreateGeometryFromWkt(resultado.wkt).GetGeometryName() == "POLYGON"
    assert envelope(resultado.wkt) == pytest.approx((-47.80, -15.80, -47.76, -15.78))


def test_utm_valido_transforma_para_4326():
    x, y = ponto_utm(-47.80, -15.80, 31983)
    resultado = preparar_poligono([retangulo_wkt(x, y, x + 2000, y + 2000)], srs_wkt_de(31983), "utm")
    assert envelope(resultado.wkt)[0] == pytest.approx(-47.80, abs=1e-6)


def test_multisurface_de_geopackage_e_aceito():
    # O QGIS entrega camadas GeoPackage do tipo MultiSurface assim, mesmo com polígonos retos.
    anel = "(-47.80 -15.80, -47.78 -15.80, -47.78 -15.78, -47.80 -15.78, -47.80 -15.80)"
    resultado = preparar_poligono([f"MultiSurface (Polygon ({anel}))"], srs_wkt_de(4326), "gpkg")
    assert envelope(resultado.wkt) == pytest.approx((-47.80, -15.80, -47.78, -15.78))


def test_curvepolygon_e_aceito_e_vira_linear():
    circulo = "CURVEPOLYGON(CIRCULARSTRING(-47.80 -15.79, -47.79 -15.80, -47.78 -15.79, -47.79 -15.78, -47.80 -15.79))"
    resultado = preparar_poligono([circulo], srs_wkt_de(4326), "curva")
    geometria = ogr.CreateGeometryFromWkt(resultado.wkt)
    assert geometria.GetGeometryName() in ("POLYGON", "MULTIPOLYGON")
    assert envelope(resultado.wkt) == pytest.approx((-47.80, -15.80, -47.78, -15.78), abs=1e-4)


def test_falha_ao_converter_o_src_gera_mensagem_de_src():
    # x = 50 000 km está fora do domínio do UTM 23S: o PROJ não converte.
    fora = retangulo_wkt(5e7, 1e6, 5.0001e7, 1.0001e6)
    with pytest.raises(ValueError, match="Não foi possível converter o polígono"):
        preparar_poligono([fora], srs_wkt_de(32723), "utm")
