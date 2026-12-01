import datetime

import pytest

from cbers4a_recorte_mosaico.core.geometria import (
    bbox,
    cobertura,
    epsg_saida,
    epsg_sirgas,
    filtrar_que_intersectam,
)
from cbers4a_recorte_mosaico.core.stac import Cena


def retangulo_wkt(x0, y0, x1, y1):
    return f"POLYGON(({x0} {y0}, {x1} {y0}, {x1} {y1}, {x0} {y1}, {x0} {y0}))"


def cena_retangulo(x0, y0, x1, y1, id_cena="CENA_206_133"):
    anel = [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]
    return Cena(
        id=id_cena,
        data=datetime.date(2026, 9, 24),
        orbita_ponto="206/133",
        url_imagem="https://exemplo/x.tif",
        url_miniatura=None,
        geometria={"type": "Polygon", "coordinates": [anel]},
    )


CENA = cena_retangulo(-48.0, -16.0, -47.0, -15.0)


def test_wkt_4326_em_ordem_lon_lat():
    assert bbox(retangulo_wkt(-47.95, -15.85, -47.9, -15.8)) == (-47.95, -15.85, -47.9, -15.8)


def test_filtra_cena_que_nao_intersecta():
    longe = cena_retangulo(-40.0, -10.0, -39.0, -9.0, id_cena="LONGE")
    poligono = retangulo_wkt(-47.6, -15.6, -47.4, -15.4)
    assert filtrar_que_intersectam([CENA, longe], poligono) == [CENA]


def test_cobertura_total_e_parcial():
    dentro = retangulo_wkt(-47.6, -15.6, -47.4, -15.4)
    metade_fora = retangulo_wkt(-47.1, -15.6, -46.9, -15.4)
    assert cobertura(CENA, dentro) == pytest.approx(1.0, abs=0.01)
    assert cobertura(CENA, metade_fora) == pytest.approx(0.5, abs=0.01)


def test_epsg_saida_um_fuso():
    assert epsg_saida({32723}, retangulo_wkt(-47.6, -15.6, -47.4, -15.4)) == 32723


def test_epsg_saida_dois_fusos_maior_area():
    # Zona 22: -54 a -48; zona 23: -48 a -42. 0,6° na 22 e 1,4° na 23.
    poligono = retangulo_wkt(-48.6, -15.9, -46.6, -15.8)
    assert epsg_saida({32722, 32723}, poligono) == 32723
    poligono_oeste = retangulo_wkt(-49.4, -15.9, -47.4, -15.8)
    assert epsg_saida({32722, 32723}, poligono_oeste) == 32722


def test_epsg_sirgas():
    assert epsg_sirgas(32723) == 31983
    assert epsg_sirgas(32718) == 31978
    assert epsg_sirgas(32725) == 31985
    with pytest.raises(ValueError):
        epsg_sirgas(4326)
