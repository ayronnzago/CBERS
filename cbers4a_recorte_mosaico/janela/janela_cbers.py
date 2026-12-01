"""Janela não modal: busca e seleção de cenas, estimativa das marcadas e execução do algoritmo."""

import time
from functools import partial

from qgis.core import (
    QgsApplication,
    QgsMapLayerProxyModel,
    QgsProcessingAlgRunnerTask,
    QgsProcessingContext,
    QgsProcessingFeatureSourceDefinition,
    QgsProcessingFeedback,
    QgsProject,
    QgsRasterLayer,
    QgsTask,
    QgsVectorLayerSelectedFeatureSource,
)
from qgis.gui import QgsFileWidget, QgsMapLayerComboBox
from qgis.PyQt.QtCore import QDate, QSize, Qt
from qgis.PyQt.QtGui import QIcon, QPixmap
from qgis.PyQt.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
)

from ..core.area_imagem import area_com_imagem
from ..core.estimativa import (
    formatar_tempo,
    formatar_volume,
    precisa_confirmar,
    segundos,
    tempo_restante,
    volume_bytes,
)
from ..core.gdal_ambiente import ambiente_gdal, caminho_vsicurl
from ..core.geometria import bbox, filtrar_que_intersectam
from ..core.nuvem import descricao_nuvem
from ..core.mosaico import RESOLUCOES
from ..core.relatorio import CITACAO, aviso_descoberta, percentual, texto_confirmacao
from ..core.selecao import candidatas_de, selecionar
from ..core.stac import buscar_cenas, descricao_cena
from ..processamento.entrada_qgis import caminho_kml, poligono_da_fonte
from ..processamento.rede import baixar_qgis, proxy_para_gdal

TITULO = "CBERS-4A Recorte e Mosaico"
INICIO_DA_COLECAO = QDate(2023, 3, 2)
TAMANHO_MINIATURA = 96
PAPEL_CANDIDATA = Qt.ItemDataRole.UserRole
ALGORITMO = "cbers:recortar_mosaicar"
REFERENCIAIS = ("SIRGAS 2000", "WGS 84")
# O rótulo "Restante" da janela não vai para log nenhum: pode atualizar com frequência.
INTERVALO_RESTANTE_S = 5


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
        "wkt": wkt,
    }


def _estimar_em_segundo_plano(_tarefa, url, wkt, proxy):
    """Volume de uma cena nas três resoluções (só o cabeçalho é lido)."""
    with ambiente_gdal(*proxy):
        return {r: volume_bytes(caminho_vsicurl(url), wkt, r) for r in RESOLUCOES}


class FeedbackJanela(QgsProcessingFeedback):
    """Guarda o último erro do algoritmo para mostrar na janela."""

    def __init__(self):
        super().__init__()
        self.erro = ""

    def reportError(self, error, fatalError=False):
        self.erro = error
        super().reportError(error, fatalError)


