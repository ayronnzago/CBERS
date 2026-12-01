import time

from qgis.core import (
    QgsProcessing,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingFeatureSourceDefinition,
    QgsProcessingOutputNumber,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterDateTime,
    QgsProcessingParameterDefinition,
    QgsProcessingParameterEnum,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterNumber,
    QgsProcessingParameterRasterDestination,
    QgsProcessingParameterString,
)
from qgis.PyQt.QtCore import QDate

from ..core.area_imagem import area_com_imagem
from ..core.estimativa import epsg_da_cena, formatar_tempo, formatar_volume, segundos, tempo_restante, volume_bytes
from ..core.gdal_ambiente import ambiente_gdal, caminho_vsicurl
from ..core.geometria import epsg_saida, epsg_sirgas
from ..core.mosaico import RESOLUCOES, conferir_resultado, recortar_mosaicar
from ..core.relatorio import CITACAO, aviso_descoberta, linha_da_cena, metadados_do_mosaico, percentual
from ..core.selecao import buscar_candidatas, candidatas_de, selecionar, todas
from ..core.stac import cena_por_id, descricao_cena
from .entrada_qgis import caminho_kml, poligono_da_fonte
from .rede import baixar_qgis, proxy_para_gdal

REFERENCIAIS = ["SIRGAS 2000", "WGS 84"]
INICIO_DA_COLECAO = QDate(2023, 3, 2)
# No diálogo do Processing (QGIS 3.34) cada setProgressText também vira uma linha no log:
# atualizar o "Restante" no máximo uma vez por minuto.
INTERVALO_PROGRESSO_S = 60

AJUDA = f"""
<p>Recorta pelo polígono e mosaica cenas CBERS-4A WPM fusionadas (RGB, 2 m) do catálogo STAC
do INPE, lendo só a parte de cada cena que cobre o polígono, e grava um GeoTIFF.</p>
<p><b>Seleção automática</b>: busca as cenas do período que tocam o polígono e escolhe o menor
número de cenas que o cobre (primeiro a de maior área com imagem; depois a que mais acrescenta;
empate: a mais recente). Onde as cenas se sobrepõem, vale a mais recente.</p>
<p><b>Nuvem máxima</b>: a % de nuvem vem da DGI/INPE, é da <i>cena inteira</i> (não do polígono)
e vem em degraus de 10 %. Cena sem informação de nuvem não é descartada. Se a DGI não
responder, segue sem filtro e avisa.</p>
<p><b>IDs das cenas</b> (avançado): se informados, substituem a seleção automática.</p>
<p><b>Resolução</b>: 2 m é a original. 4 m e 8 m leem as versões reduzidas da cena (bem menos
download), com pequeno deslocamento de posição dos pixels.</p>
<p><b>Referencial</b>: SIRGAS 2000 só troca o rótulo do sistema de coordenadas (UTM do mesmo
fuso), sem reamostrar; a diferença para o WGS 84 é inferior a 1 m, bem abaixo da precisão de
posicionamento da imagem.</p>
<p><b>Apenas estimar</b>: só registra no log as cenas, datas, volume e tempo; não baixa nada.</p>
<p><b>Volume máximo</b> (avançado): 0 = sem limite. Acima do limite, o algoritmo recusa.</p>
<p>Um pixel entra no recorte se o seu centro estiver dentro do polígono. As cenas usadas e suas
datas ficam no log e nos metadados do GeoTIFF.</p>
<p>{CITACAO}</p>
"""


def _avancado(parametro):
    parametro.setFlags(parametro.flags() | QgsProcessingParameterDefinition.Flag.FlagAdvanced)
    return parametro


