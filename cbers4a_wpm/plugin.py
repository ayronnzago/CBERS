try:
    from qgis.PyQt.QtWidgets import QAction
except ImportError:
    # No Qt6 o QAction mudou para QtGui.
    from qgis.PyQt.QtGui import QAction

from qgis.core import QgsApplication
from qgis.PyQt.QtGui import QIcon

from . import CAMINHO_ICONE
from .janela.janela_cbers import JanelaCbers
from .processamento.provedor import ProvedorCbers

NOME = "CBERS-4A Recorte e Mosaico"
MENU = "&" + NOME


class CbersPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.acao = None
        self.provedor = None
        self.janela = None

    def initGui(self):
        self.provedor = ProvedorCbers()
        QgsApplication.processingRegistry().addProvider(self.provedor)
        self.acao = QAction(QIcon(CAMINHO_ICONE), NOME, self.iface.mainWindow())
        self.acao.triggered.connect(self.run)
        self.iface.addToolBarIcon(self.acao)
        self.iface.addPluginToMenu(MENU, self.acao)
        # Ao fechar o QGIS, cancela as tarefas da janela antes que ela seja destruída.
        QgsApplication.instance().aboutToQuit.connect(self._encerrar_janela)

    def _encerrar_janela(self):
        if self.janela is not None:
            self.janela.encerrar()
            self.janela = None

    def unload(self):
        try:
            QgsApplication.instance().aboutToQuit.disconnect(self._encerrar_janela)
        except (TypeError, RuntimeError):
            pass  # já desligado
        self._encerrar_janela()
        if self.provedor is not None:
            QgsApplication.processingRegistry().removeProvider(self.provedor)
            self.provedor = None
        if self.acao is not None:
            self.iface.removePluginMenu(MENU, self.acao)
            self.iface.removeToolBarIcon(self.acao)
            self.acao.deleteLater()
            self.acao = None

    def run(self):
        if self.janela is None:
            self.janela = JanelaCbers(self.iface.mainWindow())
        self.janela.show()
        self.janela.raise_()
        self.janela.activateWindow()
