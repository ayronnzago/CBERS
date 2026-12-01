def classFactory(iface):
    # Importa só quando o QGIS carrega o plugin, para não pesar a inicialização.
    from .plugin import CbersPlugin

    return CbersPlugin(iface)
