import datetime
import json

import pytest

from conftest import retangulo_wkt
from cbers4a_recorte_mosaico.core.selecao import TOLERANCIA, avaliar, candidatas_de, selecionar, todas
from cbers4a_recorte_mosaico.core.stac import Cena

# Polígono de 0,1° x 0,1° em Brasília; as "áreas com imagem" são faixas dele.
POLIGONO = retangulo_wkt(-47.9, -15.9, -47.8, -15.8)


def faixa(x0, x1):
    return retangulo_wkt(x0, -15.95, x1, -15.75)


def cena(dia, orbita_ponto="206/133"):
    return Cena(id=f"C_{dia}", data=datetime.date(2026, 9, dia), orbita_ponto=orbita_ponto,
                url_imagem="", url_miniatura=None, geometria={})


def candidatas(areas, nuvens=None):
    """areas: {dia: wkt}. Nuvens por (data, órbita, ponto), como as da DGI."""
    cenas = [cena(dia) for dia in areas]
    return avaliar(cenas, nuvens or {}, POLIGONO, lambda c: areas[c.data.day])


def dias(selecao):
    return [c.cena.data.day for c in selecao.escolhidas]


def test_avaliar_ordena_mais_recente_primeiro_e_calcula_cobertura():
    lista = candidatas({1: faixa(-47.9, -47.85), 20: faixa(-47.95, -47.75)})
    assert [c.cena.data.day for c in lista] == [20, 1]
    assert lista[0].cobertura == pytest.approx(1.0, abs=0.01)
    assert lista[1].cobertura == pytest.approx(0.5, abs=0.01)


def test_empate_fica_com_a_mais_recente():
    selecao = selecionar(candidatas({1: faixa(-48, -47), 20: faixa(-48, -47)}), POLIGONO)
    assert dias(selecao) == [20]
    assert selecao.descoberta == pytest.approx(0, abs=1e-9)


def test_escolhe_primeiro_a_de_maior_area_mesmo_sendo_antiga():
    selecao = selecionar(candidatas({1: faixa(-48, -47), 20: faixa(-47.85, -47)}), POLIGONO)
    assert dias(selecao) == [1]
    assert selecao.descoberta == pytest.approx(0, abs=1e-9)


def test_prefere_menos_cenas():
    # Três recentes cobrem 40 + 30 + 30 %; uma antiga cobre tudo sozinha.
    areas = {20: faixa(-47.9, -47.86), 15: faixa(-47.86, -47.83), 10: faixa(-47.83, -47.8), 1: faixa(-48, -47)}
    assert dias(selecionar(candidatas(areas), POLIGONO)) == [1]


def test_depois_escolhe_a_que_mais_acrescenta_area_descoberta():
    # A do dia 20 cobre 60 %; falta a faixa -47,84 a -47,80 (40 %). A do dia 15, mais recente,
    # acrescenta 20 %; a do dia 10 acrescenta os 40 % e fecha o polígono.
    areas = {20: faixa(-48, -47.84), 15: faixa(-47.84, -47.82), 10: faixa(-47.84, -47)}
    selecao = selecionar(candidatas(areas), POLIGONO)
    assert dias(selecao) == [20, 10]
    assert selecao.descoberta == pytest.approx(0, abs=1e-9)


def test_ignora_cena_que_nao_acrescenta():
    selecao = selecionar(candidatas({1: faixa(-47.85, -47.80), 20: faixa(-48, -47)}), POLIGONO)
    assert dias(selecao) == [20]


def test_filtra_nuvem_acima_da_maxima():
    nuvens = {("2026-09-20", 206, 133): 30.0, ("2026-09-01", 206, 133): 0.0}
    selecao = selecionar(candidatas({1: faixa(-48, -47), 20: faixa(-48, -47)}, nuvens), POLIGONO,
                         nuvem_maxima=20)
    assert dias(selecao) == [1]


def test_nuvem_indisponivel_nao_e_descartada():
    nuvens = {("2026-09-01", 206, 133): 0.0}
    selecao = selecionar(candidatas({1: faixa(-48, -47), 20: faixa(-48, -47)}, nuvens), POLIGONO,
                         nuvem_maxima=0)
    assert dias(selecao) == [20]


def test_descoberta_quando_cenas_nao_bastam():
    selecao = selecionar(candidatas({20: faixa(-47.9, -47.83)}), POLIGONO)
    assert selecao.descoberta == pytest.approx(0.3, abs=0.01)


def test_contribuicao_minima_de_meio_por_cento():
    # Falta 2 %; a melhor restante acrescenta só 0,1 %: não vale uma cena a mais.
    areas = {20: faixa(-48, -47.802), 10: faixa(-47.802, -47.8019)}
    selecao = selecionar(candidatas(areas), POLIGONO)
    assert dias(selecao) == [20]
    assert selecao.descoberta == pytest.approx(0.02, abs=0.001)


def test_descoberta_reporta_resto_abaixo_da_tolerancia():
    # Sobra 0,2 % sem imagem: para de buscar cenas, mas o resto real é informado (> 0).
    selecao = selecionar(candidatas({20: faixa(-48, -47.8002)}), POLIGONO)
    assert 0 < selecao.descoberta < TOLERANCIA
    assert selecao.descoberta == pytest.approx(0.002, abs=0.0005)


def test_cena_sem_area_com_imagem_nao_e_escolhida():
    selecao = selecionar(candidatas({1: "", 20: faixa(-48, -47)}), POLIGONO)
    assert dias(selecao) == [20]


def test_todas_usa_as_que_tem_area_e_calcula_descoberta():
    lista = candidatas({1: "", 10: faixa(-48, -47.85), 20: faixa(-47.85, -47.82)})
    selecao = todas(lista, POLIGONO)
    assert dias(selecao) == [20, 10]
    assert selecao.descoberta == pytest.approx(0.2, abs=0.01)


class BaixarDGI:
    """Responde à DGI com uma resposta dada, ou falha."""

    def __init__(self, resposta=None):
        self.resposta = resposta

    def __call__(self, url):
        if self.resposta is None:
            raise RuntimeError("DGI fora do ar")
        return json.dumps(self.resposta).encode()


def test_candidatas_de_segue_sem_nuvem_quando_dgi_falha():
    lista, avisos = candidatas_de([cena(20)], POLIGONO, BaixarDGI(), lambda c: faixa(-48, -47))
    assert lista[0].nuvem is None
    assert any("Filtro de nuvem indisponível (DGI)" in a and "fora do ar" in a for a in avisos)


def test_candidatas_de_junta_nuvem_e_repassa_aviso_de_incompleta():
    resposta = {"context": {"matched": 3}, "features": [
        {"properties": {"datetime": "2026-09-20T13:00:00", "path": 206, "row": 133, "cloud_cover": 10.0}}]}
    lista, avisos = candidatas_de([cena(20)], POLIGONO, BaixarDGI(resposta), lambda c: faixa(-48, -47))
    assert lista[0].nuvem == 10.0
    assert any("incompleta" in a for a in avisos)
