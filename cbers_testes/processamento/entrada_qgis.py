"""Leitura do polígono de entrada a partir de uma camada/fonte do QGIS."""

from qgis.core import QgsCoordinateReferenceSystem, QgsProviderRegistry

from ..core.entrada import Poligono, geometrias_do_arquivo, preparar_poligono

EXTENSOES_KML = (".kml", ".kmz")


def caminho_kml(camada) -> str | None:
    """Caminho do arquivo se a camada vem de um KML/KMZ (o QGIS abre só uma pasta dele)."""
    if camada is None or camada.providerType() != "ogr":
        return None
    caminho = QgsProviderRegistry.instance().decodeUri("ogr", camada.source()).get("path", "")
    return caminho if caminho.lower().endswith(EXTENSOES_KML) else None


def poligono_da_fonte(fonte, nome: str, caminho_kml_arquivo: str | None) -> Poligono:
    """Polígono pronto (4326, válido, dissolvido); KML/KMZ usa todas as pastas do arquivo."""
    if caminho_kml_arquivo:
        return preparar_poligono(*geometrias_do_arquivo(caminho_kml_arquivo), nome)
    crs = fonte.sourceCrs()
    srs_wkt = crs.toWkt(QgsCoordinateReferenceSystem.WktVariant.WKT_PREFERRED_GDAL) if crs.isValid() else None
    wkts = [f.geometry().asWkt() for f in fonte.getFeatures() if f.hasGeometry()]
    return preparar_poligono(wkts, srs_wkt, nome)
