"""Testes para o módulo de Diff Viewer (frente x verso)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2
import numpy as np

from core import diff_viewer


def _fundo_com_pad(cx, cy, w=20, h=20, cor=(100, 100, 100)):
    img = np.full((400, 400, 3), 30, dtype=np.uint8)
    cv2.rectangle(img, (cx - w // 2, cy - h // 2), (cx + w // 2, cy + h // 2), cor, -1)
    return img


def test_calcular_diff_imagens_iguais():
    img = _fundo_com_pad(200, 200)
    res = diff_viewer.calcular_diff(img, img.copy(), threshold=30)
    assert res.similaridade > 0.99
    assert res.pct_diff < 5.0
    assert res.H is not None


def test_calcular_diff_com_mudanca():
    base = _fundo_com_pad(200, 200, cor=(100, 100, 100))
    alterada = base.copy()
    cv2.rectangle(alterada, (190, 190), (210, 210), (200, 200, 200), -1)
    res = diff_viewer.calcular_diff(base, alterada, threshold=30)
    assert res.pct_diff > 0
    assert res.heatmap is not None
    assert res.mascara is not None


def test_desenhar_lado_a_lado():
    img_a = _fundo_com_pad(200, 200)
    img_b = _fundo_com_pad(200, 200, cor=(110, 110, 110))
    res = diff_viewer.calcular_diff(img_a, img_b, threshold=30)
    pads_a = [{'id': 1, 'cx': 200, 'cy': 200, 'w': 20, 'h': 20}]
    pads_b = [{'id': 1, 'cx': 200, 'cy': 200, 'w': 20, 'h': 20}]
    canvas = diff_viewer.desenhar_diff_lado_a_lado(res, pads_a, pads_b, w_max=400)
    assert canvas.shape[2] == 3
    assert canvas.shape[0] > 0 and canvas.shape[1] > 0


def test_desenhar_sobreposto():
    img_a = _fundo_com_pad(200, 200)
    img_b = _fundo_com_pad(200, 200, cor=(110, 110, 110))
    res = diff_viewer.calcular_diff(img_a, img_b, threshold=30)
    pads_a = [{'id': 1, 'cx': 200, 'cy': 200, 'w': 20, 'h': 20}]
    pads_b = [{'id': 1, 'cx': 200, 'cy': 200, 'w': 20, 'h': 20}]
    canvas = diff_viewer.desenhar_diff_sobreposto(res, pads_a, pads_b, alpha=0.5, w_max=400)
    assert canvas.shape[2] == 3


def test_resumo_diff_por_pad():
    base = np.full((400, 400), 100, dtype=np.uint8)
    alterada = base.copy()
    cv2.rectangle(alterada, (190, 190), (210, 210), 200, -1)  # mudança no pad 1
    # precisa de imagens coloridas para calcular_diff (converte interno)
    base_c = cv2.cvtColor(base, cv2.COLOR_GRAY2BGR)
    alt_c = cv2.cvtColor(alterada, cv2.COLOR_GRAY2BGR)
    res = diff_viewer.calcular_diff(base_c, alt_c, threshold=30)
    pads = [{'id': 1, 'cx': 200, 'cy': 200, 'w': 20, 'h': 20}]
    sumario = diff_viewer.resumo_diff_por_pad(res, pads, [], w_img_b=400)
    assert len(sumario) == 1
    assert sumario[0]['tem_diferenca'] is True or sumario[0]['diff_maximo'] > 30


def test_imagens_none_lanca_erro():
    try:
        diff_viewer.calcular_diff(None, np.zeros((100, 100, 3), np.uint8))
        assert False, "deveria levantar ValueError"
    except ValueError:
        pass


def _placa_estrutural(cor_fundo):
    img = np.full((300, 300, 3), cor_fundo, dtype=np.uint8)
    cv2.rectangle(img, (80, 80), (220, 220), (100, 100, 100), 4)
    cv2.circle(img, (150, 150), 30, (50, 50, 50), 3)
    return img


def test_diff_bordas_ignora_cor_da_placa():
    """Frente verde x verso marrom: a estrutura e a mesma, a cor nao importa."""
    verde = _placa_estrutural((60, 120, 60))
    marrom = _placa_estrutural((40, 70, 110))
    r_bordas = diff_viewer.calcular_diff(verde, marrom, b_alinhada=marrom, metodo='bordas')
    r_pixels = diff_viewer.calcular_diff(verde, marrom, b_alinhada=marrom,
                                         metodo='pixels', threshold=10)
    assert r_bordas.pct_diff < 2.0
    assert r_pixels.pct_diff > 20.0


def test_mascara_placa_ignora_diferenca_fora_da_placa():
    img_a = np.full((300, 300, 3), 30, dtype=np.uint8)
    img_b = img_a.copy()
    cv2.rectangle(img_b, (10, 10), (50, 50), (200, 200, 200), -1)  # fora da placa
    mascara = np.zeros((300, 300), dtype=np.uint8)
    cv2.rectangle(mascara, (100, 100), (200, 200), 255, -1)
    res = diff_viewer.calcular_diff(img_a, img_b, b_alinhada=img_b,
                                    threshold=30, mascara_placa=mascara)
    assert res.pct_diff < 0.1
    assert res.pixels_totais < res.mascara.size


def test_imagem_grande_reduzida_e_pads_reescalados():
    img = np.full((3000, 1500, 3), 40, dtype=np.uint8)
    cv2.rectangle(img, (600, 600), (900, 900), (120, 120, 120), -1)
    res = diff_viewer.calcular_diff(img, img.copy(), b_alinhada=img.copy(),
                                    metodo='bordas', max_lado=1000)
    assert res.escala < 1.0
    assert max(res.img_a.shape[:2]) <= 1000
    canvas = diff_viewer.desenhar_diff_lado_a_lado(
        res, [{'id': 1, 'cx': 750, 'cy': 750, 'w': 200, 'h': 200}], [], w_max=800)
    assert canvas.shape[2] == 3
