import os

import numpy as np
import pytest
from osgeo import gdal

from conftest import ORIGEM_206_133, ponto_utm, retangulo_wkt, wkt_para_4326
from cbers4a_recorte_mosaico.core.mosaico import conferir_resultado, fracao_sem_dados, recortar_mosaicar

X0, Y0 = ORIGEM_206_133
JANELA = (600, 600, 1400, 1400)


def ler(caminho):
    ds = gdal.Open(caminho)
    return ds.GetGeoTransform(), ds.ReadAsArray(), ds


def epsg_de(ds):
    return int(ds.GetSpatialRef().GetAuthorityCode(None))


@pytest.fixture
def saida(tmp_path):
    return str(tmp_path / "saida.tif")


def test_saida_alinhada_a_grade_original(cena_sintetica, poligono_de_pixels, saida):
    cena = cena_sintetica()
    recortar_mosaicar([cena], poligono_de_pixels(cena, *JANELA), 32723, 2, saida)
    gt, _, _ = ler(saida)
    assert (gt[1], gt[5]) == (2.0, -2.0)
    assert (gt[0] - X0) % 2 == 0 and (gt[3] - Y0) % 2 == 0


def test_valores_preservados_sem_reprojecao(cena_sintetica, poligono_de_pixels, saida):
    cena = cena_sintetica(valor=10)
    recortar_mosaicar([cena], poligono_de_pixels(cena, *JANELA), 32723, 2, saida)
    _, dados, _ = ler(saida)
    altura, largura = dados.shape[1:]
    assert (dados[:, altura // 2, largura // 2] == 10).all()
    assert set(np.unique(dados)) <= {0, 10}


def test_nodata_zero_fora_do_poligono(cena_sintetica, saida):
    cena = cena_sintetica(valor=10)
    # Triângulo: o canto superior direito do retângulo envolvente fica fora.
    xa, ya, xb, yb = X0 + 1200, Y0 - 1200, X0 + 2800, Y0 - 2800
    triangulo = wkt_para_4326(f"POLYGON(({xa} {ya}, {xa} {yb}, {xb} {yb}, {xa} {ya}))", 32723)
    recortar_mosaicar([cena], triangulo, 32723, 2, saida)
    _, dados, ds = ler(saida)
    assert (dados[:, 0, -1] == 0).all()
    # Um pixel de folga da borda: a ida e volta para 4326 pode mexer no limite.
    assert (dados[:, -3, 2] == 10).all()
    assert ds.GetRasterBand(1).GetNoDataValue() == 0


def test_mais_recente_por_cima(cena_sintetica, poligono_de_pixels, saida):
    antiga = cena_sintetica("antiga.tif", valor=50)
    recente = cena_sintetica("recente.tif", valor=100)
    recortar_mosaicar([antiga, recente], poligono_de_pixels(recente, *JANELA), 32723, 2, saida)
    _, dados, _ = ler(saida)
    assert set(np.unique(dados)) <= {0, 100}


def test_antiga_preenche_nodata_da_recente(cena_sintetica, poligono_de_pixels, saida):
    antiga = cena_sintetica("antiga.tif", valor=50)
    dados_recente = np.full((2048, 2048), 100, dtype=np.uint8)
    dados_recente[900:1100, :] = 0
    recente = cena_sintetica("recente.tif", dados=dados_recente)
    recortar_mosaicar([antiga, recente], poligono_de_pixels(recente, *JANELA), 32723, 2, saida)
    _, dados, _ = ler(saida)
    meio = dados.shape[1] // 2
    assert (dados[:, meio, meio] == 50).all()
    assert (dados[:, 10, meio] == 100).all()


def test_resolucao_4m_usa_overview_0(cena_sintetica, poligono_de_pixels, saida):
    cena = cena_sintetica(valor=10, valores_overview=(200, 250))
    recortar_mosaicar([cena], poligono_de_pixels(cena, *JANELA), 32723, 4, saida)
    gt, dados, _ = ler(saida)
    assert gt[1] == 4.0
    assert set(np.unique(dados)) <= {0, 200}
    assert (dados == 200).any()


def test_resolucao_8m_usa_overview_1(cena_sintetica, poligono_de_pixels, saida):
    cena = cena_sintetica(valor=10, valores_overview=(200, 250))
    recortar_mosaicar([cena], poligono_de_pixels(cena, *JANELA), 32723, 8, saida)
    gt, dados, _ = ler(saida)
    assert gt[1] == 8.0
    assert set(np.unique(dados)) <= {0, 250}
    assert (dados == 250).any()


def test_rotulo_sirgas_sem_reamostrar(cena_sintetica, poligono_de_pixels, tmp_path):
    cena = cena_sintetica(ruido=True)
    poligono = poligono_de_pixels(cena, *JANELA)
    wgs, sirgas = str(tmp_path / "wgs.tif"), str(tmp_path / "sirgas.tif")
    recortar_mosaicar([cena], poligono, 32723, 2, wgs)
    recortar_mosaicar([cena], poligono, 32723, 2, sirgas, epsg_rotulo=31983)
    gt_w, dados_w, ds_w = ler(wgs)
    gt_s, dados_s, ds_s = ler(sirgas)
    assert (epsg_de(ds_w), epsg_de(ds_s)) == (32723, 31983)
    assert gt_w == gt_s
    assert np.array_equal(dados_w, dados_s)


def test_mosaico_dois_fusos(cena_sintetica, saida):
    # Cenas em fusos diferentes cobrindo a divisa dos fusos 22 e 23 (lon -48).
    canto = (-48.02, -15.48)
    xa, ya = ponto_utm(*canto, 32723)
    dados_leste = np.full((2048, 2048), 10, dtype=np.uint8)
    dados_leste[:, :1024] = 0
    leste = cena_sintetica("leste.tif", epsg=32723, origem=(round(xa / 2) * 2, round(ya / 2) * 2),
                           dados=dados_leste)
    xb, yb = ponto_utm(*canto, 32722)
    oeste = cena_sintetica("oeste.tif", epsg=32722, origem=(round(xb / 2) * 2, round(yb / 2) * 2),
                           valor=77)
    poligono = "POLYGON((-48.005 -15.49, -47.99 -15.49, -47.99 -15.50, -48.005 -15.50, -48.005 -15.49))"
    recortar_mosaicar([oeste, leste], poligono, 32723, 2, saida)
    gt, dados, ds = ler(saida)
    assert epsg_de(ds) == 32723
    assert gt[1] == 2.0
    assert {10, 77} <= set(np.unique(dados))


def test_multipoligono_recorta_as_duas_partes(cena_sintetica, saida):
    cena = cena_sintetica(valor=10)
    parte_a = retangulo_wkt(X0 + 400, Y0 - 400, X0 + 1000, Y0 - 1000)[len("POLYGON"):]
    parte_b = retangulo_wkt(X0 + 3000, Y0 - 3000, X0 + 3600, Y0 - 3600)[len("POLYGON"):]
    multi = wkt_para_4326(f"MULTIPOLYGON({parte_a}, {parte_b})", 32723)
    recortar_mosaicar([cena], multi, 32723, 2, saida)
    _, dados, _ = ler(saida)
    lado = dados.shape[1]
    assert (dados[:, lado // 10, lado // 10] == 10).all()
    assert (dados[:, -lado // 10, -lado // 10] == 10).all()
    assert (dados[:, lado // 2, lado // 2] == 0).all()


def test_cancelamento_apaga_saida(cena_sintetica, poligono_de_pixels, saida):
    cena = cena_sintetica()
    with pytest.raises(RuntimeError, match="cancelado"):
        recortar_mosaicar([cena], poligono_de_pixels(cena, *JANELA), 32723, 2, saida,
                          progresso=lambda fracao: False)
    assert not os.path.exists(saida)


def test_falha_de_leitura_apaga_saida(cena_sintetica, poligono_de_pixels, saida):
    poligono = poligono_de_pixels(cena_sintetica(), *JANELA)
    with pytest.raises(RuntimeError, match="INPE"):
        recortar_mosaicar(["/vsicurl/http://127.0.0.1:9/x.tif"], poligono, 32723, 2, saida)
    assert not os.path.exists(saida)


def test_lista_vazia_gera_erro(saida):
    with pytest.raises(ValueError):
        recortar_mosaicar([], "POLYGON((0 0, 1 0, 1 1, 0 0))", 32723, 2, saida)



def test_fracao_sem_dados_zero_quando_tudo_coberto(cena_sintetica, poligono_de_pixels, saida):
    cena = cena_sintetica(valor=10)
    poligono = poligono_de_pixels(cena, *JANELA)
    recortar_mosaicar([cena], poligono, 32723, 2, saida)
    assert fracao_sem_dados(saida, poligono) == pytest.approx(0, abs=0.001)


def test_fracao_sem_dados_com_faixa_vazia(cena_sintetica, poligono_de_pixels, saida):
    dados = np.full((2048, 2048), 10, dtype=np.uint8)
    dados[600:800, :] = 0  # 1/4 da janela 600..1400
    cena = cena_sintetica(dados=dados)
    poligono = poligono_de_pixels(cena, *JANELA)
    recortar_mosaicar([cena], poligono, 32723, 2, saida, epsg_rotulo=31983)
    assert fracao_sem_dados(saida, poligono) == pytest.approx(0.25, abs=0.01)


def test_metadados_cenas_e_datas_no_geotiff(cena_sintetica, poligono_de_pixels, saida):
    cena = cena_sintetica()
    metadados = {"CBERS_CENAS": "A;B", "CBERS_DATAS": "2026-09-24;2026-08-24",
                 "CBERS_FONTE": "INPE", "CBERS_RESOLUCAO_M": "2",
                 "TIFFTAG_IMAGEDESCRIPTION": "CBERS-4A WPM (INPE): cenas 2026-09-24 206/133"}
    recortar_mosaicar([cena], poligono_de_pixels(cena, *JANELA), 32723, 2, saida, metadados=metadados)
    gravados = gdal.Open(saida).GetMetadata()
    assert {k: gravados.get(k) for k in metadados} == metadados


def test_fracao_sem_dados_ignora_a_faixa_de_um_pixel_no_contorno(cena_sintetica, poligono_de_pixels, saida):
    # No INPE, a 4/8 m e a 2 m, a 1ª faixa de pixels do contorno pode vir 0 (centro do pixel de
    # saída dentro, pixel de origem cortado): é efeito de borda, não falta de imagem.
    cena = cena_sintetica(valor=10)
    poligono = poligono_de_pixels(cena, *JANELA)
    recortar_mosaicar([cena], poligono, 32723, 2, saida)
    ds = gdal.Open(saida, gdal.GA_Update)
    for i in range(1, 4):
        banda = ds.GetRasterBand(i)
        dados = banda.ReadAsArray()
        dados[0, :] = dados[-1, :] = dados[:, 0] = dados[:, -1] = 0
        banda.WriteArray(dados)
    ds = None
    assert fracao_sem_dados(saida, poligono) == pytest.approx(0, abs=0.001)


def test_fracao_sem_dados_conta_falta_no_interior(cena_sintetica, poligono_de_pixels, saida):
    cena = cena_sintetica(valor=10)
    poligono = poligono_de_pixels(cena, *JANELA)
    recortar_mosaicar([cena], poligono, 32723, 2, saida)
    ds = gdal.Open(saida, gdal.GA_Update)
    for i in range(1, 4):
        banda = ds.GetRasterBand(i)
        dados = banda.ReadAsArray()
        dados[300:400, 300:400] = 0  # 100 x 100 de 800 x 800 = 1,56 %
        banda.WriteArray(dados)
    ds = None
    assert fracao_sem_dados(saida, poligono) == pytest.approx(0.0156, abs=0.001)


def test_fracao_sem_dados_de_arquivo_grande_usa_versao_reduzida(cena_sintetica, poligono_de_pixels, saida,
                                                                 monkeypatch):
    # Arquivo "grande" (limite baixado para o teste): a conta usa a overview interna, não a
    # resolução cheia. Zerar só a resolução cheia não pode mudar o resultado.
    monkeypatch.setattr("cbers4a_recorte_mosaico.core.mosaico.LADO_MAXIMO_CONTAGEM", 256)
    cena = cena_sintetica(valor=10)
    poligono = poligono_de_pixels(cena, *JANELA)
    recortar_mosaicar([cena], poligono, 32723, 2, saida)  # 800 x 800 px, com overviews
    ds = gdal.Open(saida, gdal.GA_Update)
    for i in range(1, 4):
        ds.GetRasterBand(i).Fill(0)  # só a resolução cheia; as overviews continuam com imagem
    ds = None
    assert fracao_sem_dados(saida, poligono) == pytest.approx(0, abs=0.01)


def test_conferir_resultado_apaga_saida_sem_imagem(cena_sintetica, poligono_de_pixels, saida):
    cena = cena_sintetica(dados=np.zeros((2048, 2048), dtype=np.uint8), valores_overview=None)
    poligono = poligono_de_pixels(cena, *JANELA)
    recortar_mosaicar([cena], poligono, 32723, 2, saida)
    with pytest.raises(ValueError, match="Nenhuma cena com imagem dentro do polígono"):
        conferir_resultado(saida, poligono)
    assert not os.path.exists(saida)


def test_conferir_resultado_devolve_a_fracao(cena_sintetica, poligono_de_pixels, saida):
    cena = cena_sintetica(valor=10)
    poligono = poligono_de_pixels(cena, *JANELA)
    recortar_mosaicar([cena], poligono, 32723, 2, saida)
    assert conferir_resultado(saida, poligono) == pytest.approx(0, abs=0.001)
    assert os.path.exists(saida)
