"""Cor e tom: amarelado, balanço de branco, exposição, contraste e (em foto P&B) o tom sépia ou neutro.

Nada é colorizado: foto P&B continua P&B; o "sépia" só tinge o cinza, como no papel de época.
"""
import cv2
import numpy as np

# Tom sépia de foto de estúdio antiga: sombras marrom-escuras, claros creme (a, b no LAB do OpenCV, centro 128)
SEPIA = {"a": 5.0, "b": 14.0}


def luz_de_foto_mono(rgb):
    """Cinza de uma foto P&B/sépia manchada: pesa menos o azul, onde manchas amarelas aparecem mais."""
    r, g, b = rgb[..., 0].astype(np.float32), rgb[..., 1].astype(np.float32), rgb[..., 2].astype(np.float32)
    return r * 0.42 + g * 0.46 + b * 0.12


def nivelar_iluminacao(L, forca=0.35):
    """Luz desigual (um lado mais escuro, centro mais claro): divide pela luz de fundo, só um tanto."""
    lado = max(L.shape)
    k = int(lado / 6) | 1
    fundo = cv2.GaussianBlur(L, (k, k), 0)
    plano = L / np.maximum(fundo, 8) * float(np.median(fundo))
    return L * (1 - forca) + plano * forca


def tons(L, contraste=0.5, exposicao=True):
    """Pretos e brancos no lugar, curva em S suave e contraste local leve. L em 0..255."""
    baixo, alto = np.percentile(L, 0.3), np.percentile(L, 99.9)
    original = np.clip(L / 255, 0, 1)
    x = np.clip((L - baixo) / max(alto - baixo, 1), 0, 1)
    # Esticar tudo realça a mancha fraca da pele junto: estica só parte do caminho
    x = original * 0.35 + x * 0.65
    if exposicao:
        # Meio-tom perto do meio, devagar (gamma limitado)
        mediana = float(np.median(x))
        # Só escurece meio-tom (gama >= 1): clarear foto antiga joga a pele no mesmo branco das roupas
        gama = np.clip(np.log(0.5) / np.log(max(mediana, 1e-3)), 1.0, 1.25)
        x = x ** gama
    # Ombro macio nos claros: pele clara não estoura em branco chapado (eram as manchas de luz no rosto)
    joelho = 0.6
    acima = np.clip(x - joelho, 0, None)
    x = np.where(x > joelho, joelho + (1 - joelho) * (1 - np.exp(-acima / (1 - joelho) * 1.6)) / (1 - np.exp(-1.6)), x)
    # Branco final contido: em foto antiga a pele costuma estar quase tão clara quanto a roupa branca,
    # e levar o mais claro a 100% leva o rosto junto (vira mancha de luz)
    x = 0.03 + x * 0.86
    # S suave: realça meio-tons sem estourar
    s = x - contraste * 0.18 * np.sin(2 * np.pi * x) / (2 * np.pi) * 2
    x = np.clip(x * (1 - contraste) + s * contraste, 0, 1)
    y = (x * 255).astype(np.uint8)
    # Contraste local bem pouco: com mais, o rosto fica manchado de luz e sombra e o fundo vira aquarela
    clahe = cv2.createCLAHE(clipLimit=1.05 + contraste * 0.5, tileGridSize=(4, 4)).apply(y)
    return y * (1 - 0.12 * contraste) + clahe * (0.12 * contraste)


def tingir(L, tom="sepia", forca=1.0):
    """Cinza -> RGB neutro ou sépia (mais tinta nos meios-tons, quase nada no preto e no branco puros)."""
    L8 = np.clip(L, 0, 255).astype(np.float32)
    if tom == "neutro":
        g = L8.astype(np.uint8)
        return np.dstack([g, g, g])
    meio = np.clip(np.sin(np.clip(L8 / 255, 0, 1) * np.pi), 0, 1) ** 0.8   # sin(pi) sai -1e-16: sem o clip, vira NaN
    a = 128 + SEPIA["a"] * forca * meio
    b = 128 + SEPIA["b"] * forca * (0.35 + 0.65 * meio)
    return cv2.cvtColor(np.dstack([L8, a, b]).astype(np.uint8), cv2.COLOR_LAB2RGB)


def corrigir_colorida(rgb, forca=1.0):
    """Foto colorida desbotada: tira a dominante (amarelado), devolve contraste e um pouco de saturação."""
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    for c in (1, 2):
        # Balanço de branco: puxa a média dos tons claros e médios para o neutro
        canal = lab[..., c]
        neutro = np.median(canal[lab[..., 0] > np.percentile(lab[..., 0], 40)])
        lab[..., c] = canal - (neutro - 128) * 0.8 * forca
    lab[..., 0] = tons(lab[..., 0], contraste=0.4 * forca)
    for c in (1, 2):
        lab[..., c] = 128 + (lab[..., c] - 128) * (1 + 0.25 * forca)
    return cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB)
