"""Configuração temporária do GDAL para ler as cenas do INPE via /vsicurl/.

O estado do GDAL é compartilhado com o QGIS e com outros plugins: tudo o que é ligado
aqui é restaurado ao sair do bloco, mesmo em caso de erro.
"""

from contextlib import ExitStack, contextmanager

from osgeo import gdal, ogr, osr

OPCOES_VSICURL = {
    # Sem isso o GDAL faz ~38 requisições 404 procurando arquivos auxiliares.
    "GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR",
    # As GeoKeys das cenas divergem do registro EPSG; usar o oficial.
    "GTIFF_SRS_SOURCE": "EPSG",
    "GDAL_HTTP_MAX_RETRY": "3",
    "GDAL_HTTP_RETRY_DELAY": "2",
}
MODULOS = (gdal, ogr, osr)


@contextmanager
def ambiente_gdal(proxy: str | None = None, proxy_usuario_senha: str | None = None):
    opcoes = dict(OPCOES_VSICURL)
    if proxy:
        opcoes["GDAL_HTTP_PROXY"] = proxy
    if proxy_usuario_senha:
        opcoes["GDAL_HTTP_PROXYUSERPWD"] = proxy_usuario_senha

    # Opções e exceções por thread: não afetam o QGIS na thread principal nem outras tarefas
    # que rodam ao mesmo tempo (UseExceptions() é global e vazava entre tarefas sobrepostas).
    anteriores = {k: gdal.GetThreadLocalConfigOption(k) for k in opcoes}
    with ExitStack() as pilha:
        for modulo in MODULOS:
            pilha.enter_context(modulo.ExceptionMgr(useExceptions=True))
        # GDAL 3.9: um erro já capturado dentro do bloco seria relançado na saída do ExceptionMgr.
        pilha.callback(gdal.ErrorReset)
        try:
            for chave, valor in opcoes.items():
                gdal.SetThreadLocalConfigOption(chave, valor)
            yield
        finally:
            for chave, valor in anteriores.items():
                gdal.SetThreadLocalConfigOption(chave, valor)


def caminho_vsicurl(url: str) -> str:
    if url.startswith(("http://", "https://")):
        return "/vsicurl/" + url
    return url
