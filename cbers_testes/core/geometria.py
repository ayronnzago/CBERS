"""Operações geométricas sobre o polígono do usuário e as cenas.

Todo WKT de entrada está em EPSG:4326, na ordem lon/lat.
"""

import json

from osgeo import ogr, osr

from .stac import Cena

EPSG_WGS_UTM_SUL = range(32718, 32726)
# SIRGAS 2000 / UTM sul: mesmos fusos 18 a 25, códigos 31978 a 31985.
DESLOCAMENTO_SIRGAS = 32718 - 31978


def _srs(epsg: int) -> osr.SpatialReference:
    srs = osr.SpatialReference()
    srs.ImportFromEPSG(epsg)
    # Sem isso o GDAL 3 usa lat/lon para o EPSG:4326 e troca os eixos.
    srs.SetAxisMappingStrategy(osr.OAMS_TRADITIONAL_GIS_ORDER)
    return srs


def _geometria_cena(cena: Cena) -> ogr.Geometry:
    return ogr.CreateGeometryFromJson(json.dumps(cena.geometria))


def _zona_utm(lon: float) -> int:
    return int((lon + 180) // 6) + 1


def _area_utm(geometria: ogr.Geometry, epsg: int) -> float:
    projetada = geometria.Clone()
    projetada.Transform(osr.CoordinateTransformation(_srs(4326), _srs(epsg)))
    return projetada.GetArea()


def _epsg_do_centroide(geometria: ogr.Geometry) -> int:
    return 32700 + _zona_utm(geometria.Centroid().GetX())


def bbox(poligono_wkt: str) -> tuple[float, float, float, float]:
    min_x, max_x, min_y, max_y = ogr.CreateGeometryFromWkt(poligono_wkt).GetEnvelope()
    return (min_x, min_y, max_x, max_y)


def filtrar_que_intersectam(cenas: list[Cena], poligono_wkt: str) -> list[Cena]:
    poligono = ogr.CreateGeometryFromWkt(poligono_wkt)
    return [c for c in cenas if _geometria_cena(c).Intersects(poligono)]


def cobertura_real(area_wkt: str, poligono_wkt: str) -> float:
    """Fração do polígono dentro da área dada (ambos em 4326); área vazia ("") dá 0."""
    if not area_wkt:
        return 0.0
    poligono = ogr.CreateGeometryFromWkt(poligono_wkt)
    epsg = _epsg_do_centroide(poligono)
    comum = ogr.CreateGeometryFromWkt(area_wkt).Intersection(poligono)
    return _area_utm(comum, epsg) / _area_utm(poligono, epsg)


def cobertura(cena: Cena, poligono_wkt: str) -> float:
    return cobertura_real(_geometria_cena(cena).ExportToWkt(), poligono_wkt)


def epsg_saida(epsgs_cenas: set[int], poligono_wkt: str) -> int:
    if len(epsgs_cenas) == 1:
        return next(iter(epsgs_cenas))
    poligono = ogr.CreateGeometryFromWkt(poligono_wkt)
    epsg_area = _epsg_do_centroide(poligono)

    def area_no_fuso(epsg: int) -> float:
        lon_oeste = -180 + 6 * (epsg - 32700 - 1)
        faixa = ogr.CreateGeometryFromWkt(
            f"POLYGON(({lon_oeste} -90, {lon_oeste + 6} -90, {lon_oeste + 6} 90, "
            f"{lon_oeste} 90, {lon_oeste} -90))"
        )
        return _area_utm(faixa.Intersection(poligono), epsg_area)

    # Ordenar antes do max faz o empate ficar com o menor EPSG (o fuso mais a oeste).
    return max(sorted(epsgs_cenas), key=area_no_fuso)


def epsg_sirgas(epsg_wgs: int) -> int:
    if epsg_wgs not in EPSG_WGS_UTM_SUL:
        raise ValueError(f"EPSG {epsg_wgs} não é UTM sul WGS 84 dos fusos 18 a 25.")
    return epsg_wgs - DESLOCAMENTO_SIRGAS
