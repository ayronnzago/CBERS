import os

# Ícone carregado por caminho (sem resources.qrc).
CAMINHO_ICONE = os.path.join(os.path.dirname(__file__), "icon.png")


def classFactory(iface):
    # Importa só quando o QGIS carrega o plugin, para não pesar a inicialização.
    from .plugin import CbersPlugin

    return CbersPlugin(iface)
