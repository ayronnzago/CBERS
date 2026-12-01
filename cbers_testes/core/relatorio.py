"""Textos do log e metadados do GeoTIFF: num EIA a data da imagem é obrigatória."""

from .estimativa import formatar_tempo, formatar_volume
from .nuvem import descricao_nuvem
from .selecao import Candidata
from .stac import descricao_cena

CITACAO = "Dados: INPE — CBERS-4A/WPM, licença CC BY 4.0"


def percentual(fracao: float) -> str:
    """0.0089 -> "0,9 %"; frações positivas muito pequenas não viram "0,0 %"."""
    if 0 < fracao < 0.0005:
        return "<0,1 %"
    return f"{fracao * 100:.1f} %".replace(".", ",")


def linha_da_cena(candidata: Candidata) -> str:
    return (f"{descricao_cena(candidata.cena)} · {descricao_nuvem(candidata.nuvem)} · "
            f"cobre ~{round(candidata.cobertura * 100)} % · {candidata.cena.id}")


def aviso_descoberta(fracao: float) -> str | None:
    if fracao <= 0:
        return None
    texto = percentual(fracao)
    prefixo = texto if texto.startswith("<") else f"~{texto}"
    return (f"{prefixo} do polígono ficou sem imagem no período e na nuvem escolhidos "
            "(estimativa pela área real com imagem).")


def metadados_do_mosaico(escolhidas: list[Candidata], resolucao: int) -> dict[str, str]:
    cenas = [c.cena for c in escolhidas]
    resumo = "; ".join(f"{c.data.isoformat()} {c.orbita_ponto}" for c in cenas)
    return {
        "CBERS_CENAS": ";".join(c.id for c in cenas),
        "CBERS_DATAS": ";".join(c.data.isoformat() for c in cenas),
        "CBERS_FONTE": CITACAO,
        "CBERS_RESOLUCAO_M": str(resolucao),
        "TIFFTAG_IMAGEDESCRIPTION": f"CBERS-4A WPM (INPE), {resolucao} m: cenas {resumo}. {CITACAO}",
    }


def texto_confirmacao(escolhidas: list[Candidata], volume: int, segundos_estimados: float) -> str:
    """Pergunta da janela antes de baixar (tempo estimado acima do limite)."""
    cenas = "\n".join(f"  {descricao_cena(c.cena)} · {descricao_nuvem(c.nuvem)}" for c in escolhidas)
    return (f"Volume estimado: {formatar_volume(volume)}; tempo estimado: "
            f"{formatar_tempo(segundos_estimados)} (aproximado).\nCenas:\n{cenas}\n\nSeguir?")
