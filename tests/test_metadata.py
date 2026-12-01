import configparser
from pathlib import Path

METADATA = Path(__file__).parent.parent / "cbers4a_recorte_mosaico" / "metadata.txt"


def test_metadata_le_com_configparser_padrao_como_o_plugins_qgis_org():
    # O plugins.qgis.org usa ConfigParser() com interpolação: um "%" solto recusa o envio.
    # A interpolação só falha ao ler o valor, então todos os campos são lidos.
    leitor = configparser.ConfigParser()
    leitor.read(METADATA, encoding="utf-8")
    geral = leitor["general"]
    valores = {chave: geral[chave] for chave in geral}
    for obrigatorio in ("name", "qgisMinimumVersion", "description", "about", "version", "author",
                        "email", "repository"):
        assert valores.get(obrigatorio.lower()), obrigatorio


def test_metadata_sem_caractere_de_porcentagem():
    # "%%" passaria no configparser, mas o QGIS mostraria "%%": nenhum "%" no arquivo.
    assert "%" not in METADATA.read_text(encoding="utf-8")
