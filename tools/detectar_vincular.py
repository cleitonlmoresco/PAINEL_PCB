"""Detecta pads em todas as visoes de um projeto e vincula os passantes
(frente x verso / conector) por alinhamento ORB+RANSAC.

Uso:
    py -3.11 tools/detectar_vincular.py --sessao saida_pads_XXXX/sessao_v87.json
    py -3.11 tools/detectar_vincular.py --sessao ... --forcar
    py -3.11 tools/detectar_vincular.py --sessao ... --sens 0.65 --escala 80

O script:
  1. detecta pads nas visoes que estao sem pads (ou em todas com --forcar);
  2. alinha a FRENTE com cada outra visao e casa os pads coincidentes;
  3. grava o campo ``link`` (mesmo UID nos dois lados) e salva a sessao
     com backup rotativo.

Nao abre a GUI. Feche o aplicativo antes de rodar para evitar que ele
sobrescreva a sessao ao sair.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import transform as transform_lib  # noqa: E402
from core.detector_smart import detectar_pads_smart  # noqa: E402
from core.imgio import ler_imagem  # noqa: E402
from storage.session import _backup_sessao  # noqa: E402

SLIDERS_PADRAO = [70, 140, 255, 50, 6, 250, 14]


def resolver_imagem(caminho: str, pasta_sessao: str) -> str:
    """Resolve o img_path salvo (relativo, absoluto ou so o nome do arquivo)."""
    if not caminho:
        return ""
    candidatos = [
        caminho,
        os.path.join(pasta_sessao, caminho),
        os.path.join(os.getcwd(), caminho),
        os.path.join(str(ROOT), caminho),
        os.path.join(str(ROOT), os.path.basename(caminho)),
    ]
    for c in candidatos:
        if c and os.path.isfile(c):
            return os.path.abspath(c)
    return ""


def detectar_view(vd: dict, pasta_sessao: str, forcar: bool,
                  sens: float, escala_override: float | None) -> tuple[int, bool]:
    """Detecta pads de uma visao. Retorna (quantidade, detectou_agora)."""
    if vd.get("pads") and not forcar:
        return len(vd["pads"]), False

    img_path = resolver_imagem(str(vd.get("img_path") or ""), pasta_sessao)
    if not img_path:
        print(f"  ! imagem nao encontrada: {vd.get('img_path')}")
        return 0, False
    img = ler_imagem(img_path)
    if img is None:
        print(f"  ! falha ao ler: {img_path}")
        return 0, False

    sl = vd.get("sliders") or SLIDERS_PADRAO
    escala = escala_override if escala_override is not None else max(0.2, min(1.0, float(sl[0]) / 100.0))
    area_min = int(sl[4])
    area_max = max(int(sl[5]), 1500)
    nms = int(sl[6])

    t0 = time.perf_counter()
    pads, _mask = detectar_pads_smart(
        img,
        escala=escala,
        sensibilidade=sens,
        area_min=area_min,
        area_max=area_max,
        nms=nms,
        rejeitar_vias=True,
        usar_gpu=True,
    )
    dt = time.perf_counter() - t0

    novos = []
    for i, pp in enumerate(pads, 1):
        cx, cy = int(pp["cx"]), int(pp["cy"])
        item = {
            "id": i,
            "cx": cx,
            "cy": cy,
            "x": cx,
            "y": cy,
            "w": int(pp.get("w", 12)),
            "h": int(pp.get("h", 12)),
            "area": int(pp.get("area", int(pp.get("w", 12)) * int(pp.get("h", 12)))),
            "manual": False,
        }
        if pp.get("score") is not None:
            item["score"] = pp["score"]
        if pp.get("forma"):
            item["forma"] = pp["forma"]
        novos.append(item)

    vd["pads"] = novos
    vd["next_id"] = len(novos) + 1
    print(f"  detectados {len(novos)} pads em {dt:.1f}s (escala {escala:.2f}, sens {sens:.2f})")
    return len(novos), True


def vincular(ref_vd: dict, ref_img, alvo_vd: dict, alvo_img) -> tuple[int, int, bool]:
    """Casa pads coincidentes entre a visao de referencia e a visao alvo."""
    if not ref_vd.get("pads") or not alvo_vd.get("pads"):
        return 0, 0, False

    H, mirror, score = transform_lib.alinhar_melhor(ref_img, alvo_img)
    if H is None:
        print("  ! alinhamento falhou (ORB sem pontos suficientes)")
        return 0, 0, False
    if score < 10:
        print(f"  ! alinhamento fraco (inliers={score}); use o vinculo manual na GUI")
        return 0, score, mirror

    wb = alvo_img.shape[1]
    pts = transform_lib.aplicar_h(H, [(p["cx"], p["cy"]) for p in ref_vd["pads"]])
    if mirror:
        pts = [(wb - x, y) for x, y in pts]

    dists = []
    for i, (x, y) in enumerate(pts):
        for j, q in enumerate(alvo_vd["pads"]):
            d = ((x - q["cx"]) ** 2 + (y - q["cy"]) ** 2) ** 0.5
            dists.append((d, i, j))
    dists.sort(key=lambda t: t[0])

    usados_a: set[int] = set()
    usados_b: set[int] = set()
    pares = []
    for d, i, j in dists:
        if i in usados_a or j in usados_b:
            continue
        p = ref_vd["pads"][i]
        q = alvo_vd["pads"][j]
        tol = max(12.0, max(p.get("w", 12), q.get("w", 12), p.get("h", 12), q.get("h", 12)))
        if d > tol:
            continue
        pares.append((p, q))
        usados_a.add(i)
        usados_b.add(j)

    for p, q in pares:
        uid = p.get("link") or q.get("link") or f"lk_{uuid.uuid4().hex[:12]}"
        p["link"] = uid
        q["link"] = uid

    print(f"  alinhamento: {score} inliers{' + espelho' if mirror else ''}; "
          f"{len(pares)} pad(s) passante(s) vinculado(s)")
    return len(pares), score, mirror


def main() -> int:
    ap = argparse.ArgumentParser(description="Detecta pads e vincula passantes entre visoes")
    ap.add_argument("--sessao", required=True, help="Caminho do sessao_v87.json")
    ap.add_argument("--forcar", action="store_true", help="Redetecta mesmo se a visao ja tem pads")
    ap.add_argument("--sens", type=float, default=0.55, help="Sensibilidade do detector smart (0.30-0.90)")
    ap.add_argument("--escala", type=float, default=None, help="Escala do detector (ex.: 0.7); padrao = slider")
    ap.add_argument("--sem-vincular", action="store_true", help="So detecta, nao vincula")
    args = ap.parse_args()

    sessao = os.path.abspath(args.sessao)
    if not os.path.isfile(sessao):
        print(f"Sessao nao encontrada: {sessao}")
        return 1
    pasta_sessao = os.path.dirname(sessao)

    with open(sessao, "r", encoding="utf-8") as f:
        data = json.load(f)
    views = data.get("views")
    if not isinstance(views, dict) or not views:
        print("Sessao sem 'views' (formato antigo). Abra e salve no app v11 primeiro.")
        return 1

    print(f"Sessao: {sessao}")
    print(f"Visoes: {', '.join(views)}")

    imagens: dict[str, object] = {}
    total_pads = 0
    print("\n[1/3] Detectando pads...")
    for nome, vd in views.items():
        print(f"- {nome.upper()}")
        qtd, _ = detectar_view(vd, pasta_sessao, args.forcar, args.sens, args.escala)
        total_pads += qtd
        caminho = resolver_imagem(str(vd.get("img_path") or ""), pasta_sessao)
        if caminho:
            imagens[nome] = ler_imagem(caminho)

    if args.sem_vincular:
        print("\nVinculo ignorado (--sem-vincular).")
    else:
        print("\n[2/3] Vinculando pads passantes...")
        ref = "frente" if "frente" in views else next(iter(views))
        ref_vd, ref_img = views[ref], imagens.get(ref)
        if ref_img is None:
            print(f"  ! imagem da visao de referencia ({ref}) indisponivel")
        else:
            for nome, vd in views.items():
                if nome == ref:
                    continue
                img = imagens.get(nome)
                if img is None:
                    continue
                print(f"- {ref.upper()} <-> {nome.upper()}")
                vincular(ref_vd, ref_img, vd, img)

    # [3/3] Consistencia do payload: topo = visao atual
    print("\n[3/3] Salvando sessao...")
    ref = "frente" if "frente" in views else next(iter(views))
    atual = data.get("view_atual")
    if atual not in views:
        atual = ref
    vd_atual = views[atual]
    data["pads"] = vd_atual.get("pads") or []
    data["measurements"] = vd_atual.get("measurements") or {}
    data["nets"] = vd_atual.get("nets") or []
    data["componentes"] = vd_atual.get("componentes") or []
    data["next_id"] = vd_atual.get("next_id") or 1
    data["next_net_id"] = vd_atual.get("next_net_id") or 1
    data["next_comp_id"] = vd_atual.get("next_comp_id") or 1
    data["next_anot_id"] = vd_atual.get("next_anot_id") or 1
    data["img_path"] = vd_atual.get("img_path")
    data["view_atual"] = atual
    data.setdefault("versao", "v11.2-views")

    _backup_sessao(sessao)
    tmp = sessao + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, sessao)

    print(f"\nOK: {total_pads} pads no total.")
    for nome, vd in views.items():
        pads = vd.get("pads") or []
        links = sum(1 for p in pads if p.get("link"))
        print(f"  {nome.upper():8s}: {len(pads):4d} pads | {links:4d} vinculados")
    print(f"Backup: {sessao}.bak (rotativo)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