class JanelaCbers(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(TITULO)
        self.setModal(False)
        self._encerrada = False
        self._tarefa_busca = None
        self._tarefas_miniaturas = {}
        self._tarefas_estimativa = {}
        # Cada busca ganha um número: resultados atrasados de uma busca anterior são descartados.
        self._busca_n = 0
        self._volumes = {}  # id da cena -> {resolução: bytes}, da busca atual
        self._wkt = None
        self._entrada = None  # INPUT do algoritmo, fixado na busca
        self._tarefa_execucao = None
        self._feedback = None
        self._contexto = None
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

        self._lista.itemChanged.connect(self._ao_marcar)

        self._resolucoes, linha_resolucao = self._grupo_de_opcoes([f"{r} m" for r in RESOLUCOES])
        self._referenciais, linha_referencial = self._grupo_de_opcoes(REFERENCIAIS)
        self._saida = QgsFileWidget()
        self._saida.setStorageMode(QgsFileWidget.StorageMode.SaveFile)
        self._saida.setFilter("GeoTIFF (*.tif)")
        self._saida.lineEdit().setPlaceholderText("[Salvar em camada temporária]")
        execucao = QFormLayout()
        execucao.addRow("Resolução:", linha_resolucao)
        execucao.addRow("Referencial:", linha_referencial)
        execucao.addRow("Saída:", self._saida)

        self._progresso = QProgressBar()
        self._progresso.setRange(0, 100)
        self._restante = QLabel()
        self._botao_executar = QPushButton("Executar")
        self._botao_executar.clicked.connect(self._executar)
        self._botao_cancelar = QPushButton("Cancelar")
        self._botao_cancelar.setEnabled(False)
        self._botao_cancelar.clicked.connect(self._cancelar_execucao)
        rodape = QHBoxLayout()
        rodape.addWidget(self._progresso, 1)
        rodape.addWidget(self._restante)
        rodape.addWidget(self._botao_cancelar)
        rodape.addWidget(self._botao_executar)

        layout = QVBoxLayout(self)
        layout.addLayout(formulario)
        layout.addWidget(self._situacao)
        layout.addWidget(self._lista, 1)
        layout.addWidget(self._avisos)
        layout.addLayout(execucao)
        layout.addLayout(rodape)
        layout.addWidget(QLabel(CITACAO))
        self.resize(760, 680)
        self._atualizar_totais()

    def _grupo_de_opcoes(self, rotulos):
        """Botões de opção numa linha; o id de cada botão é o seu índice e o primeiro vem marcado."""
        grupo = QButtonGroup(self)
        linha = QHBoxLayout()
        for indice, rotulo in enumerate(rotulos):
            botao = QRadioButton(rotulo)
            botao.setChecked(indice == 0)
            grupo.addButton(botao, indice)
            linha.addWidget(botao)
        return grupo, linha

    # ---- busca ----

    def _poligono(self):
        """Polígono pronto e o INPUT equivalente para o algoritmo."""
        camada = self._camada.currentLayer()
        if camada is None:
            raise ValueError("Escolha uma camada de polígonos.")
        if self._so_selecionadas.isChecked():
            if camada.selectedFeatureCount() == 0:
                raise ValueError(f"Nenhuma feição selecionada na camada '{camada.name()}'.")
            poligono = poligono_da_fonte(QgsVectorLayerSelectedFeatureSource(camada), camada.name(), None)
            return poligono, QgsProcessingFeatureSourceDefinition(camada.id(), True)
        return poligono_da_fonte(camada, camada.name(), caminho_kml(camada)), camada

    def _buscar(self):
        inicio, fim = self._inicio.date().toPyDate(), self._fim.date().toPyDate()
        if inicio > fim:
            self._situacao.setText("A data inicial é posterior à data final.")
            return
        try:
            poligono, self._entrada = self._poligono()
        except ValueError as erro:
            self._situacao.setText(str(erro))
            return
        self._cancelar_tarefas()
        self._busca_n += 1
        self._volumes.clear()
        self._wkt = None
        self._lista.clear()
        self._atualizar_totais()
        self._avisos.setText("\n".join(poligono.avisos))
        self._situacao.setText(f"Buscando cenas de {inicio:%d/%m/%Y} a {fim:%d/%m/%Y}…")
        self._botao_buscar.setEnabled(False)
        tarefa = QgsTask.fromFunction(
            "CBERS: buscar cenas", _buscar_em_segundo_plano, poligono.wkt, inicio, fim,
            self._nuvem.value(), proxy_para_gdal(), on_finished=partial(self._ao_buscar, self._busca_n),
        )
        tarefa.progressChanged.connect(self._ao_progresso_busca)
        self._tarefa_busca = tarefa
        QgsApplication.taskManager().addTask(tarefa)

    def _ao_progresso_busca(self, valor):
        if not self._encerrada and valor > 0:
            self._situacao.setText(f"Lendo a área com imagem de cada cena… {valor:.0f} %")

    def _ao_buscar(self, busca_n, excecao, resultado=None):
        if self._encerrada or busca_n != self._busca_n:
            return
        self._tarefa_busca = None
        self._botao_buscar.setEnabled(True)
        if resultado is None:
            if not isinstance(excecao, BuscaCancelada):
                self._situacao.setText(f"Não foi possível buscar as cenas no INPE: {excecao or 'tarefa cancelada'}")
            return
        self._mostrar(resultado)

    def _mostrar(self, resultado):
        self._wkt = resultado["wkt"]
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
        self._estimar_marcadas()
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
            on_finished=partial(self._ao_baixar_miniatura, self._busca_n, item, candidata.cena.id),
        )
        self._tarefas_miniaturas[candidata.cena.id] = tarefa
        QgsApplication.taskManager().addTask(tarefa)

    def _ao_baixar_miniatura(self, busca_n, item, id_cena, excecao, conteudo=None):
        # O item de uma busca anterior já foi apagado da lista.
        if self._encerrada or busca_n != self._busca_n:
            return
        self._tarefas_miniaturas.pop(id_cena, None)
        imagem = QPixmap()
        if conteudo and imagem.loadFromData(conteudo):
            item.setIcon(QIcon(imagem.scaled(TAMANHO_MINIATURA, TAMANHO_MINIATURA,
                                             Qt.AspectRatioMode.KeepAspectRatio)))

    # ---- estimativa (só das marcadas, sob demanda) ----

    def _marcadas(self):
        itens = (self._lista.item(i) for i in range(self._lista.count()))
        return [item.data(PAPEL_CANDIDATA) for item in itens
                if item.checkState() == Qt.CheckState.Checked and item.flags() & Qt.ItemFlag.ItemIsEnabled]

    def _ao_marcar(self, _item):
        self._estimar_marcadas()

    def _estimar_marcadas(self):
        for candidata in self._marcadas():
            id_cena = candidata.cena.id
            if id_cena in self._volumes or id_cena in self._tarefas_estimativa:
                continue
            tarefa = QgsTask.fromFunction(
                "CBERS: estimar volume", _estimar_em_segundo_plano, candidata.cena.url_imagem,
                self._wkt, proxy_para_gdal(), on_finished=partial(self._ao_estimar, self._busca_n, id_cena),
            )
            self._tarefas_estimativa[id_cena] = tarefa
            QgsApplication.taskManager().addTask(tarefa)
        self._atualizar_totais()

    def _ao_estimar(self, busca_n, id_cena, excecao, volumes=None):
        # O volume de uma busca anterior é de outro polígono: não pode entrar no cache.
        if self._encerrada or busca_n != self._busca_n:
            return
        self._tarefas_estimativa.pop(id_cena, None)
        if volumes is not None:
            self._volumes[id_cena] = volumes
        else:
            self._situacao.setText(f"Não foi possível estimar o volume de {id_cena}: {excecao}")
        self._atualizar_totais()

    def _totais(self, marcadas):
        """{resolução: bytes} das marcadas, ou None se alguma ainda está sendo calculada."""
        if any(c.cena.id not in self._volumes for c in marcadas):
            return None
        return {r: sum(self._volumes[c.cena.id][r] for c in marcadas) for r in RESOLUCOES}

    def _atualizar_totais(self):
        marcadas = self._marcadas()
        totais = self._totais(marcadas) if marcadas else None
        for indice, resolucao in enumerate(RESOLUCOES):
            botao = self._resolucoes.button(indice)
            if not marcadas:
                botao.setText(f"{resolucao} m")
            elif totais is None:
                botao.setText(f"{resolucao} m (calculando…)")
            else:
                volume = totais[resolucao]
                botao.setText(f"{resolucao} m ({formatar_volume(volume)}, "
                              f"{formatar_tempo(segundos(volume))} aprox.)")

    # ---- execução ----

    def _executar(self):
        marcadas = self._marcadas()
        if not marcadas:
            self._situacao.setText("Marque ao menos uma cena.")
            return
        totais = self._totais(marcadas)
        if totais is None:
            self._situacao.setText("Aguarde o cálculo da estimativa das cenas marcadas.")
            return
        indice = self._resolucoes.checkedId()
        volume = totais[RESOLUCOES[indice]]
        tempo = segundos(volume)
        if precisa_confirmar(tempo):
            resposta = QMessageBox.question(self, "Seguir?", texto_confirmacao(marcadas, volume, tempo))
            if resposta != QMessageBox.StandardButton.Yes:
                return
        caminho = self._saida.filePath().strip()
        parametros = {
            "INPUT": self._entrada,
            "CENAS": ",".join(c.cena.id for c in marcadas),
            "RESOLUCAO": indice,
            "REFERENCIAL": self._referenciais.checkedId(),
            "APENAS_ESTIMAR": False,
            "VOLUME_MAXIMO_GB": 0,  # a janela já confirmou com o usuário
            "OUTPUT": caminho or "TEMPORARY_OUTPUT",
        }
        algoritmo = QgsApplication.processingRegistry().createAlgorithmById(ALGORITMO)
        self._contexto = QgsProcessingContext()
        self._contexto.setProject(QgsProject.instance())
        self._feedback = FeedbackJanela()
        self._feedback.progressChanged.connect(self._ao_progresso_execucao)
        self._inicio_execucao = time.time()
        self._ultimo_restante = 0.0
        self._estimativa_s = tempo
        self._temporaria = not caminho
        self._resolucao = RESOLUCOES[indice]
        self._tarefa_execucao = QgsProcessingAlgRunnerTask(algoritmo, parametros, self._contexto, self._feedback)
        self._tarefa_execucao.executed.connect(self._ao_terminar)
        self._travar(True)
        self._progresso.setValue(0)
        self._restante.setText(f"Restante: {formatar_tempo(tempo)}")
        self._situacao.setText("Baixando e recortando as cenas…")
        QgsApplication.taskManager().addTask(self._tarefa_execucao)

    def _travar(self, rodando):
        for campo in (self._camada, self._so_selecionadas, self._inicio, self._fim, self._nuvem,
                      self._botao_buscar, self._lista, self._saida, self._botao_executar):
            campo.setEnabled(not rodando)
        for botao in self._resolucoes.buttons() + self._referenciais.buttons():
            botao.setEnabled(not rodando)
        self._botao_cancelar.setEnabled(rodando)

    def _ao_progresso_execucao(self, valor):
        if self._encerrada:
            return
        self._progresso.setValue(int(valor))
        agora = time.time()
        if agora - self._ultimo_restante >= INTERVALO_RESTANTE_S:
            self._ultimo_restante = agora
            restante = tempo_restante(agora - self._inicio_execucao, valor / 100)
            if restante is None:
                restante = self._estimativa_s
            self._restante.setText(f"Restante: {formatar_tempo(restante)}")

    def _cancelar_execucao(self):
        if self._feedback is not None:
            self._feedback.cancel()
            self._situacao.setText("Cancelando…")

    def _ao_terminar(self, sucesso, resultados):
        self._tarefa_execucao = None
        if self._encerrada:
            return
        self._travar(False)
        self._restante.clear()
        # Se o algoritmo devolveu a saída, ela vale, mesmo que Cancelar tenha chegado depois.
        saida = resultados.get("OUTPUT") if sucesso else None
        if not saida:
            self._progresso.setValue(0)
            if self._feedback.isCanceled():
                self._situacao.setText("Processamento cancelado.")
            else:
                self._situacao.setText(f"Falha no processamento: {self._feedback.erro or 'erro desconhecido'}")
            return
        camada = QgsRasterLayer(saida, f"CBERS-4A WPM {self._resolucao} m")
        QgsProject.instance().addMapLayer(camada)
        sem_imagem = resultados.get("SEM_IMAGEM")
        texto = "não calculada" if sem_imagem is None else percentual(sem_imagem)
        self._situacao.setText(f"Concluído. Sem imagem dentro do polígono: {texto}.")
        if self._temporaria:
            self._avisar_temporaria()

    @staticmethod
    def _avisar_temporaria():
        from qgis.utils import iface

        if iface is not None:
            iface.messageBar().pushWarning(
                "CBERS", "O mosaico foi salvo numa camada temporária, que será apagada ao fechar o QGIS. "
                "Use Exportar › Salvar como… para guardá-lo.")

    def closeEvent(self, evento):
        if self._tarefa_execucao is not None and not self._encerrada:
            resposta = QMessageBox.question(self, "Cancelar?", "Há um processamento em andamento. Cancelar?")
            if resposta != QMessageBox.StandardButton.Yes:
                evento.ignore()
                return
            self._cancelar_execucao()
        super().closeEvent(evento)

    # ---- encerramento ----

    def _cancelar_tarefas(self):
        tarefas = list(self._tarefas_miniaturas.values()) + list(self._tarefas_estimativa.values())
        if self._tarefa_busca is not None:
            tarefas.append(self._tarefa_busca)
        for tarefa in tarefas:
            try:
                tarefa.cancel()
            except RuntimeError:
                pass  # a tarefa já terminou e o objeto C++ foi apagado
        self._tarefas_miniaturas.clear()
        self._tarefas_estimativa.clear()
        self._tarefa_busca = None

    def encerrar(self):
        self._encerrada = True
        self._cancelar_tarefas()
        self._cancelar_execucao()
        self.close()
        self.deleteLater()
