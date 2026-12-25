"""Ícones das ferramentas de cima: desenhados 4x maiores e reduzidos, para ficarem lisos em qualquer zoom."""
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

K = 4


def _linha(d, pontos, cor, largura, s):
    d.line([(x * s, y * s) for x, y in pontos], fill=cor, width=max(round(largura * s), 1), joint="curve")
    r = largura * s / 2
    for x, y in (pontos[0], pontos[-1]):
        d.ellipse((x * s - r, y * s - r, x * s + r, y * s + r), fill=cor)


def _laco(d, s, cor):
    # Laço tracejado e a pontinha do fio, como nos programas de desenho
    cx, cy, rx, ry = 0.52, 0.40, 0.38, 0.27
    passos = 28
    for i in range(0, passos, 2):
        a0, a1 = 2 * math.pi * i / passos, 2 * math.pi * (i + 1.1) / passos
        pts = [(cx + rx * math.cos(a0 + (a1 - a0) * t / 4), cy + ry * math.sin(a0 + (a1 - a0) * t / 4)) for t in range(5)]
        _linha(d, pts, cor, 0.075, s)
    _linha(d, [(0.30, 0.62), (0.25, 0.76), (0.32, 0.86), (0.22, 0.95)], cor, 0.075, s)


def _estrela4(d, x, y, r, cor, s):
    f = r * 0.28
    d.polygon([((x) * s, (y - r) * s), ((x + f) * s, (y - f) * s), ((x + r) * s, y * s), ((x + f) * s, (y + f) * s),
               (x * s, (y + r) * s), ((x - f) * s, (y + f) * s), ((x - r) * s, y * s), ((x - f) * s, (y - f) * s)], fill=cor)


def _borracha(d, s, cor):
    # A borracha normal (deixa transparente): mesmo desenho do Remover, pontas brancas e corpo todo vermelho
    _remover(d, s, cor, pontas=(240, 240, 245), corpo=(225, 45, 45))


def _remover(d, s, cor, pontas=(60, 60, 66), corpo=(150, 215, 40)):
    # Borracha arredondada na diagonal (pontas escuras, corpo verde com faixa branca) e brilhinhos,
    # como o ícone de referência. Desenhada deitada numa camada e girada
    camada = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    c = ImageDraw.Draw(camada)
    y0, y1 = 0.28 * s, 0.72 * s
    raio = 0.15 * s
    c.rounded_rectangle((0.14 * s, y0, 0.86 * s, y1), raio, fill=pontas)              # as duas pontas
    c.rectangle((0.32 * s, y0, 0.70 * s, y1), fill=corpo)                                # corpo
    camada = camada.rotate(40, resample=Image.Resampling.BICUBIC, center=(s / 2, s / 2))
    d._image.paste(camada, (round(0.06 * s), round(0.06 * s)), camada)
    _estrela4(d, 0.19, 0.21, 0.15, (255, 255, 255), s)
    _estrela4(d, 0.40, 0.08, 0.07, (255, 255, 255), s)
    _estrela4(d, 0.84, 0.86, 0.08, (255, 255, 255), s)   # brilhinho embaixo


def _texto(d, s, cor):
    # Letra T grande, como a ferramenta de texto dos editores
    _linha(d, [(0.18, 0.20), (0.82, 0.20)], cor, 0.13, s)
    _linha(d, [(0.50, 0.20), (0.50, 0.84)], cor, 0.13, s)


def _gotas(d, s, cor):
    # Conta-gotas na diagonal: bulbo em cima à direita, tubo e a gota saindo da ponta
    _linha(d, [(0.62, 0.38), (0.24, 0.76)], cor, 0.15, s)
    _linha(d, [(0.24, 0.76), (0.13, 0.87)], cor, 0.06, s)
    d.ellipse((0.58 * s, 0.10 * s, 0.90 * s, 0.42 * s), fill=cor)
    _linha(d, [(0.50, 0.30), (0.70, 0.50)], cor, 0.07, s)
    d.ellipse((0.06 * s, 0.90 * s, 0.14 * s, 0.98 * s), fill=cor)


def _balde(d, s, cor):
    # Balde de tinta do Paint: desenhado em pé numa camada, tombado, e a tinta escorrendo do lado
    camada = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    c = ImageDraw.Draw(camada)
    corpo = [(0.26, 0.36), (0.70, 0.36), (0.64, 0.86), (0.32, 0.86)]
    c.polygon([(x * s, y * s) for x, y in corpo], fill=cor)
    c.ellipse((0.26 * s, 0.30 * s, 0.70 * s, 0.42 * s), fill=(0, 0, 0, 0))
    c.arc((0.26 * s, 0.30 * s, 0.70 * s, 0.42 * s), 0, 360, fill=cor, width=round(0.06 * s))
    c.arc((0.24 * s, 0.10 * s, 0.72 * s, 0.56 * s), 190, 350, fill=cor, width=round(0.06 * s))
    tombado = camada.rotate(40, resample=Image.Resampling.BICUBIC, center=(0.48 * s, 0.56 * s))
    d._image.alpha_composite(tombado, (round(-0.06 * s), 0))
    # Tinta saindo da boca do balde
    d.ellipse((0.70 * s, 0.56 * s, 0.92 * s, 0.78 * s), fill=cor)
    d.polygon([(0.74 * s, 0.70 * s), (0.88 * s, 0.70 * s), (0.81 * s, 0.96 * s)], fill=cor)


