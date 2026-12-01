"""Cobertura de nuvens das cenas pela API STAC da DGI/INPE.

O BDC não informa nuvem (eo:cloud_cover é null). A DGI informa, por cena inteira (não pelo
polígono), em degraus de 10 %. As imagens continuam vindo do BDC; a DGI só dá a nuvem.

Verificado em 2026-12-01: o link "next" da DGI vem quebrado e a paginação com limit pequeno
repete itens. Por isso: limit alto, página seguinte só se a atual vier cheia, sem repetidos.
"""

import datetime
import json

from .stac import Baixar, Cena

URL_DGI = "https://www.dgi.inpe.br/lgi-stac/search"
COLECAO_DGI = "CBERS4A_WPM_L4_DN"
LIMITE_DGI = 500

# (data AAAA-MM-DD, órbita, ponto) -> % de nuvem
Nuvens = dict[tuple[str, int, int], float]


def _total_informado(resposta: dict) -> int | None:
    total = resposta.get("context", {}).get("matched", resposta.get("numberMatched"))
    return int(total) if total is not None else None


def buscar_nuvens(
    bbox: tuple[float, float, float, float],
    inicio: datetime.date,
    fim: datetime.date,
    baixar: Baixar,
) -> tuple[Nuvens, str | None]:
    """Nuvem por cena e um aviso se vieram menos cenas do que a DGI diz ter encontrado."""
    base = (
        f"{URL_DGI}?collections={COLECAO_DGI}"
        f"&bbox={','.join(str(v) for v in bbox)}"
        f"&datetime={inicio.isoformat()}T00:00:00Z/{fim.isoformat()}T23:59:59Z"
        f"&limit={LIMITE_DGI}"
    )
    nuvens: Nuvens = {}
    unicas = set()
    total = None
    pagina = 1
    while True:
        resposta = json.loads(baixar(f"{base}&page={pagina}"))
        if pagina == 1:
            total = _total_informado(resposta)
        itens = resposta["features"]
        for item in itens:
            props = item["properties"]
            chave = (props["datetime"][:10], int(props["path"]), int(props["row"]))
            unicas.add(chave)
            if props.get("cloud_cover") is not None:
                nuvens[chave] = float(props["cloud_cover"])
        if len(itens) < LIMITE_DGI:
            break
        pagina += 1
    aviso = None
    if total is not None and len(unicas) < total:
        aviso = (
            f"A DGI informou {total} cena(s), mas só {len(unicas)} vieram na resposta; "
            "a nuvem pode estar incompleta para algumas cenas."
        )
    return nuvens, aviso


def nuvem_da_cena(cena: Cena, nuvens: Nuvens) -> float | None:
    orbita, ponto = (int(v) for v in cena.orbita_ponto.split("/"))
    return nuvens.get((cena.data.isoformat(), orbita, ponto))


def descricao_nuvem(nuvem: float | None) -> str:
    if nuvem is None:
        return "nuvem: indisponível"
    return f"nuvem {nuvem:.0f} % (cena inteira)"
