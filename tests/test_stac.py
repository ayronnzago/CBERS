import datetime
import json
from pathlib import Path

import pytest

from cbers4a_recorte_mosaico.core.stac import (
    COLECAO,
    URL_STAC,
    buscar_cenas,
    cena_de_item,
    cena_por_id,
    descricao_cena,
)

FIXTURES = Path(__file__).parent / "fixtures"
BBOX = (-47.95, -15.85, -47.9, -15.8)
INICIO = datetime.date(2026, 1, 1)
FIM = datetime.date(2026, 12, 1)
ID_EXEMPLO = "CBERS4A_WPM_PCA_RGB321_20260924_206_133"


def ler_fixture(nome):
    return json.loads((FIXTURES / nome).read_text(encoding="utf-8"))


class BaixarFalso:
    """Responde com as fixtures gravadas do INPE e registra as URLs pedidas."""

    def __init__(self, respostas=None):
        self.urls = []
        self.respostas = respostas

    def __call__(self, url):
        self.urls.append(url)
        if self.respostas is not None:
            return json.dumps(self.respostas[len(self.urls) - 1]).encode()
        if "/items/" in url:
            return (FIXTURES / "item.json").read_bytes()
        nome = "busca_pagina2.json" if "page=2" in url else "busca_pagina1.json"
        return (FIXTURES / nome).read_bytes()


def test_busca_segue_paginacao():
    baixar = BaixarFalso()
    cenas = buscar_cenas(BBOX, INICIO, FIM, baixar, limite=2)
    assert len(cenas) == 3
    assert len(baixar.urls) == 2
    links = ler_fixture("busca_pagina1.json")["links"]
    proxima = next(link["href"] for link in links if link["rel"] == "next")
    assert baixar.urls[1] == proxima


def test_busca_ordena_mais_recente_primeiro():
    pagina = ler_fixture("busca_pagina1.json")
    pagina["features"].reverse()
    del pagina["links"]
    cenas = buscar_cenas(BBOX, INICIO, FIM, BaixarFalso([pagina]))
    assert [c.data for c in cenas] == sorted((c.data for c in cenas), reverse=True)


def test_busca_monta_datetime_e_bbox():
    baixar = BaixarFalso()
    buscar_cenas(BBOX, INICIO, FIM, baixar, limite=2)
    primeira = baixar.urls[0]
    assert primeira.startswith(f"{URL_STAC}/search?")
    assert f"collections={COLECAO}" in primeira
    assert "bbox=-47.95,-15.85,-47.9,-15.8" in primeira
    assert "datetime=2026-01-01T00:00:00Z/2026-12-01T23:59:59Z" in primeira
    assert "limit=2" in primeira


def test_cena_de_item_usa_asset_tci():
    cena = cena_de_item(ler_fixture("item.json"))
    assert cena.id == ID_EXEMPLO
    assert cena.data == datetime.date(2026, 9, 24)
    assert cena.orbita_ponto == "206/133"
    assert cena.url_imagem.endswith("_206_133.tif")
    assert cena.url_miniatura.endswith("_206_133.png")
    assert cena.geometria["type"] == "Polygon"


def test_cena_de_item_aceita_asset_rgb_sem_roles():
    item = ler_fixture("item.json")
    tci = item["assets"].pop("tci")
    item["assets"]["rgb"] = {"href": tci["href"]}
    assert cena_de_item(item).url_imagem == tci["href"]


def test_cena_de_item_sem_imagem_gera_erro():
    item = ler_fixture("item.json")
    del item["assets"]["tci"]
    with pytest.raises(ValueError):
        cena_de_item(item)


def test_descricao_cena_tem_data_e_orbita_ponto():
    cena = cena_de_item(ler_fixture("item.json"))
    assert descricao_cena(cena) == "24/09/2026 (órbita/ponto 206/133)"


def test_cena_por_id_monta_url_do_item():
    baixar = BaixarFalso()
    cena = cena_por_id(ID_EXEMPLO, baixar)
    assert baixar.urls == [f"{URL_STAC}/collections/{COLECAO}/items/{ID_EXEMPLO}"]
    assert cena.id == ID_EXEMPLO
