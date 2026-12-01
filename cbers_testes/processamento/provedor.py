from qgis.core import QgsProcessingProvider

from .algoritmo_recortar import AlgoritmoRecortarMosaicar


class ProvedorCbers(QgsProcessingProvider):
    def id(self):
        return "cbers"

    def name(self):
        return "CBERS-4A WPM (INPE)"

    def loadAlgorithms(self):
        self.addAlgorithm(AlgoritmoRecortarMosaicar())

    def supportedOutputRasterLayerExtensions(self):
        return ["tif"]

    def defaultRasterFileExtension(self):
        return "tif"
