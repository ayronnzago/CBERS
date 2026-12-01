"""Testes contra o INPE de verdade (lentos, dependem da rede): bash tests/rodar.sh -m rede"""

import datetime
import re
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

import pytest
from osgeo import gdal

from cbers4a_recorte_mosaico.core.area_imagem import area_com_imagem
from cbers4a_recorte_mosaico.core.estimativa import volume_bytes
from cbers4a_recorte_mosaico.core.gdal_ambiente import ambiente_gdal, caminho_vsicurl
from cbers4a_recorte_mosaico.core.geometria import bbox, cobertura_real, filtrar_que_intersectam
from cbers4a_recorte_mosaico.core.mosaico import recortar_mosaicar
from cbers4a_recorte_mosaico.core.nuvem import buscar_nuvens
from cbers4a_recorte_mosaico.core.selecao import avaliar, selecionar
from cbers4a_recorte_mosaico.core.stac import buscar_cenas

pytestmark = pytest.mark.rede

ID_206_133 = "CBERS4A_WPM_PCA_RGB321_20260924_206_133"
URL_206_133 = caminho_vsicurl(
    "https://data.inpe.br/bdc/data/CB4A-WPM-PCA-FUSED/v001/206/133/2026/9/"
    "CBERS4A_WPM_PCA_RGB321_20260924_206_133.tif"
)
CABECALHO = 64 * 1024
FAIXA = re.compile(r"Downloading (\d+)-(\d+)")


def baixar(url):
    with urllib.request.urlopen(url, timeout=60) as resposta:
        return resposta.read()


@contextmanager
def trafego():
    """Conta as requisições e os bytes que o /vsicurl/ baixa dentro do bloco."""
    registro = {"bytes": 0, "mensagens": []}

    def handler(_classe, _codigo, mensagem):
        registro["mensagens"].append(mensagem)
        faixa = FAIXA.search(mensagem or "")
        if faixa:
            registro["bytes"] += int(faixa.group(2)) - int(faixa.group(1)) + 1

    gdal.VSICurlClearCache()
    gdal.SetConfigOption("CPL_DEBUG", "ON")
    gdal.PushErrorHandler(handler)
    try:
        yield registro
    finally:
        gdal.PopErrorHandler()
        gdal.SetConfigOption("CPL_DEBUG", None)


def auxiliares(registro):
    """Sondagens a arquivos vizinhos da cena (.aux.xml, .ovr, .msk, ...)."""
    return [m for m in registro["mensagens"] if "GetFileSize" in m and ".tif)" not in m]


def poligono_da_cena(poligono_de_pixels, col):
    with ambiente_gdal():
        return poligono_de_pixels(URL_206_133, col, 20000, col + 2500, 22500)


def test_busca_real_encontra_cena_206_133():
    cenas = buscar_cenas((-47.95, -15.85, -47.9, -15.8), datetime.date(2026, 9, 1),
                         datetime.date(2026, 9, 30), baixar)
    assert ID_206_133 in [c.id for c in cenas]


@pytest.mark.parametrize("resolucao, coluna", [(8, 10000), (4, 15000)])
def test_recorte_baixa_proximo_da_estimativa(poligono_de_pixels, tmp_path, resolucao, coluna):
    poligono = poligono_da_cena(poligono_de_pixels, coluna)
    with ambiente_gdal():
        estimado = volume_bytes(URL_206_133, poligono, resolucao)
    with trafego() as registro:
        recortar_mosaicar([URL_206_133], poligono, 32723, resolucao, str(tmp_path / "s.tif"))
    print(f"{resolucao} m: estimado {estimado / 1024**2:.1f} MB, baixado {registro['bytes'] / 1024**2:.1f} MB")
    assert registro["bytes"] <= 1.5 * estimado + CABECALHO


def test_opcoes_por_thread_valem_no_warp(poligono_de_pixels, tmp_path):
    poligono = poligono_da_cena(poligono_de_pixels, 30000)
    # Controle: sem EMPTY_DIR, listar os arquivos da cena sonda dezenas de auxiliares.
    with trafego() as controle:
        gdal.Open(URL_206_133).GetFileList()
    assert len(auxiliares(controle)) > 10

    with trafego() as registro:
        recortar_mosaicar([URL_206_133], poligono, 32723, 8, str(tmp_path / "s.tif"))
    assert auxiliares(registro) == []


def test_proxy_por_thread_vale_no_warp(poligono_de_pixels, tmp_path):
    # Se as opções por thread não chegassem ao Warp, o proxy inválido seria ignorado.
    poligono = poligono_da_cena(poligono_de_pixels, 35000)
    gdal.VSICurlClearCache()
    with ambiente_gdal(proxy="127.0.0.1:9"):
        with pytest.raises(RuntimeError, match="INPE"):
            recortar_mosaicar([URL_206_133], poligono, 32723, 8, str(tmp_path / "s.tif"))


def test_area_real_df_206_133():
    df = (Path(__file__).parent / "fixtures" / "df.wkt").read_text(encoding="utf-8").strip()
    inicio = time.time()
    with trafego() as registro:
        area = area_com_imagem(URL_206_133, df)
    segundos = time.time() - inicio
    fracao = cobertura_real(area, df)
    print(f"DF 206/133: {segundos:.1f} s, {registro['bytes'] / 1024:.0f} KB, cobertura {fracao:.1%}")
    assert segundos < 15
    assert 0.5 < fracao < 1.0


BBOX_DF = (-48.29, -16.06, -47.3, -15.49)


def test_dgi_real_tem_nuvem_da_206_133():
    nuvens, _ = buscar_nuvens(BBOX_DF, datetime.date(2026, 9, 1), datetime.date(2026, 9, 30), baixar)
    assert nuvens[("2026-09-24", 206, 133)] == 0.0


def test_nuvem_em_degraus_de_10():
    nuvens, aviso = buscar_nuvens(BBOX_DF, datetime.date(2025, 12, 1), datetime.date(2026, 12, 1), baixar)
    print(f"DGI DF: {len(nuvens)} cenas, valores {sorted(set(nuvens.values()))}")
    assert nuvens and all(valor % 10 == 0 for valor in nuvens.values())
    assert aviso is None


def test_selecao_real_df_set_out_2026():
    df = (Path(__file__).parent / "fixtures" / "df.wkt").read_text(encoding="utf-8").strip()
    inicio, fim = datetime.date(2026, 9, 1), datetime.date(2026, 10, 31)
    cenas = filtrar_que_intersectam(buscar_cenas(bbox(df), inicio, fim, baixar), df)
    nuvens, _ = buscar_nuvens(bbox(df), inicio, fim, baixar)
    comeco = time.time()
    candidatas = avaliar(cenas, nuvens, df, lambda c: area_com_imagem(caminho_vsicurl(c.url_imagem), df))
    selecao = selecionar(candidatas, df)
    print(f"DF set-out/2026: {len(cenas)} cenas, áreas em {time.time() - comeco:.0f} s; escolhidas "
          + ", ".join(f"{c.cena.data} {c.cena.orbita_ponto} ({c.cobertura:.0%})" for c in selecao.escolhidas)
          + f"; descoberta {selecao.descoberta:.2%}")
    assert selecao.escolhidas
    assert selecao.descoberta < 0.05
