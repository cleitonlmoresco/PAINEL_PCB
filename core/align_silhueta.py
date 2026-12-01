"""
Alinhamento automatico FRENTE -> VERSO de placas de circuito impresso.

O verso e a mesma placa fotografada pelo lado oposto: a imagem e espelhada
horizontalmente em relacao a frente.  O metodo combina duas informacoes:

  1. SILHUETA -- a placa e segmentada na foto da frente com GrabCut (a frente tem
     bom contraste com o fundo) e o contorno e casado com o mapa de bordas da foto
     do verso por correlacao, varrendo escala, rotacao, espelhamento e translacao.
     O kernel da correlacao tem sinal (+ no contorno, - num anel em volta), o que
     impede a deformacao de "encolher" para dentro de uma regiao cheia de bordas.

  2. RECORTES (furos e ranhuras) -- furos passantes e ranhuras existem nos dois
     lados e sao correspondencias fisicas exatas.  Depois do casamento grosso da
     silhueta, os recortes da frente sao projetados no verso; os que caem perto de
     um recorte do verso viram correspondencias e uma similaridade e ajustada por
     minimos quadrados (com espelhamento).  Isso corrige a pequena deriva que a
     silhueta sozinha tem (a espessura da placa desloca a silhueta).

Retorna sempre uma matriz 3x3 em coordenadas das imagens ORIGINAIS.

Uso:
    from core import align_silhueta
    al = align_silhueta.alinhar(img_frente, img_verso)
    pts_verso, info = align_silhueta.mapear_frente_para_verso(
        img_frente, img_verso, pads_frente, alinhamento=al)

Dependencias: numpy, opencv-python (cv2).
"""
from __future__ import annotations


import math

import cv2
import numpy as np

# =====================================================================  basicos


def _prep(img, lado):
    """Reduz a imagem mantendo a proporcao. Retorna (imagem_reduzida, fator)."""
    f = float(lado) / max(img.shape[:2])
    if f >= 1.0:
        return img.copy(), 1.0
    return cv2.resize(img, None, fx=f, fy=f, interpolation=cv2.INTER_AREA), f


def _maior_comp(mask, area_min_rel=0.02):
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask, 8)
    if n <= 1:
        return None
    areas = stats[1:, 4]
    i = int(np.argmax(areas)) + 1
    if areas[i - 1] < area_min_rel * mask.size:
        return None
    return (lab == i).astype(np.uint8) * 255


def _preencher(mask):
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    out = np.zeros_like(mask)
    if cnts:
        cv2.drawContours(out, cnts, -1, 255, -1)
    return out


def _contorno(mask, n=None):
    cnts, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not cnts:
        return None
    c = max(cnts, key=cv2.contourArea).reshape(-1, 2).astype(np.float64)
    if n and len(c) > n:
        c = c[np.linspace(0, len(c) - 1, n).astype(int)]
    return c


def _amostra(img, X):
    h, w = img.shape[:2]
    x = np.clip(X[:, 0], 0, w - 1.001)
    y = np.clip(X[:, 1], 0, h - 1.001)
    x0 = np.floor(x).astype(int)
    y0 = np.floor(y).astype(int)
    fx = x - x0
    fy = y - y0
    return (img[y0, x0] * (1 - fx) * (1 - fy) + img[y0, x0 + 1] * fx * (1 - fy) +
            img[y0 + 1, x0] * (1 - fx) * fy + img[y0 + 1, x0 + 1] * fx * fy)


def _normais(P):
    d = np.roll(P, -1, axis=0) - np.roll(P, 1, axis=0)
    n = np.column_stack([-d[:, 1], d[:, 0]])
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-9)


def _aplicar(H, P):
    P = np.asarray(P, dtype=np.float64).reshape(-1, 2)
    return (np.column_stack([P, np.ones(len(P))]) @ H.T)[:, :2]


def aplicar_H(H, pts):
    """Aplica a matriz H (3x3) a uma lista de pontos (x, y). API publica."""
    return _aplicar(H, pts)


# =================================================================  segmentacao


