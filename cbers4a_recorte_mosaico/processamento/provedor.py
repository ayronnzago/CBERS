from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .. import CAMINHO_ICONE
from .algoritmo_recortar import AlgoritmoRecortarMosaicar


class ProvedorCbers(QgsProcessingProvider):
    def id(self):
        return "cbers"

    def name(self):
        return "CBERS-4A Recorte e Mosaico"

    def icon(self):
        return QIcon(CAMINHO_ICONE)

    def loadAlgorithms(self):
        self.addAlgorithm(AlgoritmoRecortarMosaicar())

    def supportedOutputRasterLayerExtensions(self):
        return ["tif"]

    def defaultRasterFileExtension(self):
        return "tif"
