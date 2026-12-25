"""Danos de foto antiga. Nada aqui inventa conteúdo:

- manchas de cor: corrigidas na cor e na luz que a mancha puxou, mantendo a textura que está por baixo
- mofo esbranquiçado: a luz volta para a da vizinhança, a textura fica
- pontos e riscos finos: preenchidos pela vizinhança (cv2.inpaint), só se forem pequenos
Áreas grandes demais não são preenchidas; o relatório avisa.
"""
import cv2
import numpy as np

AREA_MAXIMA_PONTO = 0.0015    # um ponto/risco maior que isso (fração da foto) não é preenchido


def _desvio_local(canal, raio):
    """Quanto cada pixel foge da média da vizinhança (escala grande = fundo da região)."""
    k = int(raio) | 1
    return canal - cv2.GaussianBlur(canal, (k, k), 0)


def manchas_de_cor(rgb, forca=1.0, monocromatica=False):
    """Mancha amarela, marrom, azulada: a cor fora do normal da região volta ao normal, e a luz que ela escureceu também.

    Em foto P&B/sépia toda cor que destoa do tom geral é dano; em foto colorida só desvios fortes e localizados.
    Devolve (rgb, mascara_das_manchas).
    """
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    L, a, b = lab[..., 0], lab[..., 1], lab[..., 2]
    lado = max(rgb.shape[:2])
    raio = lado / 12
    if monocromatica:
        a_fundo = np.full_like(a, np.median(a))
        b_fundo = np.full_like(b, np.median(b))
    else:
        a_fundo = cv2.GaussianBlur(a, (int(raio) | 1, int(raio) | 1), 0)
        b_fundo = cv2.GaussianBlur(b, (int(raio) | 1, int(raio) | 1), 0)
    da, db = a - a_fundo, b - b_fundo
    desvio = np.hypot(da, db)
    limite = 2.5 if monocromatica else 10.0
    mascara = cv2.GaussianBlur(np.clip((desvio - limite) / 6.0, 0, 1), (0, 0), 3)
    # A mancha também mexe na luz. Quanto: regressão do desvio de luz (banda média) contra o desvio de cor,
    # só onde há mancha. Tirando essa parte, sobra a luz da foto de verdade.
    banda = _desvio_local(L, raio / 3) - _desvio_local(L, 3)
    da_m, db_m = _desvio_local(da, raio / 3), _desvio_local(db, raio / 3)
    onde = mascara > 0.3
    if onde.sum() > 500:
        X = np.stack([da_m[onde], db_m[onde]], 1)
        coef, *_ = np.linalg.lstsq(X, banda[onde], rcond=None)
        L = L - forca * mascara * (da_m * coef[0] + db_m * coef[1])
    a = a - forca * mascara * da
    b = b - forca * mascara * db
    saida = cv2.cvtColor(np.clip(np.dstack([L, a, b]), 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB)
    return saida, mascara > 0.3


def mofo(rgb, forca=1.0):
    """Manchas esbranquiçadas (mais claras e sem cor que a vizinhança): a luz volta para a do entorno."""
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    L = lab[..., 0]
    lado = max(rgb.shape[:2])
    entorno = cv2.medianBlur(np.clip(L, 0, 255).astype(np.uint8), (int(lado / 60) | 1)).astype(np.float32)
    croma = np.hypot(lab[..., 1] - 128, lab[..., 2] - 128)
    claro_demais = np.clip((L - entorno - 10) / 15, 0, 1) * (croma < 12)
    # Só o que é mancha (bolhas médias), não o branco de roupa: componentes nem minúsculos nem enormes
    marcas = (claro_demais > 0.3).astype(np.uint8)
    n, rot, st, _ = cv2.connectedComponentsWithStats(marcas, 8)
    total = rgb.shape[0] * rgb.shape[1]
    manter = np.zeros(n, bool)
    for i in range(1, n):
        manter[i] = 30 < st[i, 4] < total * 0.004
    peso = cv2.GaussianBlur(claro_demais * manter[rot], (0, 0), 2) * forca
    lab[..., 0] = L * (1 - peso) + entorno * peso
    return cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB), peso > 0.2


def pontos_e_riscos(rgb, forca=1.0):
    """Poeira, pontos de mofo escuros e riscos finos. Devolve (rgb, mascara, area_grande_demais)."""
    cinza = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    lado = max(cinza.shape)
    k = 5 if lado < 1500 else 7
    diferenca = np.abs(cinza.astype(np.int16) - cv2.medianBlur(cinza, k).astype(np.int16))
    limite = 30 - 10 * min(forca, 1.5)
    marcas = (diferenca > limite).astype(np.uint8)
    n, rot, st, _ = cv2.connectedComponentsWithStats(marcas, 8)
    total = cinza.size
    alvo = np.zeros(n, bool)
    grandes = 0
    for i in range(1, n):
        w, h, area = st[i, 2], st[i, 3], st[i, 4]
        if area < 3:
            continue
        fino = max(w, h) / max(min(w, h), 1) > 3.5 or area / max(w * h, 1) < 0.3
        pontinho = area < 60 and max(w, h) < 12
        if not (fino or pontinho):
            continue
        if area > total * AREA_MAXIMA_PONTO:
            grandes += area
            continue
        alvo[i] = True
    mascara = alvo[rot].astype(np.uint8)
    if mascara.any():
        mascara = cv2.dilate(mascara, np.ones((3, 3), np.uint8))
        rgb = cv2.inpaint(rgb, mascara, 3, cv2.INPAINT_TELEA)
    return rgb, mascara > 0, grandes / total