def mascara_placa(img, margem=0.05, iters=8):
    """Mascara da placa na foto da FRENTE (GrabCut com retangulo interno)."""
    h, w = img.shape[:2]
    m = np.zeros((h, w), np.uint8)
    rect = (int(w * margem), int(h * margem),
            int(w * (1 - 2 * margem)), int(h * (1 - 2 * margem)))
    bgd = np.zeros((1, 65), np.float64)
    fgd = np.zeros((1, 65), np.float64)
    cv2.grabCut(img, m, rect, bgd, fgd, iters, cv2.GC_INIT_WITH_RECT)
    b = np.where((m == cv2.GC_FGD) | (m == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    k = max(3, (min(h, w) // 100) | 1)
    b = cv2.morphologyEx(b, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8), iterations=2)
    b = cv2.morphologyEx(b, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    mc = _maior_comp(b)
    return mc if mc is not None else b


def mapa_bordas(img, blur=1.2, percentil=90.0, sigma=1.5):
    """Densidade de bordas normalizada em [0,1] (float32)."""
    g = cv2.GaussianBlur(cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32), (0, 0), blur)
    gx = cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    lim = max(25.0, float(np.percentile(mag, percentil)))
    e = (mag > lim).astype(np.float32)
    return cv2.GaussianBlur(e, (0, 0), sigma)


# ====================================================================  recortes


def candidatos_recortes(img, limiar=22.0):
    """Blobs compactos que destoam do entorno local (furos e ranhuras da placa).

    Retorna [(cx, cy, area, circularidade, aspecto, sinal), ...] ordenado por area.
    """
    h, w = img.shape[:2]
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY).astype(np.float32)
    med = cv2.GaussianBlur(g, (0, 0), max(8.0, min(h, w) * 0.012))
    dif = g - med
    a_img = float(h * w)
    out = []
    for sinal in (1, -1):
        m = ((sinal * dif) > limiar).astype(np.uint8) * 255
        m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        for c in cnts:
            a = cv2.contourArea(c)
            if a < 4e-5 * a_img or a > 2e-2 * a_img:
                continue
            x, y, ww, hh = cv2.boundingRect(c)
            if ww < 5 or hh < 5:
                continue
            per = cv2.arcLength(c, True)
            if per <= 0:
                continue
            circ = 4 * math.pi * a / (per * per)
            asp = max(ww, hh) / max(1, min(ww, hh))
            if circ < 0.30 or asp > 3.2:
                continue
            M = cv2.moments(c)
            if M["m00"] == 0:
                continue
            out.append((M["m10"] / M["m00"], M["m01"] / M["m00"],
                        float(a), float(circ), float(asp), sinal))
    out.sort(key=lambda t: -t[2])
    return out


def _dedup(cands, tol):
    out = []
    for c in cands:
        if all(math.hypot(c[0] - o[0], c[1] - o[1]) > tol for o in out):
            out.append(c)
    return out


# ===================================================================  geometrico


def similaridade(p0, p1, q0, q1, mirror):
    """Similaridade exata que leva (p0,p1) em (q0,q1), com espelhamento opcional."""
    a = np.array([p1[0] - p0[0], p1[1] - p0[1]], float)
    b = np.array([q1[0] - q0[0], q1[1] - q0[1]], float)
    a[0] *= mirror
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na < 1e-9 or nb < 1e-9:
        return None
    s = nb / na
    th = math.atan2(b[1], b[0]) - math.atan2(a[1], a[0])
    R = np.array([[math.cos(th), -math.sin(th)], [math.sin(th), math.cos(th)]])
    A = s * R @ np.diag([mirror, 1.0])
    H = np.eye(3)
    H[:2, :2] = A
    H[:2, 2] = np.array(q0, float) - A @ np.array(p0, float)
    return H


def similaridade_ls(P, Q, mirror):
    """Similaridade (Umeyama) com espelhamento por minimos quadrados. P,Q: Nx2.

    Retorna H 3x3 tal que  H @ [x, y, 1] = ponto correspondente em Q
    (o espelhamento ja esta embutido em H).
    """
    P = np.asarray(P, float)
    Q = np.asarray(Q, float)
    if len(P) < 2:
        return None
    Pm = P.copy()
    Pm[:, 0] *= mirror
    mp = Pm.mean(axis=0)
    mq = Q.mean(axis=0)
    Xc = Pm - mp
    Yc = Q - mq
    C = Yc.T @ Xc / len(P)
    U, D, Vt = np.linalg.svd(C)
    S = np.eye(2)
    if np.linalg.det(U) * np.linalg.det(Vt) < 0:
        S[1, 1] = -1
    R = U @ S @ Vt
    var = (Xc ** 2).sum() / len(P)
    if var < 1e-12:
        return None
    s = float(np.trace(np.diag(D) @ S) / var)
    H = np.eye(3)
    H[:2, :2] = s * R @ np.diag([mirror, 1.0])
    H[:2, 2] = mq - s * R @ mp
    return H


def similaridade_robusta(P, Q, mirror, iteracoes=4, corte=2.5):
    """Similaridade P->Q descartando correspondencias fora do padrao (robusta).

    Usa mediana + MAD para cortar outliers e refaz o ajuste.  Serve para
    refinar o alinhamento grosso usando os pads que ja casaram."""
    P = np.asarray(P, float).reshape(-1, 2)
    Q = np.asarray(Q, float).reshape(-1, 2)
    if len(P) < 4:
        return similaridade_ls(P, Q, mirror)
    H = similaridade_ls(P, Q, mirror)
    for _ in range(iteracoes):
        if H is None:
            return None
        R = np.linalg.norm(_aplicar(H, P) - Q, axis=1)
        med = float(np.median(R))
        mad = float(np.median(np.abs(R - med))) + 1e-9
        keep = R <= med + corte * 1.4826 * mad
        if keep.all() or keep.sum() < 4:
            break
        P = P[keep]
        Q = Q[keep]
        H = similaridade_ls(P, Q, mirror)
    return H


# ==============================================================  busca global


def _kernel(P, shape, offs):
    h, w = shape
    k = np.zeros((h, w), np.float32)
    n = float(len(P))
    xi = np.round(P[:, 0]).astype(int)
    yi = np.round(P[:, 1]).astype(int)
    ok = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
    np.add.at(k, (yi[ok], xi[ok]), 1.0 / n)
    if offs:
        peso = -1.0 / (len(offs) * n)
        for dx, dy in offs:
            Q = P + np.array([dx, dy])
            xi = np.round(Q[:, 0]).astype(int)
            yi = np.round(Q[:, 1]).astype(int)
            ok = (xi >= 0) & (xi < w) & (yi >= 0) & (yi < h)
            np.add.at(k, (yi[ok], xi[ok]), peso)
    return k


def busca_similaridade(P, E, escalas, angulos, mirrors, dist_anel=10.0):
    """Varre (escala, angulo, espelhamento); a translacao vem da correlacao com E."""
    H, W = E.shape
    Pc = P.mean(axis=0)
    P0 = P - Pc
    n0 = _normais(P)
    pad = int(dist_anel) + 4
    Ep = cv2.copyMakeBorder(E, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=0.0)
    res = []
    for mx in mirrors:
        P0m = P0 * [mx, 1.0]
        for s in escalas:
            for ang in angulos:
                ct, st = math.cos(ang), math.sin(ang)
                R = np.array([[ct, -st], [st, ct]])
                Q = s * (P0m @ R.T)
                qmin = Q.min(axis=0)
                qmax = Q.max(axis=0)
                w = int(math.ceil(qmax[0] - qmin[0])) + 1
                h = int(math.ceil(qmax[1] - qmin[1])) + 1
                if w >= W - 2 * pad or h >= H - 2 * pad:
                    continue
                Qs = Q - qmin
                Rn = (R @ np.diag([mx, 1.0]) @ n0.T).T * s
                offs = []
                for d in (dist_anel, -dist_anel):
                    offs.extend(zip(*(Rn * d).T))
                k = _kernel(Qs, (h, w), offs)
                r = cv2.matchTemplate(Ep, k, cv2.TM_CCORR)
                _, mv, _, ml = cv2.minMaxLoc(r)
                tx = ml[0] - pad - qmin[0]
                ty = ml[1] - pad - qmin[1]
                Hm = np.eye(3)
                A = s * R @ np.diag([mx, 1.0])
                Hm[:2, :2] = A
                Hm[:2, 2] = np.array([tx, ty]) - A @ Pc
                res.append({"score": float(mv), "s": float(s), "ang": float(ang),
                            "mx": int(mx), "H": Hm})
    res.sort(key=lambda z: -z["score"])
    return res


# ==========================================================  casamento recortes


def casar_recortes(H, cand_f, cand_v, tol, mirror):
    """Casa recortes da frente com recortes do verso depois de aplicar H.

    Retorna (pares_f, pares_v, residuos) das correspondencias mutuas dentro de tol.
    """
    if not cand_f or not cand_v:
        return [], [], []
    Pf = np.array([c[:2] for c in cand_f], float)
    Qv = np.array([c[:2] for c in cand_v], float)
    X = _aplicar(H, Pf)
    d = np.linalg.norm(X[:, None, :] - Qv[None, :, :], axis=2)
    j = np.argmin(d, axis=1)
    dj = d[np.arange(len(X)), j]
    i2 = np.argmin(d, axis=0)
    mut = i2[j] == np.arange(len(X))
    sel = (dj < tol) & mut
    idx = np.where(sel)[0]
    return [Pf[i] for i in idx], [Qv[j[i]] for i in idx], [float(dj[i]) for i in idx]


# ===================================================================  pipeline


class Alinhamento:
    """Resultado do alinhamento frente -> verso."""

    def __init__(self):
        self.H = None              # 3x3 nas coordenadas das imagens originais
        self.espelhado = None      # -1 = verso e a frente espelhada (caso normal)
        self.escala = None         # escala frente -> verso nas imagens originais
        self.metodo = ""
        self.score = None
        self.info = {}
        self.mascara_frente = None
        self.contorno_frente = None

    def __repr__(self):
        e = "?" if self.escala is None else f"{self.escala:.4f}"
        return (f"Alinhamento(metodo={self.metodo!r}, espelhado={self.espelhado}, "
                f"escala={e}, score={self.score})")


def alinhar(img_frente, img_verso, lado=1000, espelhado=None, verbose=False):
    """Estima a transformacao que leva coordenadas da FRENTE para o VERSO.

    Parametros
    ----------
    img_frente, img_verso : np.ndarray BGR
    lado : maior dimensao do processamento interno
    espelhado : None (decide automaticamente), -1 ou +1 para forcar

    Retorna um Alinhamento; .H e a matriz 3x3 tal que p_verso = H @ [x, y, 1].
    """
    out = Alinhamento()
    frm, ff = _prep(img_frente, lado)
    vem, fv = _prep(img_verso, lado)
    out.info.update(escala_frente=ff, escala_verso=fv,
                    shape_frente=frm.shape[:2], shape_verso=vem.shape[:2])

    # ---- 1. silhueta da frente
    mfr = mascara_placa(frm)
    if mfr is None or (mfr > 0).sum() < 0.02 * mfr.size:
        raise RuntimeError("nao foi possivel segmentar a placa na foto da frente")
    out.mascara_frente = mfr
    P = _contorno(mfr, 500)
    if P is None or len(P) < 50:
        raise RuntimeError("contorno da placa da frente invalido")
    out.contorno_frente = P
    out.info["bbox_frente"] = cv2.boundingRect(P.astype(np.float32))

    # ---- 2. bordas do verso
    E = mapa_bordas(vem, percentil=90.0, sigma=1.5)

    # ---- 3. busca grossa (todos os espelhamentos) + refino local
    escala_min, escala_max = 0.40, 1.70
    dist_anel = max(6.0, 0.010 * lado)
    cand = busca_similaridade(P, E,
                              escalas=np.arange(escala_min, escala_max, 0.03),
                              angulos=np.deg2rad(np.arange(-10, 10.1, 2.0)),
                              mirrors=((-1, 1) if espelhado is None else (int(espelhado),)),
                              dist_anel=dist_anel)
    if not cand:
        raise RuntimeError("busca de similaridade sem candidatos")
    melhor_por_espelho = {}
    for c in cand:
        melhor_por_espelho.setdefault(c["mx"], c)

    finos = []
    for mx, c0 in melhor_por_espelho.items():
        s0, a0 = c0["s"], c0["ang"]
        fine = busca_similaridade(
            P, E,
            escalas=np.arange(max(0.2, s0 - 0.04), s0 + 0.041, 0.01),
            angulos=np.deg2rad(np.arange(math.degrees(a0) - 3, math.degrees(a0) + 3.1, 0.75)),
            mirrors=(mx,), dist_anel=dist_anel)
        finos.append(fine[0] if fine else c0)

    # ---- 4. recortes: decidem o espelhamento e refinam
    tol_dedup = max(5.0, 0.010 * lado)
    cand_f = _dedup(candidatos_recortes(frm), tol_dedup)[:20]
    cand_v = _dedup(candidatos_recortes(vem), tol_dedup)[:20]
    out.info["n_recortes_frente"] = len(cand_f)
    out.info["n_recortes_verso"] = len(cand_v)

    avaliacoes = []
    for c in finos:
        mx = c["mx"]
        H0 = c["H"]
        tol = max(10.0, 0.030 * lado)
        Pf, Qv, res = casar_recortes(H0, cand_f, cand_v, tol, mx)
        H = H0
        for _ in range(3):
            if len(Pf) < 2:
                break
            Hn = similaridade_ls(Pf, Qv, mx)
            if Hn is None:
                break
            Pf2, Qv2, res2 = casar_recortes(Hn, cand_f, cand_v, tol, mx)
            if len(Pf2) < 2:
                break
            H, Pf, Qv, res = Hn, Pf2, Qv2, res2
            tol = max(6.0, tol * 0.7)
        n = len(Pf)
        rms = float(np.sqrt(np.mean(np.square(res)))) if res else 1e9
        avaliacoes.append({"espelhado": mx, "n": n, "rms": rms, "H": H, "score": c["score"]})

    avaliacoes.sort(key=lambda a: (-a["n"], a["rms"], -a["score"]))
    escolha = avaliacoes[0]
    out.espelhado = escolha["espelhado"]
    out.H = escolha["H"]
    out.score = escolha["score"]
    out.info["avaliacoes"] = [{k: v for k, v in a.items() if k != "H"} for a in avaliacoes]
    out.info["n_recortes_casados"] = escolha["n"]
    out.info["rms_recortes_px_pequena"] = escolha["rms"]
    if escolha["n"] >= 2:
        out.metodo = "silhueta+recortes"
    else:
        out.metodo = "silhueta"

    # ---- 5. converte para as coordenadas originais
    out.H = np.diag([1.0 / fv, 1.0 / fv, 1.0]) @ out.H @ np.diag([ff, ff, 1.0])
    out.escala = math.hypot(out.H[0, 0], out.H[1, 0])
    if verbose:
        print(f"[alinhar] {out.metodo} espelhado={out.espelhado} "
              f"recortes={escolha['n']} rms={escolha['rms']:.2f}px "
              f"escala={out.escala:.4f}")
    return out


def mapear_frente_para_verso(img_frente, img_verso, pts_frente, lado=1000,
                             alinhamento=None):
    """Mapeia pontos/pads da foto da FRENTE para a foto do VERSO.

    Parametros
    ----------
    img_frente, img_verso : np.ndarray BGR (imagens originais, sem reducao)
    pts_frente : sequencia de (x, y) ou de dicts com 'cx'/'cy' (ou 'x'/'y')
    lado : maior dimensao do processamento interno (coordenadas de saida sao sempre
        as das imagens originais)
    alinhamento : Alinhamento ja calculado (evita refazer a busca)

    Retorna
    -------
    (pts_verso, info)
        pts_verso : mesma forma da entrada
        info : {'H', 'espelhado', 'escala', 'metodo', 'score', 'n_recortes'}
    """
    if alinhamento is None:
        alinhamento = alinhar(img_frente, img_verso, lado=lado)

    H = alinhamento.H
    if len(pts_frente) == 0:
        return [], _info(alinhamento)

    dicts = isinstance(pts_frente[0], dict)
    if dicts:
        xy = np.array([[float(p.get("cx", p.get("x", 0.0))),
                        float(p.get("cy", p.get("y", 0.0)))] for p in pts_frente])
    else:
        xy = np.array([[float(p[0]), float(p[1])] for p in pts_frente])

    q = _aplicar(H, xy)

    if dicts:
        saida = []
        for p, (x, y) in zip(pts_frente, q):
            d = dict(p)
            d["cx"] = int(round(x))
            d["cy"] = int(round(y))
            d["x"] = d["cx"]
            d["y"] = d["cy"]
            saida.append(d)
    else:
        saida = [(float(x), float(y)) for x, y in q]
    return saida, _info(alinhamento)


def _info(a):
    return {
        "H": a.H.copy(),
        "espelhado": a.espelhado,
        "escala": float(a.escala) if a.escala is not None else None,
        "metodo": a.metodo,
        "score": a.score,
        "n_recortes": a.info.get("n_recortes_casados", 0),
    }
