"""Preparação do polígono de entrada: SRC, plausibilidade, geometrias mistas e inválidas.

Os usuários trazem shapefile, GeoPackage, KML e KMZ. Tudo o que pode dar errado na entrada
vira ValueError com mensagem em português, antes de qualquer leitura de imagem.
"""

from dataclasses import dataclass

from osgeo import gdal, ogr, osr

# Extensão da coleção CB4A-WPM-PCA-FUSED-1, tirada do STAC da coleção (extent.spatial.bbox),
# conferida em 2026-12-01. Inclui partes de países vizinhos.
# Polígono fora dela: sem imagem possível, ou SRC da camada errado.
EXTENSAO_COLECAO = (-74.90461, -34.574367, -33.983062, 6.02882)
# Um polígono "projetado" menor que isso, com números de graus, é graus com .prj errado.
AREA_MINIMA_PROJETADA_M2 = 1_000_000


@dataclass(frozen=True)
class Poligono:
    wkt: str
    avisos: tuple[str, ...]


def _srs(wkt: str) -> osr.SpatialReference:
    srs = osr.SpatialReference()
    srs.ImportFromWkt(wkt)
    srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return srs


def _separar(geometria: ogr.Geometry) -> tuple[list[ogr.Geometry], int]:
    """Polígonos simples contidos na geometria e quantas partes não eram polígono."""
    tipo = ogr.GT_Flatten(geometria.GetGeometryType())
    if tipo == ogr.wkbPolygon:
        return [geometria], 0
    if tipo in (ogr.wkbMultiPolygon, ogr.wkbGeometryCollection):
        poligonos, ignoradas = [], 0
        for i in range(geometria.GetGeometryCount()):
            partes, n = _separar(geometria.GetGeometryRef(i).Clone())
            poligonos += partes
            ignoradas += n
        return poligonos, ignoradas
    return [], 1


def _validos(poligono: ogr.Geometry) -> tuple[list[ogr.Geometry], bool]:
    if poligono.IsValid():
        return [poligono], False
    corrigido = poligono.MakeValid()
    return (_separar(corrigido)[0] if corrigido else []), True


def _conferir_unidades(uniao: ogr.Geometry, srs: osr.SpatialReference, nome: str) -> None:
    if not srs.IsProjected():
        return
    min_x, max_x, min_y, max_y = uniao.GetEnvelope()
    parece_graus = -180 <= min_x <= max_x <= 180 and -90 <= min_y <= max_y <= 90
    if parece_graus and uniao.GetArea() < AREA_MINIMA_PROJETADA_M2:
        raise ValueError(
            f"As coordenadas da camada '{nome}' parecem estar em graus, mas o SRC declarado é "
            f"{srs.GetName()} (em metros). Corrija o SRC da camada (provavelmente SIRGAS 2000, "
            "EPSG:4674)."
        )


def _conferir_extensao(uniao_4326: ogr.Geometry, nome: str) -> None:
    min_x, max_x, min_y, max_y = uniao_4326.GetEnvelope()
    oeste, sul, leste, norte = EXTENSAO_COLECAO
    if max_x < oeste or min_x > leste or max_y < sul or min_y > norte:
        raise ValueError(
            f"O polígono da camada '{nome}' fica fora da área coberta pela coleção "
            f"CBERS-4A WPM do INPE (extensão em graus: "
            f"{min_x:.4f}, {min_y:.4f} a {max_x:.4f}, {max_y:.4f}). Confira o SRC da camada."
        )


def preparar_poligono(geometrias_wkt: list[str], srs_wkt: str | None, nome: str) -> Poligono:
    if not srs_wkt:
        raise ValueError(
            f"A camada '{nome}' não tem sistema de coordenadas definido. Defina o SRC da camada "
            "(Propriedades da camada › Fonte) e tente de novo."
        )
    poligonos, ignoradas, corrigidas = [], 0, 0
    for wkt in geometrias_wkt:
        geometria = ogr.CreateGeometryFromWkt(wkt)
        if geometria is None:
            ignoradas += 1
            continue
        geometria.FlattenTo2D()
        # MultiSurface/CurvePolygon (comuns em GeoPackage) viram polígonos lineares.
        geometria = geometria.GetLinearGeometry()
        partes, n = _separar(geometria)
        ignoradas += n
        for parte in partes:
            validos, corrigido = _validos(parte)
            poligonos += validos
            corrigidas += corrigido
    if not poligonos:
        raise ValueError(f"A camada '{nome}' não tem polígonos.")

    juntos = ogr.Geometry(ogr.wkbMultiPolygon)
    for poligono in poligonos:
        juntos.AddGeometry(poligono)
    uniao = juntos.UnionCascaded()

    srs = _srs(srs_wkt)
    _conferir_unidades(uniao, srs, nome)
    if uniao.Transform(osr.CoordinateTransformation(srs, _srs(osr.SRS_WKT_WGS84_LAT_LONG))) != 0:
        raise ValueError(
            f"Não foi possível converter o polígono da camada '{nome}' do SRC {srs.GetName()} para "
            "WGS 84 (EPSG:4326). Confira o SRC da camada."
        )
    _conferir_extensao(uniao, nome)

    avisos = []
    if ignoradas:
        avisos.append(f"{ignoradas} geometria(s) que não são polígonos foram ignoradas.")
    if corrigidas:
        avisos.append(f"{corrigidas} geometria(s) inválida(s) corrigida(s) antes do recorte.")
    return Poligono(uniao.ExportToWkt(), tuple(avisos))


def geometrias_do_arquivo(caminho: str, camada: str | None = None) -> tuple[list[str], str | None]:
    """WKTs e SRC de uma camada do arquivo, ou de todas (KML/KMZ: uma camada por pasta)."""
    ds = gdal.OpenEx(caminho, gdal.OF_VECTOR)
    if ds is None:
        raise ValueError(f"Não foi possível abrir o arquivo vetorial: {caminho}")
    if camada:
        camadas = [ds.GetLayerByName(camada)]
    else:
        camadas = [ds.GetLayer(i) for i in range(ds.GetLayerCount())]
    wkts, srs_wkt = [], None
    for lyr in camadas:
        srs = lyr.GetSpatialRef()
        if srs_wkt is None and srs is not None:
            srs_wkt = srs.ExportToWkt()
        wkts += [f.GetGeometryRef().ExportToIsoWkt() for f in lyr if f.GetGeometryRef() is not None]
    return wkts, srs_wkt
