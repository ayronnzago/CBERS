try:
    from qgis.PyQt.QtWidgets import QAction
except ImportError:
    # No Qt6 o QAction mudou para QtGui.
    from qgis.PyQt.QtGui import QAction

from qgis.core import Qgis

NOME = "CBERS-4A WPM (INPE)"
MENU = "&" + NOME


class CbersPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.acao = None

    def initGui(self):
        self.acao = QAction(NOME, self.iface.mainWindow())
        self.acao.triggered.connect(self.run)
        self.iface.addToolBarIcon(self.acao)
        self.iface.addPluginToMenu(MENU, self.acao)

    def unload(self):
        if self.acao is not None:
            self.iface.removePluginMenu(MENU, self.acao)
            self.iface.removeToolBarIcon(self.acao)
            self.acao.deleteLater()
            self.acao = None

    def run(self):
        self.iface.messageBar().pushMessage(
            "CBERS", "plugin carregado", level=Qgis.MessageLevel.Info
        )
