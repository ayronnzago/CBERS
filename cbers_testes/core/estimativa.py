"""Estimativa de volume e tempo de leitura de uma cena dentro do polígono.

O volume é exato: soma o tamanho real (comprimido) de cada bloco do GeoTIFF que o
retângulo do polígono toca, lido do cabeçalho (custo medido: ~0,1 s e 32 KB por cena).
"""

import math

from osgeo import gdal, ogr, osr

# Nível de overview por resolução em metros; nunca "AUTO" (cairia em outro nível).
NIVEL_OVERVIEW = {2: "NONE", 4: 0, 8: 1}
# Vazão do INPE com gdal.Warp: ~0,7 MB/s medido em 2026-12-01, mas um recorte real no QGIS
# levou 336 s para 176 MB (~0,52 MB/s); usar 0,5 MB/s para a estimativa não ser otimista.
VAZAO_BYTES_POR_S = 0.5 * 1024**2
# A janela pergunta "Seguir?" acima deste tempo estimado.
LIMITE_CONFIRMACAO_S = 120
# Abaixo desta fração de progresso, o tempo restante medido ainda não é confiável.
PROGRESSO_MINIMO = 0.03


def epsg_da_cena(caminho: str) -> int:
    return int(gdal.Open(caminho).GetSpatialRef().GetAuthorityCode(None))


def envelope_na_cena(ds: gdal.Dataset, poligono_wkt: str) -> tuple[float, float, float, float]:
    wgs84 = osr.SpatialReference()
    wgs84.ImportFromEPSG(4326)
    srs_cena = ds.GetSpatialRef().Clone()
    for srs in (wgs84, srs_cena):
        srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    geometria = ogr.CreateGeometryFromWkt(poligono_wkt)
    geometria.Transform(osr.CoordinateTransformation(wgs84, srs_cena))
    return geometria.GetEnvelope()


def volume_bytes(caminho: str, poligono_wkt: str, resolucao: int) -> int:
    ds = gdal.Open(caminho)
    banda = ds.GetRasterBand(1)
    nivel = NIVEL_OVERVIEW[resolucao]
    if nivel != "NONE":
        banda = banda.GetOverview(nivel)
    x0, dx, _, y0, _, dy = ds.GetGeoTransform()
    fator_x = ds.RasterXSize / banda.XSize
    fator_y = ds.RasterYSize / banda.YSize
    min_x, max_x, min_y, max_y = envelope_na_cena(ds, poligono_wkt)

    col0 = max(0, math.floor((min_x - x0) / dx / fator_x))
    col1 = min(banda.XSize - 1, math.floor((max_x - x0) / dx / fator_x))
    lin0 = max(0, math.floor((max_y - y0) / dy / fator_y))
    lin1 = min(banda.YSize - 1, math.floor((min_y - y0) / dy / fator_y))
    if col0 > col1 or lin0 > lin1:
        return 0

    largura, altura = banda.GetBlockSize()
    total = 0
    for by in range(lin0 // altura, lin1 // altura + 1):
        for bx in range(col0 // largura, col1 // largura + 1):
            # Blocos vazios (só nodata) podem não existir no arquivo.
            total += int(banda.GetMetadataItem(f"BLOCK_SIZE_{bx}_{by}", "TIFF") or 0)
    return total


def segundos(volume: int) -> float:
    return volume / VAZAO_BYTES_POR_S


def precisa_confirmar(segundos_estimados: float) -> bool:
    return segundos_estimados > LIMITE_CONFIRMACAO_S


def tempo_restante(decorrido_s: float, fracao: float) -> float | None:
    """Tempo restante pela velocidade real até agora; None no começo (usar a estimativa prévia)."""
    if fracao < PROGRESSO_MINIMO:
        return None
    return decorrido_s * (1 - fracao) / fracao


def formatar_volume(volume: int) -> str:
    if volume < 1024**2:
        return "<1 MB"
    if volume < 1024**3:
        return f"~{round(volume / 1024**2)} MB"
    return f"~{volume / 1024**3:.1f} GB".replace(".", ",")


def formatar_tempo(s: float) -> str:
    if s < 60:
        return f"~{round(s)} s"
    if s < 3600:
        return f"~{round(s / 60)} min"
    horas, resto = divmod(s, 3600)
    return f"~{int(horas)} h {round(resto / 60)} min"
