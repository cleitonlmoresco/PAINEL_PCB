from core.presets import PALETA_32, PALETA_FAMILIAS, eh_cor_laranja


def test_detecta_laranja_do_pad_manual():
    assert eh_cor_laranja((0, 165, 255)) is True
    assert eh_cor_laranja((0, 140, 255)) is True
    assert eh_cor_laranja((0, 180, 255)) is True


def test_nao_confunde_azul_verde_vermelho():
    assert eh_cor_laranja((255, 0, 0)) is False      # azul (BGR)
    assert eh_cor_laranja((0, 255, 0)) is False      # verde
    assert eh_cor_laranja((0, 0, 255)) is False      # vermelho
    assert eh_cor_laranja((255, 255, 255)) is False  # branco
    assert eh_cor_laranja((128, 128, 128)) is False  # cinza


def test_paleta_familias_sem_laranja():
    assert len(PALETA_FAMILIAS) == 32
    assert PALETA_32 is PALETA_FAMILIAS
    for nome, cor in PALETA_FAMILIAS:
        assert not eh_cor_laranja(cor), f"{nome} ainda e laranja: {cor}"
    cores = {tuple(c) for _, c in PALETA_FAMILIAS}
    assert len(cores) == len(PALETA_FAMILIAS)