class AlgoritmoRecortarMosaicar(QgsProcessingAlgorithm):
    def name(self):
        return "recortar_mosaicar"

    def displayName(self):
        return "Recortar e mosaicar cenas"

    def shortHelpString(self):
        return AJUDA

    def createInstance(self):
        return AlgoritmoRecortarMosaicar()

    def initAlgorithm(self, config=None):
        data = QgsProcessingParameterDateTime.Type.Date
        self.addParameter(QgsProcessingParameterFeatureSource(
            "INPUT", "Polígono de recorte", [QgsProcessing.SourceType.TypeVectorPolygon]))
        self.addParameter(QgsProcessingParameterDateTime(
            "DATA_INICIAL", "Data inicial", type=data, defaultValue=INICIO_DA_COLECAO))
        self.addParameter(QgsProcessingParameterDateTime(
            "DATA_FINAL", "Data final", type=data, defaultValue=QDate.currentDate()))
        self.addParameter(QgsProcessingParameterNumber(
            "NUVEM_MAXIMA", "Nuvem máxima da cena inteira (%)",
            type=QgsProcessingParameterNumber.Type.Double, minValue=0, maxValue=100, defaultValue=100))
        self.addParameter(QgsProcessingParameterEnum(
            "RESOLUCAO", "Resolução", options=[f"{r} m" for r in RESOLUCOES], defaultValue=0))
        self.addParameter(QgsProcessingParameterEnum(
            "REFERENCIAL", "Referencial da saída", options=REFERENCIAIS, defaultValue=0))
        self.addParameter(QgsProcessingParameterBoolean(
            "APENAS_ESTIMAR", "Apenas estimar (não baixar)", defaultValue=False))
        self.addParameter(_avancado(QgsProcessingParameterString(
            "CENAS", "IDs das cenas, separados por vírgula (substituem a seleção automática)",
            optional=True)))
        self.addParameter(_avancado(QgsProcessingParameterNumber(
            "VOLUME_MAXIMO_GB", "Volume máximo (GB; 0 = sem limite)",
            type=QgsProcessingParameterNumber.Type.Double, minValue=0, defaultValue=0)))
        self.addParameter(QgsProcessingParameterRasterDestination("OUTPUT", "Mosaico CBERS-4A"))
        self.addOutput(QgsProcessingOutputNumber("SEM_IMAGEM", "Fração do polígono sem imagem (0 a 1)"))

    def processAlgorithm(self, parameters, context, feedback):
        try:
            return self._executar(parameters, context, feedback)
        except (RuntimeError, ValueError) as erro:
            if feedback.isCanceled():
                return {}
            raise QgsProcessingException(str(erro)) from erro

    def _executar(self, parameters, context, feedback):
        poligono = self._poligono(parameters, context)
        for aviso in poligono.avisos:
            feedback.pushWarning(aviso)
        wkt = poligono.wkt
        resolucao = RESOLUCOES[self.parameterAsEnum(parameters, "RESOLUCAO", context)]

        def baixar(url):
            return baixar_qgis(url, feedback)

        with ambiente_gdal(*proxy_para_gdal()):
            selecao = self._selecionar(parameters, context, feedback, wkt, baixar)
            # O mosaico pinta na ordem: da mais antiga para a mais recente, que fica por cima.
            caminhos = [caminho_vsicurl(c.cena.url_imagem) for c in reversed(selecao.escolhidas)]
            volume = sum(volume_bytes(c, wkt, resolucao) for c in caminhos)
            feedback.pushInfo(f"Volume estimado: {formatar_volume(volume)}; tempo estimado: "
                              f"{formatar_tempo(segundos(volume))} (aproximado).")
            if self.parameterAsBool(parameters, "APENAS_ESTIMAR", context):
                feedback.pushInfo("Apenas estimativa: nada foi baixado.")
                return {}
            self._conferir_limite(parameters, context, volume)

            epsg = epsg_saida({epsg_da_cena(c) for c in caminhos}, wkt)
            em_sirgas = self.parameterAsEnum(parameters, "REFERENCIAL", context) == 0
            rotulo = epsg_sirgas(epsg) if em_sirgas else None
            saida = self.parameterAsOutputLayer(parameters, "OUTPUT", context)
            feedback.pushInfo(f"Baixando e recortando; EPSG de saída: {rotulo or epsg}.")
            recortar_mosaicar(caminhos, wkt, epsg, resolucao, saida, rotulo,
                              self._progresso(feedback, segundos(volume)),
                              metadados_do_mosaico(selecao.escolhidas, resolucao))
            sem_imagem = self._sem_imagem(saida, wkt, feedback)
        feedback.pushInfo(CITACAO)
        return {"OUTPUT": saida, "SEM_IMAGEM": sem_imagem}

    def _sem_imagem(self, saida, wkt, feedback):
        """% sem imagem do resultado. Resultado todo vazio é apagado (ValueError sobe);
        falha só nesta conta vira aviso, sem derrubar um mosaico já gravado."""
        try:
            fracao = conferir_resultado(saida, wkt)
        except (RuntimeError, MemoryError) as erro:
            feedback.pushWarning(f"Não foi possível calcular a % sem imagem dentro do polígono: {erro}")
            return None
        feedback.pushInfo(f"Sem imagem dentro do polígono: {percentual(fracao)}.")
        return fracao

    def _poligono(self, parameters, context):
        fonte = self.parameterAsSource(parameters, "INPUT", context)
        if fonte is None:
            raise QgsProcessingException(self.invalidSourceError(parameters, "INPUT"))
        camada = self.parameterAsVectorLayer(parameters, "INPUT", context)
        definicao = parameters["INPUT"]
        so_selecionadas = (isinstance(definicao, QgsProcessingFeatureSourceDefinition)
                           and definicao.selectedFeaturesOnly)
        # KML/KMZ: o QGIS abre só uma pasta; o plugin lê todas (salvo "só feições selecionadas").
        kml = None if so_selecionadas else caminho_kml(camada)
        return poligono_da_fonte(fonte, camada.name() if camada else "entrada", kml)

    def _selecionar(self, parameters, context, feedback, wkt, baixar):
        def area_de(cena):
            try:
                return area_com_imagem(caminho_vsicurl(cena.url_imagem), wkt)
            except RuntimeError as erro:
                raise RuntimeError(f"Cena {descricao_cena(cena)}: {erro}") from erro

        texto_ids = self.parameterAsString(parameters, "CENAS", context)
        ids = [i.strip() for i in texto_ids.split(",") if i.strip()]
        if ids:
            candidatas, avisos = candidatas_de([cena_por_id(i, baixar) for i in ids], wkt, baixar, area_de)
        else:
            inicio = self.parameterAsDateTime(parameters, "DATA_INICIAL", context).date().toPyDate()
            fim = self.parameterAsDateTime(parameters, "DATA_FINAL", context).date().toPyDate()
            if inicio > fim:
                raise ValueError("A data inicial é posterior à data final.")
            feedback.pushInfo(f"Buscando cenas de {inicio:%d/%m/%Y} a {fim:%d/%m/%Y}…")
            candidatas, avisos = buscar_candidatas(wkt, inicio, fim, baixar, area_de)
            if not candidatas:
                raise ValueError("Nenhuma cena encontrada para este polígono e período.")
        for aviso in avisos:
            feedback.pushWarning(aviso)
        for candidata in candidatas:
            if not candidata.area_wkt:
                feedback.pushWarning(
                    f"Cena {descricao_cena(candidata.cena)} descartada: sem dados dentro do polígono.")

        if ids:
            selecao = todas(candidatas, wkt)
        else:
            nuvem_maxima = self.parameterAsDouble(parameters, "NUVEM_MAXIMA", context)
            selecao = selecionar(candidatas, wkt, nuvem_maxima)
        if not selecao.escolhidas:
            raise ValueError("Nenhuma cena com imagem dentro do polígono no período e na nuvem escolhidos.")
        feedback.pushInfo(f"{len(selecao.escolhidas)} cena(s) usada(s):")
        for candidata in selecao.escolhidas:
            feedback.pushInfo(f"  {linha_da_cena(candidata)}")
        aviso = aviso_descoberta(selecao.descoberta)
        if aviso:
            feedback.pushWarning(aviso)
        return selecao

    def _conferir_limite(self, parameters, context, volume):
        limite_gb = self.parameterAsDouble(parameters, "VOLUME_MAXIMO_GB", context)
        if limite_gb and volume > limite_gb * 1024**3:
            raise ValueError(
                f"Volume estimado de {formatar_volume(volume)} ({formatar_tempo(segundos(volume))}) "
                f"acima do limite de {limite_gb:g} GB. Use 4 m ou 8 m, reduza o polígono ou aumente "
                "'Volume máximo (GB)' nos parâmetros avançados."
            )

    def _progresso(self, feedback, estimativa_s):
        inicio = time.time()
        ultimo_aviso = inicio - INTERVALO_PROGRESSO_S

        def progresso(fracao):
            nonlocal ultimo_aviso
            feedback.setProgress(100 * fracao)
            agora = time.time()
            if agora - ultimo_aviso >= INTERVALO_PROGRESSO_S:
                ultimo_aviso = agora
                restante = tempo_restante(agora - inicio, fracao)
                feedback.setProgressText(
                    f"Restante: {formatar_tempo(restante if restante is not None else estimativa_s)}")
            return not feedback.isCanceled()

        return progresso
