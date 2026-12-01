"""Recorte pelo polígono e mosaico das cenas com um único gdal.Warp.

As cenas entram da mais antiga para a mais recente: o Warp pinta na ordem, e o 0
(nodata) de uma cena deixa aparecer a anterior. Assim a mais recente fica por cima.
"""

import os
from typing import Callable

import numpy as np
from osgeo import gdal, ogr, osr

from .estimativa import NIVEL_OVERVIEW
from .gdal_ambiente import ambiente_gdal

RESOLUCOES = (2, 4, 8)
OPCOES_CRIACAO = ["TILED=YES", "COMPRESS=DEFLATE", "PREDICTOR=2", "BIGTIFF=IF_SAFER"]
MENOR_OVERVIEW_PX = 256
# A % sem imagem de um arquivo maior que isto (lado) é contada numa overview interna dele,
# para não carregar o mosaico inteiro na memória (município a 2 m: ~1,5 GB de pico).
LADO_MAXIMO_CONTAGEM = 2048


def _opcoes_corte(poligono_wkt: str) -> dict:
    return {"cutlineWKT": poligono_wkt, "cutlineSRS": "EPSG:4326", "cropToCutline": True,
            "srcNodata": 0, "dstNodata": 0, "resampleAlg": "near"}


def _niveis_overview(ds: gdal.Dataset) -> list[int]:
    niveis, fator = [], 2
    while max(ds.RasterXSize, ds.RasterYSize) / fator >= MENOR_OVERVIEW_PX:
        niveis.append(fator)
        fator *= 2
    return niveis


def _apagar(saida: str) -> None:
    for caminho in (saida, saida + ".aux.xml"):
        if os.path.exists(caminho):
            os.remove(caminho)


def recortar_mosaicar(
    caminhos_antiga_para_recente: list[str],
    poligono_wkt: str,
    epsg_processamento: int,
    resolucao: int,
    saida: str,
    epsg_rotulo: int | None = None,
    progresso: Callable[[float], bool] | None = None,
    metadados: dict[str, str] | None = None,
) -> str:
    if not caminhos_antiga_para_recente:
        raise ValueError("Nenhuma cena com dados no polígono.")

    cancelado = False

    def callback(fracao, _mensagem, _dados):
        nonlocal cancelado
        if progresso is not None and not progresso(fracao):
            cancelado = True
            return 0
        return 1

    ds = None
    try:
        with ambiente_gdal():
            try:
                ds = gdal.Warp(
                    saida, caminhos_antiga_para_recente, format="GTiff",
                    dstSRS=f"EPSG:{epsg_processamento}", xRes=resolucao, yRes=resolucao,
                    targetAlignedPixels=True, overviewLevel=NIVEL_OVERVIEW[resolucao],
                    creationOptions=OPCOES_CRIACAO, callback=callback,
                    **_opcoes_corte(poligono_wkt),
                )
            except RuntimeError as erro:
                if cancelado:
                    raise RuntimeError("Processamento cancelado pelo usuário.") from erro
                raise RuntimeError(f"Falha ao ler as cenas no servidor do INPE: {erro}") from erro
            ds.BuildOverviews("AVERAGE", _niveis_overview(ds))
            if epsg_rotulo is not None:
                # Só troca o rótulo do CRS (WGS 84 → SIRGAS 2000), sem reamostrar.
                srs = osr.SpatialReference()
                srs.ImportFromEPSG(epsg_rotulo)
                ds.SetSpatialRef(srs)
            if metadados:
                ds.SetMetadata(metadados)
            ds = None
    except BaseException:
        ds = None
        _apagar(saida)
        raise
    return saida


def _sem_contorno(dentro):
    """Tira a faixa de 1 pixel do contorno do polígono.

    Ali o centro do pixel de saída pode estar dentro do polígono e o pixel de origem, fora
    (cortado como 0), principalmente a 4/8 m: medido no INPE, todos os "vazios" de um polígono
    totalmente coberto estavam nessa faixa. Polígono de 1-2 pixels fica como está.
    """
    miolo = dentro.copy()
    miolo[0, :] = miolo[-1, :] = miolo[:, 0] = miolo[:, -1] = False
    miolo[1:, :] &= dentro[:-1, :]
    miolo[:-1, :] &= dentro[1:, :]
    miolo[:, 1:] &= dentro[:, :-1]
    miolo[:, :-1] &= dentro[:, 1:]
    return miolo if miolo.any() else dentro


def _bandas_para_contagem(ds: gdal.Dataset) -> list:
    """Bandas da resolução cheia, ou da maior overview que caiba em LADO_MAXIMO_CONTAGEM
    (a menor overview, se nenhuma couber)."""
    bandas = [ds.GetRasterBand(i) for i in range(1, ds.RasterCount + 1)]
    if max(ds.RasterXSize, ds.RasterYSize) <= LADO_MAXIMO_CONTAGEM:
        return bandas
    n_overviews = bandas[0].GetOverviewCount()
    if n_overviews == 0:
        return bandas
    for nivel in range(n_overviews):
        overview = bandas[0].GetOverview(nivel)
        if max(overview.XSize, overview.YSize) <= LADO_MAXIMO_CONTAGEM:
            return [b.GetOverview(nivel) for b in bandas]
    return [b.GetOverview(n_overviews - 1) for b in bandas]


def fracao_sem_dados(saida: str, poligono_wkt: str) -> float:
    """Fração dos pixels dentro do polígono que ficaram 0 em todas as bandas no arquivo final."""
    with ambiente_gdal():
        ds = gdal.Open(saida)
        bandas = _bandas_para_contagem(ds)
        largura, altura = bandas[0].XSize, bandas[0].YSize
        x0, dx, rx, y0, ry, dy = ds.GetGeoTransform()
        fx, fy = ds.RasterXSize / largura, ds.RasterYSize / altura
        srs = ds.GetSpatialRef().Clone()
        srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        wgs84 = osr.SpatialReference()
        wgs84.ImportFromEPSG(4326)
        wgs84.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
        poligono = ogr.CreateGeometryFromWkt(poligono_wkt)
        poligono.Transform(osr.CoordinateTransformation(wgs84, srs))

        vetor = ogr.GetDriverByName("Memory").CreateDataSource("")
        camada = vetor.CreateLayer("p", srs, ogr.wkbMultiPolygon)
        feicao = ogr.Feature(camada.GetLayerDefn())
        feicao.SetGeometry(poligono)
        camada.CreateFeature(feicao)
        mascara = gdal.GetDriverByName("MEM").Create("", largura, altura, 1, gdal.GDT_Byte)
        mascara.SetGeoTransform((x0, dx * fx, rx, y0, ry, dy * fy))
        mascara.SetSpatialRef(srs)
        # Mesma regra do recorte: o pixel entra se o centro estiver dentro do polígono.
        gdal.RasterizeLayer(mascara, [1], camada, burn_values=[1])

        dentro = _sem_contorno(mascara.ReadAsArray().astype(bool))
        com_dados = np.zeros((altura, largura), dtype=bool)
        for banda in bandas:
            com_dados |= banda.ReadAsArray() != 0
        total = dentro.sum()
        return float((dentro & ~com_dados).sum() / total) if total else 1.0


def conferir_resultado(saida: str, poligono_wkt: str) -> float:
    """% sem imagem do resultado; um resultado todo sem imagem é apagado e vira erro."""
    fracao = fracao_sem_dados(saida, poligono_wkt)
    if fracao >= 1:
        _apagar(saida)
        raise ValueError("Nenhuma cena com imagem dentro do polígono.")
    return fracao
