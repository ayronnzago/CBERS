"""Acesso à rede pela pilha do QGIS (respeita o proxy configurado no QGIS)."""

from qgis.core import QgsBlockingNetworkRequest, QgsNetworkAccessManager
from qgis.PyQt.QtCore import QUrl
from qgis.PyQt.QtNetwork import QNetworkProxy, QNetworkRequest


def baixar_qgis(url: str, feedback=None) -> bytes:
    """GET bloqueante: chamar fora da thread da interface."""
    requisicao = QgsBlockingNetworkRequest()
    erro = requisicao.get(QNetworkRequest(QUrl(url)), False, feedback)
    if feedback is not None and feedback.isCanceled():
        raise RuntimeError("Operação cancelada pelo usuário.")
    if erro != QgsBlockingNetworkRequest.ErrorCode.NoError:
        raise RuntimeError(f"Não foi possível acessar o INPE ({url}): {requisicao.errorMessage()}")
    return bytes(requisicao.reply().content())


def proxy_para_gdal() -> tuple[str | None, str | None]:
    """Proxy do QGIS no formato do GDAL: ("host:porta", "usuario:senha"), ou (None, None)."""
    proxy = QgsNetworkAccessManager.instance().fallbackProxy()
    if proxy.type() == QNetworkProxy.ProxyType.NoProxy or not proxy.hostName():
        return None, None
    usuario_senha = f"{proxy.user()}:{proxy.password()}" if proxy.user() else None
    return f"{proxy.hostName()}:{proxy.port()}", usuario_senha
