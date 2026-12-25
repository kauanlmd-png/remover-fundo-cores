"""O que a foto precisa: mede cor, ruído, nitidez, contraste e exposição para ligar só as etapas úteis."""
import cv2
import numpy as np


def _lab(rgb):
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)


def eh_monocromatica(rgb):
    """P&B ou sépia: a cor varia pouco de um lugar para outro (manchas pequenas não contam)."""
    lab = _lab(cv2.resize(rgb, (256, 256), interpolation=cv2.INTER_AREA))
    a, b = lab[..., 1] - 128, lab[..., 2] - 128
    return float(np.percentile(np.hypot(a - np.median(a), b - np.median(b)), 80)) < 9


def ruido(cinza):
    """Desvio do ruído (escala 0..255), estimado nas partes lisas pela diferença para uma versão suavizada."""
    g = cinza.astype(np.float32)
    resto = g - cv2.GaussianBlur(g, (0, 0), 1.2)
    borda = cv2.Laplacian(cv2.GaussianBlur(g, (0, 0), 2), cv2.CV_32F)
    lisas = np.abs(borda) < np.percentile(np.abs(borda), 50)
    return float(np.std(resto[lisas]) * 1.6)


def analisar(rgb):
    lab = _lab(rgb)
    L = lab[..., 0] * 100 / 255
    cinza = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    mono = eh_monocromatica(rgb)
    b_medio = float(np.median(lab[..., 2]) - 128)
    a_medio = float(np.median(lab[..., 1]) - 128)
    info = {
        "monocromatica": mono,
        "amarelado": b_medio,                # > 6: puxado para o amarelo/sépia
        "dominante": (a_medio, b_medio),
        "ruido": ruido(cinza),
        "nitidez": float(cv2.Laplacian(cv2.resize(cinza, (512, round(512 * cinza.shape[0] / cinza.shape[1]))), cv2.CV_32F).var()),
        "contraste": float(np.percentile(L, 99) - np.percentile(L, 1)),
        "exposicao": float(np.median(L)),
        "tamanho": (rgb.shape[1], rgb.shape[0]),
    }
    info["precisa"] = {
        "cor": abs(b_medio) > 4 or abs(a_medio) > 4 or info["contraste"] < 70,
        "ruido": info["ruido"] > 3.0,
        "ampliar": max(info["tamanho"]) < 1600,
    }
    return info
