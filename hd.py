"""Deixar em HD: a IA Real-ESRGAN para desenhos aumenta 4x e limpa os quadradinhos de JPEG; o traço continua o mesmo.

Roda em pedaços (com sobra nas emendas) para caber na memória; o canal de transparência é ampliado à parte.
"""
from pathlib import Path

import numpy as np
from PIL import Image

# A versão leve (4B32F): quase o mesmo resultado da maior (6B) e uns 4x mais rápida
MODELO = Path(__file__).resolve().parent / "modelos" / "RealESRGAN_x4plus_anime_4B32F.onnx"
ENTRADA_MAXIMA = 600   # imagem maior é reduzida antes: a IA limpa e redesenha, e 4x disso já passa do HD
SAIDA_MAXIMA = 2400
PEDACO, SOBRA = 320, 16
_sessao = None


def _ia():
    global _sessao
    if _sessao is None:
        import onnxruntime as ort

        opcoes = ort.SessionOptions()
        import ia_local; _sessao = ia_local.sessao(MODELO)
    return _sessao


def _ampliar_rgb(rgb, progresso=None):
    """rgb float 0..1 (A, L, 3) -> (4A, 4L, 3), pedaço por pedaço."""
    sessao = _ia()
    nome = sessao.get_inputs()[0].name
    a, l = rgb.shape[:2]
    saida = np.zeros((a * 4, l * 4, 3), np.float32)
    pedacos = [(y, x) for y in range(0, a, PEDACO) for x in range(0, l, PEDACO)]
    for n, (y, x) in enumerate(pedacos):
        y0, x0 = max(y - SOBRA, 0), max(x - SOBRA, 0)
        y1, x1 = min(y + PEDACO + SOBRA, a), min(x + PEDACO + SOBRA, l)
        entrada = rgb[y0:y1, x0:x1].transpose(2, 0, 1)[None]
        resultado = sessao.run(None, {nome: entrada})[0][0].transpose(1, 2, 0)
        # Só o miolo do pedaço vai para a saída; a sobra evita costura nas emendas
        cy0, cx0 = (y - y0) * 4, (x - x0) * 4
        ya, xa = min(PEDACO, a - y) * 4, min(PEDACO, l - x) * 4
        saida[y * 4:y * 4 + ya, x * 4:x * 4 + xa] = resultado[cy0:cy0 + ya, cx0:cx0 + xa]
        if progresso:
            progresso((n + 1) / len(pedacos))
    return np.clip(saida, 0, 1)


def melhorar(imagem, progresso=None):
    """Devolve a imagem em HD (RGBA) e quantas vezes ela ficou maior que a original."""
    imagem = imagem.convert("RGBA")
    original = imagem.size
    if max(imagem.size) > ENTRADA_MAXIMA:
        f = ENTRADA_MAXIMA / max(imagem.size)
        imagem = imagem.resize((max(round(imagem.width * f), 1), max(round(imagem.height * f), 1)), Image.Resampling.LANCZOS)
    dados = np.array(imagem).astype(np.float32) / 255.0
    alfa = dados[..., 3:4]
    # Onde é transparente a cor é lixo: põe branco para a IA não inventar borda escura
    rgb = dados[..., :3] * alfa + (1 - alfa)
    grande = _ampliar_rgb(rgb.astype(np.float32), progresso)
    alfa_grande = imagem.getchannel("A").resize((grande.shape[1], grande.shape[0]), Image.Resampling.LANCZOS)
    hd = Image.fromarray((grande * 255 + 0.5).astype(np.uint8), "RGB").convert("RGBA")
    hd.putalpha(alfa_grande)
    if max(hd.size) > SAIDA_MAXIMA:
        f = SAIDA_MAXIMA / max(hd.size)
        hd = hd.resize((round(hd.width * f), round(hd.height * f)), Image.Resampling.LANCZOS)
    return hd, hd.width / original[0]
