try:
    from qgis.PyQt.QtWidgets import QAction
except ImportError:
    # No Qt6 o QAction mudou para QtGui.
    from qgis.PyQt.QtGui import QAction

from qgis.core import Qgis, QgsApplication

from .processamento.provedor import ProvedorCbers

NOME = "CBERS-4A WPM (INPE)"
MENU = "&" + NOME


class CbersPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.acao = None
        self.provedor = None

    def initGui(self):
        self.provedor = ProvedorCbers()
        QgsApplication.processingRegistry().addProvider(self.provedor)
        self.acao = QAction(NOME, self.iface.mainWindow())
        self.acao.triggered.connect(self.run)
        self.iface.addToolBarIcon(self.acao)
        self.iface.addPluginToMenu(MENU, self.acao)

    def unload(self):
        if self.provedor is not None:
            QgsApplication.processingRegistry().removeProvider(self.provedor)
            self.provedor = None
        if self.acao is not None:
            self.iface.removePluginMenu(MENU, self.acao)
            self.iface.removeToolBarIcon(self.acao)
            self.acao.deleteLater()
            self.acao = None

    def run(self):
        self.iface.messageBar().pushMessage(
            "CBERS", "plugin carregado", level=Qgis.MessageLevel.Info
        )
