import math

import numpy as np
import pytest

from conftest import ORIGEM_206_133, wkt_para_4326
from cbers_testes.core.area_imagem import area_com_imagem
from cbers_testes.core.geometria import cobertura_real

X0, Y0 = ORIGEM_206_133
# Overviews de 4 a 128 m numa cena sintética de 2 m.
NIVEIS_ATE_128 = (2, 4, 8, 16, 32, 64)


def cena_meio_vazia(cena_sintetica):
    dados = np.full((2048, 2048), 10, dtype=np.uint8)
    dados[:, :1024] = 0
    return cena_sintetica(dados=dados, valores_overview=None, niveis_overview=NIVEIS_ATE_128)


def test_area_vazia_onde_so_ha_nodata(cena_sintetica, poligono_de_pixels):
    cena = cena_meio_vazia(cena_sintetica)
    poligono = poligono_de_pixels(cena, 100, 100, 900, 900)
    assert area_com_imagem(cena, poligono) == ""


def test_area_cobre_a_parte_com_dados(cena_sintetica, poligono_de_pixels):
    cena = cena_meio_vazia(cena_sintetica)
    poligono = poligono_de_pixels(cena, 512, 512, 1536, 1536)
    assert cobertura_real(area_com_imagem(cena, poligono), poligono) == pytest.approx(0.5, abs=0.05)


def test_area_le_o_overview_de_128_m(cena_sintetica, poligono_de_pixels):
    # Só o overview de 128 m (fator 64, o último) está vazio: se ele foi o lido, a área é vazia.
    valores = (200, 200, 200, 200, 200, 0)
    cena = cena_sintetica(valor=10, valores_overview=valores, niveis_overview=NIVEIS_ATE_128)
    assert area_com_imagem(cena, poligono_de_pixels(cena, 100, 100, 1900, 1900)) == ""


def test_poligono_grande_com_muitos_vertices(cena_sintetica):
    cena = cena_meio_vazia(cena_sintetica)
    cx, cy, raio = X0 + 2048, Y0 - 2048, 5000  # círculo maior que a cena (4 km)
    pontos = [(cx + raio * math.cos(2 * math.pi * i / 500), cy + raio * math.sin(2 * math.pi * i / 500))
              for i in range(500)]
    anel = ", ".join(f"{x} {y}" for x, y in pontos + pontos[:1])
    circulo = wkt_para_4326(f"POLYGON(({anel}))", 32723)
    assert 0 < cobertura_real(area_com_imagem(cena, circulo), circulo) < 0.2


def test_cobertura_real_de_area_vazia_e_zero():
    assert cobertura_real("", "POLYGON((-47.8 -15.8, -47.7 -15.8, -47.7 -15.7, -47.8 -15.8))") == 0


def test_erro_do_gdal_vira_mensagem_em_portugues():
    with pytest.raises(RuntimeError, match="área com imagem"):
        area_com_imagem("C:/nao/existe.tif", "POLYGON((-47.8 -15.8, -47.7 -15.8, -47.7 -15.7, -47.8 -15.8))")
