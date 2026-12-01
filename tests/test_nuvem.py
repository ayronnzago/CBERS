import datetime
import json
from pathlib import Path

from cbers4a_recorte_mosaico.core.nuvem import (
    COLECAO_DGI,
    LIMITE_DGI,
    URL_DGI,
    buscar_nuvens,
    descricao_nuvem,
    nuvem_da_cena,
)
from cbers4a_recorte_mosaico.core.stac import Cena

FIXTURE = Path(__file__).parent / "fixtures" / "dgi_busca.json"
BBOX = (-48.29, -16.06, -47.3, -15.49)
INICIO, FIM = datetime.date(2025, 12, 1), datetime.date(2026, 12, 1)


class BaixarFalso:
    def __init__(self, paginas):
        self.paginas, self.urls = paginas, []

    def __call__(self, url):
        self.urls.append(url)
        return json.dumps(self.paginas[len(self.urls) - 1]).encode()


def item(data, path, row, nuvem):
    return {"id": f"X{path}{row}{data}", "properties": {"datetime": f"{data}T13:00:00", "path": path,
                                                         "row": row, "cloud_cover": nuvem}}


def cena(data, orbita_ponto):
    return Cena(id="c", data=data, orbita_ponto=orbita_ponto, url_imagem="", url_miniatura=None, geometria={})


def test_buscar_nuvens_le_cloud_cover_path_row():
    baixar = BaixarFalso([json.loads(FIXTURE.read_text(encoding="utf-8"))])
    nuvens, aviso = buscar_nuvens(BBOX, INICIO, FIM, baixar)
    assert nuvens[("2026-09-24", 206, 133)] == 0.0
    assert nuvens[("2026-11-30", 205, 133)] == 30.0
    assert aviso is None  # matched 24 = 24 cenas únicas


def test_buscar_nuvens_monta_url_sem_seguir_next():
    baixar = BaixarFalso([json.loads(FIXTURE.read_text(encoding="utf-8"))])
    buscar_nuvens(BBOX, INICIO, FIM, baixar)
    assert len(baixar.urls) == 1
    url = baixar.urls[0]
    assert url.startswith(f"{URL_DGI}?collections={COLECAO_DGI}&")
    assert "datetime=2025-12-01T00:00:00Z/2026-12-01T23:59:59Z" in url
    assert f"limit={LIMITE_DGI}" in url and "page=1" in url


def test_buscar_nuvens_pagina_quando_cheia_e_ignora_repetidos():
    cheia = {"features": [item("2026-01-01", 206, 133, 10.0)] * LIMITE_DGI}
    resto = {"features": [item("2026-01-01", 206, 133, 10.0), item("2026-02-01", 206, 133, 20.0)]}
    baixar = BaixarFalso([cheia, resto])
    nuvens, _ = buscar_nuvens(BBOX, INICIO, FIM, baixar)
    assert "page=2" in baixar.urls[1]
    assert nuvens == {("2026-01-01", 206, 133): 10.0, ("2026-02-01", 206, 133): 20.0}


def test_buscar_nuvens_ignora_nuvem_nula():
    baixar = BaixarFalso([{"features": [item("2026-01-01", 206, 133, None)]}])
    assert buscar_nuvens(BBOX, INICIO, FIM, baixar)[0] == {}


def test_nuvem_da_cena_casa_data_e_orbita_ponto():
    nuvens = {("2026-09-24", 206, 133): 0.0, ("2026-09-24", 206, 132): 30.0}
    assert nuvem_da_cena(cena(datetime.date(2026, 9, 24), "206/133"), nuvens) == 0.0


def test_nuvem_da_cena_sem_par_e_none():
    assert nuvem_da_cena(cena(datetime.date(2026, 10, 20), "207/133"), {}) is None


def test_descricao_nuvem():
    assert descricao_nuvem(10.0) == "nuvem 10 % (cena inteira)"
    assert descricao_nuvem(None) == "nuvem: indisponível"


def test_aviso_quando_dgi_informa_mais_cenas_do_que_vieram():
    pagina = {"context": {"matched": 5}, "features": [item("2026-01-01", 206, 133, 0.0),
                                                       item("2026-01-01", 206, 133, 0.0),
                                                       item("2026-02-01", 206, 133, None)]}
    _, aviso = buscar_nuvens(BBOX, INICIO, FIM, BaixarFalso([pagina]))
    assert "5" in aviso and "2" in aviso and "incompleta" in aviso


def test_aviso_com_number_matched():
    pagina = {"numberMatched": 3, "features": [item("2026-01-01", 206, 133, 0.0)]}
    assert "incompleta" in buscar_nuvens(BBOX, INICIO, FIM, BaixarFalso([pagina]))[1]


def test_sem_total_informado_nao_avisa():
    pagina = {"features": [item("2026-01-01", 206, 133, 0.0)]}
    assert buscar_nuvens(BBOX, INICIO, FIM, BaixarFalso([pagina]))[1] is None
