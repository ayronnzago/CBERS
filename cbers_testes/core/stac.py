"""Busca de cenas CBERS-4A WPM fusionadas no STAC do INPE.

A rede é injetada (`baixar(url) -> bytes`) para o módulo não depender do QGIS.
"""

import datetime
import json
from dataclasses import dataclass
from typing import Callable

URL_STAC = "https://data.inpe.br/bdc/stac/v1"
COLECAO = "CB4A-WPM-PCA-FUSED-1"
# O item chama o asset de "tci"; o item_assets da coleção diz "rgb".
NOMES_ASSET_IMAGEM = ("tci", "rgb")

Baixar = Callable[[str], bytes]


@dataclass(frozen=True)
class Cena:
    id: str
    data: datetime.date
    orbita_ponto: str
    url_imagem: str
    url_miniatura: str | None
    geometria: dict


def _url_imagem(assets: dict) -> str:
    for asset in assets.values():
        if "data" in asset.get("roles", []) and asset.get("type", "").startswith("image/tiff"):
            return asset["href"]
    for nome in NOMES_ASSET_IMAGEM:
        if nome in assets:
            return assets[nome]["href"]
    raise ValueError("O item não tem asset de imagem GeoTIFF.")


def cena_de_item(item: dict) -> Cena:
    assets = item["assets"]
    miniatura = assets.get("thumbnail")
    # O item não traz órbita/ponto nas propriedades; o id termina em "_206_133".
    orbita, ponto = item["id"].split("_")[-2:]
    return Cena(
        id=item["id"],
        data=datetime.date.fromisoformat(item["properties"]["datetime"][:10]),
        orbita_ponto=f"{orbita}/{ponto}",
        url_imagem=_url_imagem(assets),
        url_miniatura=miniatura["href"] if miniatura else None,
        geometria=item["geometry"],
    )


def descricao_cena(cena: Cena) -> str:
    return f"{cena.data:%d/%m/%Y} (órbita/ponto {cena.orbita_ponto})"


def _link_proximo(resposta: dict) -> str | None:
    for link in resposta.get("links", []):
        if link.get("rel") == "next":
            return link["href"]
    return None


def buscar_cenas(
    bbox: tuple[float, float, float, float],
    inicio: datetime.date,
    fim: datetime.date,
    baixar: Baixar,
    limite: int = 100,
) -> list[Cena]:
    url = (
        f"{URL_STAC}/search?collections={COLECAO}"
        f"&bbox={','.join(str(v) for v in bbox)}"
        f"&datetime={inicio.isoformat()}T00:00:00Z/{fim.isoformat()}T23:59:59Z"
        f"&limit={limite}"
    )
    cenas = []
    while url:
        resposta = json.loads(baixar(url))
        cenas.extend(cena_de_item(item) for item in resposta["features"])
        url = _link_proximo(resposta)
    return sorted(cenas, key=lambda c: c.data, reverse=True)


def cena_por_id(id_cena: str, baixar: Baixar) -> Cena:
    return cena_de_item(json.loads(baixar(f"{URL_STAC}/collections/{COLECAO}/items/{id_cena}")))
