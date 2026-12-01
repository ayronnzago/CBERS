import datetime

from cbers4a_recorte_mosaico.core.relatorio import (
    CITACAO,
    aviso_descoberta,
    linha_da_cena,
    metadados_do_mosaico,
    texto_confirmacao,
)
from cbers4a_recorte_mosaico.core.selecao import Candidata
from cbers4a_recorte_mosaico.core.stac import Cena


def candidata(dia, orbita_ponto, nuvem, cobertura):
    data = datetime.date(2026, 9, dia)
    id_cena = f"CBERS4A_WPM_PCA_RGB321_{data:%Y%m%d}_{orbita_ponto.replace('/', '_')}"
    cena = Cena(id_cena, data, orbita_ponto, "", None, {})
    return Candidata(cena, nuvem, "POLYGON EMPTY", cobertura)


def test_linha_da_cena_tem_data_orbita_nuvem_cobertura_e_id():
    linha = linha_da_cena(candidata(24, "206/133", 0.0, 0.917))
    assert linha == ("24/09/2026 (órbita/ponto 206/133) · nuvem 0 % (cena inteira) · cobre ~92 % · "
                     "CBERS4A_WPM_PCA_RGB321_20260924_206_133")


def test_aviso_descoberta_sempre_que_sobra_area():
    assert aviso_descoberta(0) is None
    assert aviso_descoberta(0.0089) == ("~0,9 % do polígono ficou sem imagem no período e na nuvem "
                                        "escolhidos (estimativa pela área real com imagem).")
    assert aviso_descoberta(0.0001).startswith("<0,1 %")


def test_metadados_do_mosaico_com_cenas_e_datas():
    escolhidas = [candidata(24, "206/133", 0.0, 0.92), candidata(19, "207/133", None, 0.19)]
    metadados = metadados_do_mosaico(escolhidas, 2)
    assert metadados["CBERS_CENAS"] == ("CBERS4A_WPM_PCA_RGB321_20260924_206_133;"
                                        "CBERS4A_WPM_PCA_RGB321_20260919_207_133")
    assert metadados["CBERS_DATAS"] == "2026-09-24;2026-09-19"
    assert metadados["CBERS_FONTE"] == CITACAO
    assert metadados["CBERS_RESOLUCAO_M"] == "2"
    assert metadados["TIFFTAG_IMAGEDESCRIPTION"] == (
        "CBERS-4A WPM (INPE), 2 m: cenas 2026-09-24 206/133; 2026-09-19 207/133. " + CITACAO)


def test_texto_de_confirmacao_tem_volume_tempo_cenas_e_datas():
    escolhidas = [candidata(24, "206/133", 0.0, 0.92), candidata(19, "207/133", None, 0.19)]
    texto = texto_confirmacao(escolhidas, 3 * 1024**3, 1500)
    assert texto == (
        "Volume estimado: ~3,0 GB; tempo estimado: ~25 min (aproximado).\n"
        "Cenas:\n"
        "  24/09/2026 (órbita/ponto 206/133) · nuvem 0 % (cena inteira)\n"
        "  19/09/2026 (órbita/ponto 207/133) · nuvem: indisponível\n\n"
        "Seguir?"
    )
