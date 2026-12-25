"""Efeito Brilho: a parte fica com cara de bala de goma, como os puffles brilhantes.

Cor mais viva, uma meia-lua clara na beirada de baixo, filetes claros no alto de cada tufo
e uma estrela grande em X por cima.
"""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

import textura


def _deslocada(m, dy):
    """A máscara empurrada `dy` pixels para baixo (negativo: para cima)."""
    saida = np.zeros_like(m)
    if dy > 0:
        saida[dy:] = m[:-dy]
    elif dy < 0:
        saida[:dy] = m[-dy:]
    else:
        saida = m.copy()
    return saida


def brilho(imagem, x, y):
    """Bolinha Brilho: as cores exatas do puffle dourado de referência (amarelo (251,219,12), parte clara
    (254,253,155), olhos amarelos) e a estrela em X. Com cores puras assim, arrastar a Matiz dá tons limpos."""
    import texturas

    nova = texturas.aplicar(imagem, (x, y), "ouro", brilhos=False)
    if nova is None:
        return None
    parte = textura.regiao(imagem, x, y)
    ys, xs = np.nonzero(parte)
    y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
    lado = float(max(x1 - x0, y1 - y0, 1))
    return _estrela_x(nova, x0, x1, y0, y1, lado)


def _estrela_x(resultado, x0, x1, y0, y1, lado):
    """Estrela grande em X, no alto da parte, um pouco à direita do meio."""
    estrela = Image.new("L", resultado.size, 0)
    d = ImageDraw.Draw(estrela)
    g, f = lado * 0.12, lado * 0.016
    cx, cy = x0 + (x1 - x0) * 0.58, max(y0 + (y1 - y0) * 0.12, g + 2)
    d.polygon([(cx - g, cy - g), (cx + f, cy - f), (cx + g, cy + g), (cx - f, cy + f)], fill=255)
    d.polygon([(cx + g, cy - g), (cx + f, cy + f), (cx - g, cy + g), (cx - f, cy - f)], fill=255)
    branco = Image.new("RGBA", resultado.size, (255, 255, 255, 0))
    branco.putalpha(estrela.filter(ImageFilter.GaussianBlur(max(lado * 0.002, 0.5))))
    resultado.alpha_composite(branco)
    return resultado


def brilho_bala_de_goma(imagem, x, y):
    """O Brilho antigo (cor mais viva + meia-lua clara embaixo), guardado caso queira voltar."""
    parte = textura.regiao(imagem, x, y)
    if parte is None or parte.sum() < 50:
        return None
    a = np.array(imagem.convert("RGBA")).astype(np.float32)
    ys, xs = np.nonzero(parte)
    y0, y1, x0, x1 = ys.min(), ys.max(), xs.min(), xs.max()
    lado = float(max(x1 - x0, y1 - y0, 1))
    rgb = a[..., :3]

    # Cor mais viva: puxa a saturação para cima sem mudar a cor
    cinza = rgb.mean(-1, keepdims=True)
    viva = np.clip(cinza + (rgb - cinza) * 1.25, 0, 255)

    # Meia-lua clara embaixo: onde, descendo um pouco, já sai da parte. Borda de fora firme (encosta no
    # contorno) e de dentro macia; só na metade de baixo, mais forte quanto mais embaixo
    grossura = max(int(lado * 0.10), 3)
    faixa = parte & ~_deslocada(parte, -grossura)
    macia = ndimage.gaussian_filter(faixa.astype(np.float32), grossura * 0.3)
    baixo = np.clip(np.maximum(faixa * 0.85, macia * 1.4), 0, 1) * parte
    altura = np.clip((np.arange(a.shape[0])[:, None] - (y0 + y1) / 2) / max((y1 - y0) / 2, 1) * 1.6, 0, 1)
    baixo = baixo * altura * 0.8
    # Filetes claros no alto de cada tufo: um pouco para dentro da beirada de cima, sem encostar na linha
    fino = max(int(lado * 0.02), 1)
    cima = parte & ~_deslocada(parte, fino * 4) & _deslocada(parte, fino)
    cima = ndimage.gaussian_filter(cima.astype(np.float32), fino * 0.5) * 0.6 * parte

    claro = np.clip(np.maximum(baixo, cima), 0, 1)[..., None]
    nova = viva * (1 - claro) + 255 * claro
    # Só dentro da parte, com a beirada misturada para não serrilhar no contorno
    peso = (ndimage.gaussian_filter(parte.astype(np.float32), 0.6) * parte)[..., None]
    a[..., :3] = rgb * (1 - peso) + nova * peso
    resultado = Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA")

    # Estrela grande em X, no alto da parte, um pouco à direita do meio; desenhada como máscara para
    # a borda macia não puxar cinza
    estrela = Image.new("L", resultado.size, 0)
    d = ImageDraw.Draw(estrela)
    g, f = lado * 0.12, lado * 0.016
    cx, cy = x0 + (x1 - x0) * 0.58, max(y0 + (y1 - y0) * 0.12, g + 2)
    d.polygon([(cx - g, cy - g), (cx + f, cy - f), (cx + g, cy + g), (cx - f, cy + f)], fill=255)
    d.polygon([(cx + g, cy - g), (cx + f, cy + f), (cx - g, cy + g), (cx - f, cy - f)], fill=255)
    branco = Image.new("RGBA", resultado.size, (255, 255, 255, 0))
    branco.putalpha(estrela.filter(ImageFilter.GaussianBlur(max(lado * 0.002, 0.5))))
    resultado.alpha_composite(branco)
    return resultado