def _cristal(d, s, cor):
    # Diamante com as facetas
    topo = [(0.22, 0.34), (0.36, 0.16), (0.64, 0.16), (0.78, 0.34)]
    _linha(d, topo + [(0.50, 0.88), (0.22, 0.34), (0.78, 0.34)], cor, 0.07, s)
    _linha(d, [(0.36, 0.16), (0.42, 0.34), (0.50, 0.88)], cor, 0.05, s)
    _linha(d, [(0.64, 0.16), (0.58, 0.34), (0.50, 0.88)], cor, 0.05, s)


def _hd(d, s, cor):
    d.rounded_rectangle((0.04 * s, 0.20 * s, 0.96 * s, 0.80 * s), radius=0.14 * s, outline=cor, width=round(0.08 * s))
    try:
        fonte = ImageFont.truetype("seguisb.ttf", round(0.40 * s))
    except OSError:
        fonte = ImageFont.load_default()
    d.text((0.50 * s, 0.50 * s), "HD", font=fonte, fill=cor, anchor="mm")


def _recorte(d, s, cor):
    # Retângulo tracejado de seleção com os cantos marcados, como o recorte do Lightshot
    tracos = [((0.12, 0.22), (0.88, 0.22)), ((0.88, 0.22), (0.88, 0.78)), ((0.88, 0.78), (0.12, 0.78)), ((0.12, 0.78), (0.12, 0.22))]
    for (xa, ya), (xb, yb) in tracos:
        for t0 in (0.0, 0.3, 0.6):
            t1 = t0 + 0.18
            _linha(d, [(xa + (xb - xa) * t0, ya + (yb - ya) * t0), (xa + (xb - xa) * t1, ya + (yb - ya) * t1)], cor, 0.06, s)
    for x, y in ((0.12, 0.22), (0.88, 0.22), (0.88, 0.78), (0.12, 0.78)):
        d.rectangle(((x - 0.06) * s, (y - 0.06) * s, (x + 0.06) * s, (y + 0.06) * s), fill=cor)


def _laco_ret(d, s, cor):
    # Laço retangular: retângulo tracejado com a pontinha do fio, como o laço normal
    pts = [(0.12, 0.14), (0.88, 0.14), (0.88, 0.68), (0.12, 0.68), (0.12, 0.14)]
    for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
        for t0 in (0.0, 0.34, 0.68):
            t1 = t0 + 0.22
            _linha(d, [(xa + (xb - xa) * t0, ya + (yb - ya) * t0), (xa + (xb - xa) * t1, ya + (yb - ya) * t1)], cor, 0.07, s)
    _linha(d, [(0.30, 0.68), (0.25, 0.80), (0.32, 0.88), (0.22, 0.96)], cor, 0.07, s)


DESENHOS = {"laco_ret": _laco_ret, "laco": _laco, "gotas": _gotas, "balde": _balde, "cristal": _cristal, "hd": _hd, "recorte": _recorte, "remover": _remover, "borracha": _borracha, "texto": _texto}
# Ícones desenhados pelo Kauan (em icones/): o laço vem como traço e pega a cor do app; o diamante tem cor própria
PASTA_ICONES = Path(__file__).resolve().parent / "icones"
DE_ARQUIVO = {"laco": ("laco.png", True), "cristal": ("diamante.png", False), "balde": ("balde.png", True)}


def _de_arquivo(arquivo, tamanho, cor, tingir):
    origem = Image.open(PASTA_ICONES / arquivo)
    if tingir:
        mascara = origem.convert("L")
        origem = Image.new("RGBA", mascara.size, cor)
        origem.putalpha(mascara)
    origem = origem.convert("RGBA")
    # Cabe no quadrado sem deformar, com uma margenzinha
    lado = round(tamanho * 0.94)
    origem.thumbnail((lado, lado), Image.Resampling.LANCZOS)
    quadro = Image.new("RGBA", (tamanho, tamanho), (0, 0, 0, 0))
    quadro.alpha_composite(origem, ((tamanho - origem.width) // 2, (tamanho - origem.height) // 2))
    return quadro


def desenhar(nome, tamanho, cor):
    if nome in DE_ARQUIVO and (PASTA_ICONES / DE_ARQUIVO[nome][0]).exists():
        return _de_arquivo(DE_ARQUIVO[nome][0], tamanho, cor, DE_ARQUIVO[nome][1])
    s = tamanho * K
    imagem = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    DESENHOS[nome](ImageDraw.Draw(imagem), s, cor)
    return imagem.resize((tamanho, tamanho), Image.Resampling.LANCZOS)
