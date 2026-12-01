import pytest
from osgeo import gdal, ogr, osr

from cbers_testes.core.gdal_ambiente import OPCOES_VSICURL, ambiente_gdal, caminho_vsicurl


def estado():
    opcoes = {k: gdal.GetConfigOption(k) for k in [*OPCOES_VSICURL, "GDAL_HTTP_PROXY"]}
    excecoes = (gdal.GetUseExceptions(), ogr.GetUseExceptions(), osr.GetUseExceptions())
    return opcoes, excecoes


def test_ambiente_aplica_opcoes_e_excecoes():
    with ambiente_gdal():
        assert gdal.GetConfigOption("GDAL_DISABLE_READDIR_ON_OPEN") == "EMPTY_DIR"
        assert gdal.GetConfigOption("GTIFF_SRS_SOURCE") == "EPSG"
        assert gdal.GetUseExceptions() == 1


def test_ambiente_restaura_opcoes_e_excecoes():
    gdal.SetConfigOption("GDAL_HTTP_MAX_RETRY", "7")
    try:
        antes = estado()
        with pytest.raises(RuntimeError):
            with ambiente_gdal(proxy="host:8080"):
                raise RuntimeError("falha no meio")
        assert estado() == antes
    finally:
        gdal.SetConfigOption("GDAL_HTTP_MAX_RETRY", None)


def test_ambiente_aplica_proxy():
    with ambiente_gdal(proxy="host:8080", proxy_usuario_senha="u:s"):
        assert gdal.GetConfigOption("GDAL_HTTP_PROXY") == "host:8080"
        assert gdal.GetConfigOption("GDAL_HTTP_PROXYUSERPWD") == "u:s"
    assert gdal.GetConfigOption("GDAL_HTTP_PROXY") is None


def test_caminho_vsicurl():
    assert caminho_vsicurl("https://x/a.tif") == "/vsicurl/https://x/a.tif"
    assert caminho_vsicurl("C:/dados/a.tif") == "C:/dados/a.tif"
