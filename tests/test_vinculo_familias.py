"""Testes da unificacao de familias ao vincular pads manualmente."""

from app.app import AppV101 as App


class _Stub:
    _iter_views_dados = App._iter_views_dados
    _net_uid_em = App._net_uid_em
    _garantir_net_uid = App._garantir_net_uid
    _novo_uid = App._novo_uid
    _fundir_familias = App._fundir_familias

    def __init__(self):
        self.view_atual = 'frente'
        self.pads = [{'id': 1}, {'id': 2}]
        self.nets = [{'id': 1, 'uid': 'net_a', 'pads': [1, 2], 'nome': 'GND',
                      'cor': [10, 20, 30]}]
        self.views_store = {
            'frente': {'pads': self.pads, 'nets': self.nets},
            'verso': {'pads': [{'id': 5}],
                      'nets': [{'id': 1, 'uid': 'net_b', 'pads': [5], 'nome': '',
                                'cor': None}]},
        }


def test_funde_familia_menor_na_maior():
    s = _Stub()
    n = s._fundir_familias('frente', {'id': 1}, 'verso', {'id': 5})
    assert n == 1
    nets_v = s.views_store['verso']['nets']
    assert len(nets_v) == 1
    assert nets_v[0]['uid'] == 'net_a'
    assert nets_v[0]['pads'] == [5]
    assert nets_v[0]['nome'] == 'GND'
    assert nets_v[0]['cor'] == [10, 20, 30]


def test_sem_familia_nao_faz_nada():
    s = _Stub()
    s.views_store['verso']['nets'] = []
    assert s._fundir_familias('frente', {'id': 1}, 'verso', {'id': 5}) == 0


def test_mesmo_uid_nao_faz_nada():
    s = _Stub()
    s.views_store['verso']['nets'][0]['uid'] = 'net_a'
    assert s._fundir_familias('frente', {'id': 1}, 'verso', {'id': 5}) == 0
    assert len(s.views_store['verso']['nets']) == 1


def test_pad_fora_de_familia_nao_faz_nada():
    s = _Stub()
    assert s._fundir_familias('frente', {'id': 99}, 'verso', {'id': 5}) == 0
    assert len(s.views_store['verso']['nets']) == 1
