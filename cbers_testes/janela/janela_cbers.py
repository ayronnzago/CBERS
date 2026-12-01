"""Janela não modal: polígono, período e nuvem → busca, seleção automática e lista de cenas."""

from functools import partial

from qgis.core import (
    QgsApplication,
    QgsMapLayerProxyModel,
    QgsTask,
    QgsVectorLayerSelectedFeatureSource,
)
from qgis.gui import QgsMapLayerComboBox
from qgis.PyQt.QtCore import QDate, QSize, Qt
from qgis.PyQt.QtGui import QIcon, QPixmap
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from ..core.area_imagem import area_com_imagem
from ..core.gdal_ambiente import ambiente_gdal, caminho_vsicurl
from ..core.geometria import bbox, filtrar_que_intersectam
from ..core.nuvem import descricao_nuvem
from ..core.relatorio import CITACAO, aviso_descoberta
from ..core.selecao import candidatas_de, selecionar
from ..core.stac import buscar_cenas, descricao_cena
from ..processamento.entrada_qgis import caminho_kml, poligono_da_fonte
from ..processamento.rede import baixar_qgis, proxy_para_gdal

TITULO = "CBERS-4A WPM (INPE)"
INICIO_DA_COLECAO = QDate(2023, 3, 2)
TAMANHO_MINIATURA = 96
PAPEL_CANDIDATA = Qt.ItemDataRole.UserRole


class BuscaCancelada(RuntimeError):
    pass


def _buscar_em_segundo_plano(tarefa, wkt, inicio, fim, nuvem_maxima, proxy):
    """Roda numa QgsTask: nada de interface aqui."""

    def parar_se_cancelada():
        if tarefa.isCanceled():
            raise BuscaCancelada("Busca cancelada.")

    def baixar(url):
        parar_se_cancelada()
        return baixar_qgis(url)

    cenas = filtrar_que_intersectam(buscar_cenas(bbox(wkt), inicio, fim, baixar), wkt)
    erros = []
    feitas = 0

    def area_de(cena):
        nonlocal feitas
        parar_se_cancelada()
        try:
            return area_com_imagem(caminho_vsicurl(cena.url_imagem), wkt)
        except RuntimeError as erro:
            # Uma cena ilegível não derruba a busca: fica sem área e o usuário é avisado.
            erros.append(f"Cena {descricao_cena(cena)}: {erro}")
            return ""
        finally:
            feitas += 1
            tarefa.setProgress(100 * feitas / max(len(cenas), 1))

    with ambiente_gdal(*proxy):
        candidatas, avisos = candidatas_de(cenas, wkt, baixar, area_de)
    return {
        "candidatas": candidatas,
        "selecao": selecionar(candidatas, wkt, nuvem_maxima),
        "avisos": avisos + erros,
    }


