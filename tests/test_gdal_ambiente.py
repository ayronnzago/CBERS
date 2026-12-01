import threading

import pytest
from osgeo import gdal, ogr, osr

from cbers4a_recorte_mosaico.core.gdal_ambiente import OPCOES_VSICURL, ambiente_gdal, caminho_vsicurl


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


def test_excecoes_ficam_na_thread_e_nao_vazam_entre_tarefas_sobrepostas():
    # Duas tarefas do QGIS sobrepostas: A entra, B entra, A sai, B usa o GDAL, B sai.
    a_dentro, b_dentro, a_saiu = threading.Event(), threading.Event(), threading.Event()
    visto = {}
    estado_principal = [None]

    def tarefa_a():
        with ambiente_gdal():
            a_dentro.set()
            b_dentro.wait(5)
        a_saiu.set()

    def tarefa_b():
        a_dentro.wait(5)
        with ambiente_gdal():
            b_dentro.set()
            a_saiu.wait(5)
            visto["b_depois_que_a_saiu"] = gdal.GetUseExceptions()
            visto["principal_durante"] = estado_principal[0]

    antes = (gdal.GetUseExceptions(), ogr.GetUseExceptions(), osr.GetUseExceptions())
    threads = [threading.Thread(target=tarefa_a), threading.Thread(target=tarefa_b)]
    for t in threads:
        t.start()
    a_dentro.wait(5)
    estado_principal[0] = gdal.GetUseExceptions()
    for t in threads:
        t.join(10)
    assert visto["b_depois_que_a_saiu"] == 1  # B continua com exceções até sair
    assert estado_principal[0] == antes[0]    # a linha principal (QGIS) não é afetada
    assert (gdal.GetUseExceptions(), ogr.GetUseExceptions(), osr.GetUseExceptions()) == antes


def test_excecao_capturada_dentro_do_bloco_nao_vaza_na_saida():
    with ambiente_gdal():
        try:
            gdal.Open("C:/nao/existe.tif")
        except RuntimeError:
            pass
    assert gdal.GetUseExceptions() == 0
