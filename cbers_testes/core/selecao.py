"""Seleção automática de cenas: o menor número de cenas que cobre o polígono.

Escolhe primeiro a cena com mais área real com imagem dentro do polígono; depois, a que mais
acrescenta à parte ainda descoberta; em empate, a mais recente (decisão do usuário em
2026-12-01, no lugar de "mais recentes primeiro", que juntava muitas datas e emendas).
Usa a área real com imagem de cada cena, não o retângulo do item. A tolerância decide quando
parar e se uma cena acrescenta o bastante; a área que sobrar sem imagem é sempre informada.
No mosaico, a sobreposição continua com a mais recente por cima.
"""

from dataclasses import dataclass
from typing import Callable

from osgeo import ogr

from .geometria import cobertura_real
from .nuvem import Nuvens, nuvem_da_cena
from .stac import Cena

TOLERANCIA = 0.005  # 0,5 % da área do polígono


@dataclass(frozen=True)
class Candidata:
    cena: Cena
    nuvem: float | None
    area_wkt: str     # área com imagem (EPSG:4326); "" se nenhuma
    cobertura: float  # fração do polígono com imagem desta cena, 0..1


@dataclass(frozen=True)
class Selecao:
    escolhidas: list[Candidata]  # da mais recente para a mais antiga
    descoberta: float            # fração do polígono sem imagem, 0..1


def avaliar(cenas: list[Cena], nuvens: Nuvens, poligono_wkt: str,
            area_de: Callable[[Cena], str]) -> list[Candidata]:
    candidatas = []
    for cena in sorted(cenas, key=lambda c: c.data, reverse=True):
        area = area_de(cena)
        candidatas.append(Candidata(cena, nuvem_da_cena(cena, nuvens), area,
                                    cobertura_real(area, poligono_wkt)))
    return candidatas


def _filtrar(candidatas: list[Candidata], nuvem_maxima: float) -> list[Candidata]:
    # Sem área com imagem não serve; nuvem desconhecida (None) não descarta a cena.
    return [c for c in candidatas
            if c.area_wkt and (c.nuvem is None or c.nuvem <= nuvem_maxima)]


def selecionar(candidatas: list[Candidata], poligono_wkt: str, nuvem_maxima: float = 100) -> Selecao:
    restantes = _filtrar(candidatas, nuvem_maxima)
    falta = ogr.CreateGeometryFromWkt(poligono_wkt)
    escolhidas = []
    while restantes and cobertura_real(falta.ExportToWkt(), poligono_wkt) >= TOLERANCIA:
        def ganho(c: Candidata) -> float:
            return cobertura_real(falta.Intersection(ogr.CreateGeometryFromWkt(c.area_wkt)).ExportToWkt(),
                                  poligono_wkt)

        ganhos = [(c, ganho(c)) for c in restantes]
        # Arredondar para o empate entre áreas iguais ficar com a mais recente.
        melhor, ganho_melhor = max(ganhos, key=lambda par: (round(par[1], 6), par[0].cena.data))
        if ganho_melhor < TOLERANCIA:
            break
        escolhidas.append(melhor)
        restantes.remove(melhor)
        falta = falta.Difference(ogr.CreateGeometryFromWkt(melhor.area_wkt))
    escolhidas.sort(key=lambda c: c.cena.data, reverse=True)
    return Selecao(escolhidas, cobertura_real(falta.ExportToWkt(), poligono_wkt))
