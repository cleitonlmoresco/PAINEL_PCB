"""Barra contextual compacta (v12): poucos grupos, sempre no contexto do modo."""
import os
import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _app(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    import app.app as appmod
    monkeypatch.setattr(appmod.prefs_lib, 'ARQ', str(tmp_path / 'cfg.json'))
    monkeypatch.setattr(appmod.prefs_lib, 'ARQ_AUTO', str(tmp_path / 'auto.json'))
    from app.app import AppV101

    img = np.full((600, 500, 3), (30, 90, 30), np.uint8)
    caminho = tmp_path / 'placa.jpg'
    cv2.imwrite(str(caminho), img)
    a = AppV101(str(caminho))
    a.view_w, a.view_h = 1600, 900
    a.right_w = 320
    a.left_w = a.view_w - a.right_w
    a.font_scale = a.view_w / 1366.0
    a._init_botoes()
    a._last_toolbar_key = None
    return a


def _titulos(app):
    return [t for t, _r in app.toolbar_groups]


def _titulos_botoes(app):
    return [b.key for b in app.botoes_toolbar]


def test_barra_compacta_mostra_no_maximo_3_grupos(tmp_path, monkeypatch):
    a = _app(tmp_path, monkeypatch)
    a.tab = 'anotar'
    a.mode = 'navegar'
    a._last_toolbar_key = None
    a._rebuild_toolbar()
    visiveis = [t for t in _titulos(a) if t != 'MAIS']
    assert len(visiveis) <= 3, _titulos(a)
    assert a._toolbar_h() < 160, a._toolbar_h()
    assert 'mais_acoes' in _titulos_botoes(a)


def test_contexto_muda_com_a_ferramenta(tmp_path, monkeypatch):
    a = _app(tmp_path, monkeypatch)
    a.tab = 'anotar'
    a._toolbar_expandido = False
    for modo, primeiro in (('navegar', 'FAMILIA'),
                           ('medir', 'MEDICAO'),
                           ('conectar', 'VINCULO'),
                           ('adicionar', 'PAD')):
        a.mode = modo
        a._last_toolbar_key = None
        a._rebuild_toolbar()
        assert _titulos(a)[0] == primeiro, (modo, _titulos(a))


def test_calibrar_mostra_deteccao_primeiro(tmp_path, monkeypatch):
    a = _app(tmp_path, monkeypatch)
    a.tab = 'calibrar'
    a.mode = 'navegar'
    a._last_toolbar_key = None
    a._rebuild_toolbar()
    titulos = _titulos(a)
    assert titulos[0] == 'DETECCAO'
    assert 'VISAO' in titulos


def test_mais_expande_e_recolhe(tmp_path, monkeypatch):
    a = _app(tmp_path, monkeypatch)
    a.tab = 'anotar'
    a.mode = 'navegar'
    a._toolbar_expandido = False
    a._last_toolbar_key = None
    a._rebuild_toolbar()
    compacto = len(a.botoes_toolbar)
    assert a.toolbar_overflow, 'deveria haver grupos ocultos'
    a._on_button('mais_acoes')
    assert a._toolbar_expandido is True
    assert len(a.botoes_toolbar) > compacto
    assert 'AVANCADO' in [t for t in _titulos(a)]
    a._on_button('mais_acoes')
    assert a._toolbar_expandido is False
    assert len(a.botoes_toolbar) == compacto


def test_diff_tem_barra_propria_e_sem_rail(tmp_path, monkeypatch):
    a = _app(tmp_path, monkeypatch)
    a.modo_diff = True
    a._last_toolbar_key = None
    a._rebuild_toolbar()
    chaves = _titulos_botoes(a)
    for k in ('diff_lado_a_lado', 'diff_sobreposto', 'diff_recalcular', 'diff_salvar', 'modo_diff'):
        assert k in chaves, (k, chaves)
    a._layout_rail()
    assert a.rail_btns == []
    assert a._render().shape[:2] == (a.view_h, a.view_w)
