import numpy as np

from core import align_silhueta


def test_similaridade_sem_espelho():
    H = align_silhueta.similaridade((0, 0), (10, 0), (100, 100), (100, 120), mirror=1)
    p = align_silhueta.aplicar_H(H, [(0, 0), (10, 0)])
    assert np.allclose(p[0], (100, 100), atol=1e-9)
    assert np.allclose(p[1], (100, 120), atol=1e-9)


def test_similaridade_com_espelho():
    H = align_silhueta.similaridade((0, 0), (10, 0), (100, 100), (80, 100), mirror=-1)
    p = align_silhueta.aplicar_H(H, [(0, 0), (10, 0)])
    assert np.allclose(p[0], (100, 100), atol=1e-9)
    assert np.allclose(p[1], (80, 100), atol=1e-9)
    # o espelhamento fica embutido na matriz (determinante negativo)
    assert np.linalg.det(H[:2, :2]) < 0


def test_similaridade_ls_recupera_transformacao():
    rng = np.random.default_rng(7)
    P = rng.uniform(-500, 500, size=(12, 2))
    s, th, mirror = 1.7, np.deg2rad(23.0), -1
    R = np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]])
    A = s * R @ np.diag([mirror, 1.0])
    Q = P @ A.T + np.array([1234.0, -567.0])
    H = align_silhueta.similaridade_ls(P, Q, mirror)
    assert H is not None
    assert np.allclose(align_silhueta.aplicar_H(H, P), Q, atol=1e-6)


def test_mapear_pads_dicts_e_tuplas():
    al = align_silhueta.Alinhamento()
    al.H = np.array([[2.0, 0.0, 5.0], [0.0, 2.0, 7.0], [0.0, 0.0, 1.0]])
    al.escala = 2.0
    al.espelhado = 1
    al.metodo = 'teste'

    pads = [{'id': 1, 'cx': 1, 'cy': 2}, {'id': 2, 'cx': 10, 'cy': 20}]
    saida, info = align_silhueta.mapear_frente_para_verso(None, None, pads, alinhamento=al)
    assert [(p['cx'], p['cy']) for p in saida] == [(7, 11), (25, 47)]
    assert info['escala'] == 2.0

    pts, _ = align_silhueta.mapear_frente_para_verso(None, None, [(1, 2)], alinhamento=al)
    assert np.allclose(pts[0], (7.0, 11.0))


def test_aplicar_h_lista_vazia():
    H = np.eye(3)
    out = align_silhueta.aplicar_H(H, [])
    assert out.shape == (0, 2)


from app.app import AppV101


class _AppStub(AppV101):
    """Stub minimo para testar o vinculo por silhueta sem abrir a janela."""

    def __init__(self, pads, alvo_pads):
        self.pads = pads
        self.nets = []
        self.view_atual = 'frente'
        self.views_store = {'frente': {'pads': pads, 'nets': []},
                            'verso': {'pads': alvo_pads, 'nets': []}}
        self.flashes = []

    def _flash(self, msg, cor=None, dur=0):
        self.flashes.append(msg)

    def _novo_uid(self, pref='lk'):
        return pref + '_teste'

    def _snapshot_view(self):
        return {'pads': self.pads, 'nets': self.nets}

    def _propagar_todos(self):
        pass

    def _marcar_dirty(self):
        pass

    def _salvar_sessao(self):
        pass


def test_aplicar_vinculo_silhueta_casa_pads_proximos():
    pads = [{'id': 1, 'cx': 100, 'cy': 100, 'w': 20, 'h': 20}]
    alvo = [{'id': 2, 'cx': 105, 'cy': 103, 'w': 20, 'h': 20}]
    stub = _AppStub(pads, alvo)
    al = align_silhueta.Alinhamento()
    al.H = np.eye(3)
    al.escala = 1.0
    al.metodo = 'teste'
    stub._aplicar_vinculo_silhueta(al, 'verso')
    assert pads[0].get('link') == 'lk_teste'
    assert alvo[0].get('link') == 'lk_teste'


def test_aplicar_vinculo_silhueta_ignora_pad_longe():
    pads = [{'id': 1, 'cx': 100, 'cy': 100, 'w': 20, 'h': 20}]
    alvo = [{'id': 2, 'cx': 400, 'cy': 400, 'w': 20, 'h': 20}]
    stub = _AppStub(pads, alvo)
    al = align_silhueta.Alinhamento()
    al.H = np.eye(3)
    al.escala = 1.0
    al.metodo = 'teste'
    stub._aplicar_vinculo_silhueta(al, 'verso')
    assert pads[0].get('link') is None
    assert alvo[0].get('link') is None
    assert any('nenhum pad casou' in f for f in stub.flashes)


def test_nao_sobrescreve_vinculo_existente():
    pads = [{'id': 1, 'cx': 100, 'cy': 100, 'w': 20, 'h': 20, 'link': 'lk_antigo'}]
    alvo = [{'id': 2, 'cx': 103, 'cy': 101, 'w': 20, 'h': 20, 'link': 'lk_outro'}]
    stub = _AppStub(pads, alvo)
    al = align_silhueta.Alinhamento()
    al.H = np.eye(3)
    al.escala = 1.0
    al.metodo = 'teste'
    stub._aplicar_vinculo_silhueta(al, 'verso')
    assert pads[0]['link'] == 'lk_antigo'
    assert alvo[0]['link'] == 'lk_outro'
