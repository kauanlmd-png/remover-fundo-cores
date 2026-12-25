"""Aumentar resolução com o Real-ESRGAN: 2x (real_esrgan_x2) ou 4x (General x4v3), sempre em blocos.

Mantém a proporção: nada é cortado nem esticado. `fidelidade` mistura a ampliação comum (fiel) com o detalhe
que a IA estimou, para quem quer o mínimo de detalhe inventado.
"""
from pathlib import Path

import cv2
import numpy as np

PASTA = Path(__file__).resolve().parent.parent / "modelos"
_sessoes = {}


def _ia(nome):
    if nome not in _sessoes:
        import onnxruntime as ort

        import ia_local; _sessoes[nome] = ia_local.sessao(PASTA / nome)
    return _sessoes[nome]


def liberar():
    _sessoes.clear()


def _x2(rgb, progresso, pedaco=320, sobra=16):
    s = _ia("real_esrgan_x2.onnx")
    entrada = rgb.astype(np.float32) / 255.0
    a, l = rgb.shape[:2]
    saida = np.zeros((a * 2, l * 2, 3), np.float32)
    blocos = [(y, x) for y in range(0, a, pedaco) for x in range(0, l, pedaco)]
    for n, (y, x) in enumerate(blocos):
        y0, x0, y1, x1 = max(y - sobra, 0), max(x - sobra, 0), min(y + pedaco + sobra, a), min(x + pedaco + sobra, l)
        bloco = entrada[y0:y1, x0:x1]
        bloco = np.pad(bloco, ((0, bloco.shape[0] % 2), (0, bloco.shape[1] % 2), (0, 0)), mode="edge")
        r = s.run(None, {"input": bloco.transpose(2, 0, 1)[None]})[0][0].transpose(1, 2, 0)
        ya, xa = min(pedaco, a - y) * 2, min(pedaco, l - x) * 2
        saida[y * 2:y * 2 + ya, x * 2:x * 2 + xa] = r[(y - y0) * 2:(y - y0) * 2 + ya, (x - x0) * 2:(x - x0) * 2 + xa]
        if progresso:
            progresso((n + 1) / len(blocos))
    return np.clip(saida, 0, 1)


def _x4(rgb, progresso, pedaco=128, sobra=12):
    """General x4v3 recebe blocos fixos de 128."""
    s = _ia("real_esrgan_general_x4v3.onnx")
    nome = s.get_inputs()[0].name
    entrada = rgb.astype(np.float32) / 255.0
    a, l = rgb.shape[:2]
    passo = pedaco - 2 * sobra
    saida = np.zeros((a * 4, l * 4, 3), np.float32)
    pad = np.pad(entrada, ((sobra, pedaco), (sobra, pedaco), (0, 0)), mode="reflect")
    pos = [(y, x) for y in range(0, a, passo) for x in range(0, l, passo)]
    for n, (y, x) in enumerate(pos):
        r = s.run(None, {nome: np.ascontiguousarray(pad[y:y + pedaco, x:x + pedaco].transpose(2, 0, 1)[None])})[0][0].transpose(1, 2, 0)
        h, w = min(passo, a - y), min(passo, l - x)
        saida[y * 4:(y + h) * 4, x * 4:(x + w) * 4] = r[sobra * 4:(sobra + h) * 4, sobra * 4:(sobra + w) * 4]
        if progresso:
            progresso((n + 1) / len(pos))
    return np.clip(saida, 0, 1)


def ampliar(rgb, vezes=2, fidelidade=0.0, progresso=None, entrada_maxima=1100):
    """rgb uint8 -> uint8 `vezes` maior (2 ou 4). Fotos grandes entram reduzidas na IA e o resultado volta ao tamanho pedido."""
    a, l = rgb.shape[:2]
    alvo = (l * vezes, a * vezes)
    base = rgb
    if max(a, l) > entrada_maxima:
        f = entrada_maxima / max(a, l)
        base = cv2.resize(rgb, (round(l * f), round(a * f)), interpolation=cv2.INTER_AREA)
    ia = _x4(base, progresso) if vezes == 4 else _x2(base, progresso)
    ia = cv2.resize((ia * 255).astype(np.float32), alvo, interpolation=cv2.INTER_LANCZOS4)
    if fidelidade > 0:
        comum = cv2.resize(rgb, alvo, interpolation=cv2.INTER_LANCZOS4).astype(np.float32)
        # Da IA entra o detalhe fino; a base é a ampliação comum, que não estima nada
        detalhe = ia - cv2.GaussianBlur(ia, (0, 0), 1.5)
        ia = (comum + detalhe * (1 - fidelidade)) * fidelidade + ia * (1 - fidelidade)
    return np.clip(ia, 0, 255).astype(np.uint8)
