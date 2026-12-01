import pytest
from osgeo import gdal

from cbers4a_recorte_mosaico.core.estimativa import (
    epsg_da_cena,
    formatar_tempo,
    formatar_volume,
    precisa_confirmar,
    segundos,
    tempo_restante,
    volume_bytes,
)

# Pixels 600..1400 da cena de 2048 px: blocos 1 e 2 em cada eixo, longe das bordas de bloco.
JANELA = (600, 600, 1400, 1400)


def soma_blocos(caminho, nivel, blocos):
    ds = gdal.Open(caminho)  # manter vivo: a banda não segura o dataset
    banda = ds.GetRasterBand(1)
    if nivel is not None:
        banda = banda.GetOverview(nivel)
    return sum(int(banda.GetMetadataItem(f"BLOCK_SIZE_{x}_{y}", "TIFF")) for x, y in blocos)


def test_epsg_da_cena(cena_sintetica):
    assert epsg_da_cena(cena_sintetica()) == 32723


def test_volume_soma_blocos_tocados(cena_sintetica, poligono_de_pixels):
    cena = cena_sintetica(ruido=True)
    poligono = poligono_de_pixels(cena, *JANELA)
    assert volume_bytes(cena, poligono, 2) == soma_blocos(cena, None, [(1, 1), (2, 1), (1, 2), (2, 2)])
    # Overview 0 (1024 px): pixels 300..700 → blocos 0 e 1.
    assert volume_bytes(cena, poligono, 4) == soma_blocos(cena, 0, [(0, 0), (1, 0), (0, 1), (1, 1)])
    # Overview 1 (512 px): pixels 150..350 → bloco 0.
    assert volume_bytes(cena, poligono, 8) == soma_blocos(cena, 1, [(0, 0)])


def test_volume_overview_menor_que_cheia(cena_sintetica, poligono_de_pixels):
    cena = cena_sintetica(ruido=True)
    poligono = poligono_de_pixels(cena, *JANELA)
    assert volume_bytes(cena, poligono, 8) < volume_bytes(cena, poligono, 4) < volume_bytes(cena, poligono, 2)


def test_volume_poligono_fora_da_cena_e_zero(cena_sintetica, poligono_de_pixels):
    cena = cena_sintetica()
    fora = poligono_de_pixels(cena, 3000, 3000, 3500, 3500)
    assert volume_bytes(cena, fora, 2) == 0


def test_precisa_confirmar_acima_de_2_min():
    assert not precisa_confirmar(120)
    assert precisa_confirmar(121)


def test_tempo_restante():
    assert tempo_restante(10, 0.02) is None  # antes de 3 %: usar a estimativa prévia
    assert tempo_restante(30, 0.25) == pytest.approx(90)
    assert tempo_restante(60, 1.0) == 0


def test_formatar_volume_e_tempo():
    assert formatar_volume(180 * 1024**2) == "~180 MB"
    assert formatar_volume(int(1.2 * 1024**3)) == "~1,2 GB"
    assert formatar_volume(1000) == "<1 MB"
    assert formatar_tempo(20) == "~20 s"
    assert formatar_tempo(180) == "~3 min"
    assert formatar_tempo(4200) == "~1 h 10 min"


def test_segundos_usa_vazao_conservadora_de_meio_mb_por_s():
    # Medido no QGIS: 176 MB em 336 s (~0,52 MB/s); a estimativa usa 0,5 MB/s.
    assert segundos(5 * 1024**2) == pytest.approx(10)