class JanelaCbers(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(TITULO)
        self.setModal(False)
        self._encerrada = False
        self._tarefa_busca = None
        self._tarefas_miniaturas = {}
        self._montar()

    def _montar(self):
        self._camada = QgsMapLayerComboBox()
        self._camada.setFilters(QgsMapLayerProxyModel.Filter.PolygonLayer)
        self._so_selecionadas = QCheckBox("Só feições selecionadas")
        self._inicio = QDateEdit(INICIO_DA_COLECAO)
        self._fim = QDateEdit(QDate.currentDate())
        for campo in (self._inicio, self._fim):
            campo.setCalendarPopup(True)
            campo.setDisplayFormat("dd/MM/yyyy")
        self._nuvem = QSpinBox()
        self._nuvem.setRange(0, 100)
        self._nuvem.setSingleStep(10)
        self._nuvem.setValue(100)
        self._nuvem.setSuffix(" %")
        self._nuvem.setToolTip("Nuvem da cena inteira (DGI/INPE), em degraus de 10 %.")
        self._botao_buscar = QPushButton("Buscar cenas")
        self._botao_buscar.clicked.connect(self._buscar)

        linha_camada = QHBoxLayout()
        linha_camada.addWidget(self._camada, 1)
        linha_camada.addWidget(self._so_selecionadas)
        linha_datas = QHBoxLayout()
        linha_datas.addWidget(self._inicio)
        linha_datas.addWidget(QLabel("até"))
        linha_datas.addWidget(self._fim)
        linha_datas.addWidget(QLabel("Nuvem máxima:"))
        linha_datas.addWidget(self._nuvem)
        linha_datas.addWidget(self._botao_buscar)
        formulario = QFormLayout()
        formulario.addRow("Polígono:", linha_camada)
        formulario.addRow("Datas:", linha_datas)

        self._lista = QListWidget()
        self._lista.setIconSize(QSize(TAMANHO_MINIATURA, TAMANHO_MINIATURA))
        self._situacao = QLabel("Escolha o polígono e o período e clique em \"Buscar cenas\".")
        self._situacao.setWordWrap(True)
        self._avisos = QLabel()
        self._avisos.setWordWrap(True)
        self._avisos.setStyleSheet("color: #a15c00;")

        layout = QVBoxLayout(self)
        layout.addLayout(formulario)
        layout.addWidget(self._situacao)
        layout.addWidget(self._lista, 1)
        layout.addWidget(self._avisos)
        layout.addWidget(QLabel(CITACAO))
        self.resize(720, 560)

    # ---- busca ----

    def _poligono(self):
        camada = self._camada.currentLayer()
        if camada is None:
            raise ValueError("Escolha uma camada de polígonos.")
        if self._so_selecionadas.isChecked():
            if camada.selectedFeatureCount() == 0:
                raise ValueError(f"Nenhuma feição selecionada na camada '{camada.name()}'.")
            return poligono_da_fonte(QgsVectorLayerSelectedFeatureSource(camada), camada.name(), None)
        return poligono_da_fonte(camada, camada.name(), caminho_kml(camada))

    def _buscar(self):
        inicio, fim = self._inicio.date().toPyDate(), self._fim.date().toPyDate()
        if inicio > fim:
            self._situacao.setText("A data inicial é posterior à data final.")
            return
        try:
            poligono = self._poligono()
        except ValueError as erro:
            self._situacao.setText(str(erro))
            return
        self._cancelar_tarefas()
        self._lista.clear()
        self._avisos.setText("\n".join(poligono.avisos))
        self._situacao.setText(f"Buscando cenas de {inicio:%d/%m/%Y} a {fim:%d/%m/%Y}…")
        self._botao_buscar.setEnabled(False)
        tarefa = QgsTask.fromFunction(
            "CBERS: buscar cenas", _buscar_em_segundo_plano, poligono.wkt, inicio, fim,
            self._nuvem.value(), proxy_para_gdal(), on_finished=self._ao_buscar,
        )
        tarefa.progressChanged.connect(self._ao_progresso_busca)
        self._tarefa_busca = tarefa
        QgsApplication.taskManager().addTask(tarefa)

    def _ao_progresso_busca(self, valor):
        if not self._encerrada and valor > 0:
            self._situacao.setText(f"Lendo a área com imagem de cada cena… {valor:.0f} %")

    def _ao_buscar(self, excecao, resultado=None):
        if self._encerrada:
            return
        self._tarefa_busca = None
        self._botao_buscar.setEnabled(True)
        if resultado is None:
            if not isinstance(excecao, BuscaCancelada):
                self._situacao.setText(f"Não foi possível buscar as cenas no INPE: {excecao or 'tarefa cancelada'}")
            return
        self._mostrar(resultado)

    def _mostrar(self, resultado):
        candidatas, selecao = resultado["candidatas"], resultado["selecao"]
        if not candidatas:
            self._situacao.setText("Nenhuma cena encontrada para este polígono e período.")
            return
        escolhidas = {c.cena.id for c in selecao.escolhidas}
        for candidata in candidatas:
            item = QListWidgetItem(self._texto(candidata))
            item.setToolTip(candidata.cena.id)
            item.setData(PAPEL_CANDIDATA, candidata)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            marcada = candidata.cena.id in escolhidas
            item.setCheckState(Qt.CheckState.Checked if marcada else Qt.CheckState.Unchecked)
            if not candidata.area_wkt:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)
            self._lista.addItem(item)
            self._baixar_miniatura(item, candidata)
        self._situacao.setText(f"{len(candidatas)} cena(s) encontrada(s); {len(escolhidas)} escolhida(s) "
                               "automaticamente (menos cenas para cobrir o polígono). Ajuste se quiser.")
        avisos = [self._avisos.text()] if self._avisos.text() else []
        avisos += resultado["avisos"]
        descoberta = aviso_descoberta(selecao.descoberta)
        if descoberta:
            avisos.append(descoberta)
        self._avisos.setText("\n".join(avisos))

    @staticmethod
    def _texto(candidata):
        if not candidata.area_wkt:
            return f"{descricao_cena(candidata.cena)} · sem imagem dentro do polígono"
        return (f"{descricao_cena(candidata.cena)} · {descricao_nuvem(candidata.nuvem)} · "
                f"cobre ~{round(candidata.cobertura * 100)} %")

    # ---- miniaturas ----

    def _baixar_miniatura(self, item, candidata):
        url = candidata.cena.url_miniatura
        if not url:
            return
        tarefa = QgsTask.fromFunction(
            "CBERS: miniatura", lambda _tarefa: baixar_qgis(url),
            on_finished=partial(self._ao_baixar_miniatura, item, candidata.cena.id),
        )
        self._tarefas_miniaturas[candidata.cena.id] = tarefa
        QgsApplication.taskManager().addTask(tarefa)

    def _ao_baixar_miniatura(self, item, id_cena, excecao, conteudo=None):
        if self._encerrada:
            return
        self._tarefas_miniaturas.pop(id_cena, None)
        imagem = QPixmap()
        if conteudo and imagem.loadFromData(conteudo):
            item.setIcon(QIcon(imagem.scaled(TAMANHO_MINIATURA, TAMANHO_MINIATURA,
                                             Qt.AspectRatioMode.KeepAspectRatio)))

    # ---- encerramento ----

    def _cancelar_tarefas(self):
        tarefas = list(self._tarefas_miniaturas.values())
        if self._tarefa_busca is not None:
            tarefas.append(self._tarefa_busca)
        for tarefa in tarefas:
            try:
                tarefa.cancel()
            except RuntimeError:
                pass  # a tarefa já terminou e o objeto C++ foi apagado
        self._tarefas_miniaturas.clear()
        self._tarefa_busca = None

    def encerrar(self):
        self._encerrada = True
        self._cancelar_tarefas()
        self.close()
        self.deleteLater()
