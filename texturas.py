"""Texturas desenhadas por código (como o cristal), aplicadas na parte clicada com o botão direito.

Ouro, prata, gelo, galáxia, holográfico, glitter e mármore branco.
A parte é a que o clique alcança sem atravessar o contorno (textura.regiao); a sombra do desenho
original é mantida, para o volume continuar o mesmo.
"""
import colorsys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage

NOMES = {
    "ouro": "Ouro", "prata": "Prata", "gelo": "Gelo", "galaxia": "Galáxia", "holografico": "Holográfico",
    "glitter": "Glitter", "marmore": "Mármore branco",
}
# Brilhos (estrelas grandes, pontinhos) por textura; as outras não levam
BRILHOS = {"ouro": (1, 0, 4.5), "prata": (2, 6), "gelo": (2, 6), "galaxia": (4, 10), "holografico": (3, 8), "glitter": (3, 12)}


def _rampa(paleta, t):
    p = np.array(paleta, np.float32)
    t = np.clip(t, 0, 1) * (len(p) - 1)
    i = np.minimum(t.astype(int), len(p) - 2)
    f = (t - i)[..., None]
    return p[i] * (1 - f) + p[i + 1] * f


def _ruido(h, w, escala, rng, oitavas=4):
    """Ruído suave (fbm) entre 0 e 1, do tamanho (h, w); `escala` = tamanho das manchas em pixels."""
    total, peso, soma = np.zeros((h, w), np.float32), 1.0, 0.0
    for _ in range(oitavas):
        gh, gw = max(2, int(h / escala) + 2), max(2, int(w / escala) + 2)
        grade = Image.fromarray((rng.random((gh, gw)) * 255).astype(np.uint8))
        total += peso * np.asarray(grade.resize((w, h), Image.Resampling.BICUBIC), np.float32) / 255.0
        soma += peso
        peso *= 0.5
        escala = max(escala / 2, 2)
    return total / soma


def _brilhos(img, corpo, lado, rng, estrelas=2, pontos=6, tamanho=1.0, cor=(255, 255, 255)):
    import cristal

    camada = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(camada)
    dentro = ndimage.binary_erosion(corpo, iterations=max(int(lado * 0.03), 1))
    py, px = np.nonzero(dentro if dentro.any() else corpo)
    for _ in range(estrelas):
        if tamanho > 2:
            # Uma estrela grande, no alto à direita (como na referência do dourado)
            alto = py < py.min() + (py.max() - py.min()) * 0.25
            cand = np.nonzero(alto & (px > np.median(px)))[0]
            j = rng.choice(cand) if len(cand) else rng.integers(len(px))
        else:
            j = rng.integers(len(px))
        cristal.estrela(d, px[j], py[j], lado * rng.uniform(0.022, 0.035) * tamanho)
    for _ in range(pontos):
        j = rng.integers(len(px))
        r = lado * rng.uniform(0.004, 0.008)
        d.ellipse((px[j] - r, py[j] - r, px[j] + r, py[j] + r), fill=cor + (220,))
    img.alpha_composite(camada)   # sem halo borrado: brilhos nítidos


def _gerar(nome, h, w, corpo, base, rng):
    """Cor (h, w, 3) da textura, e se leva brilhos."""
    lado = float(max(h, w))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    u, v = xx / lado, yy / lado
    n1 = _ruido(h, w, lado * 0.25, rng)
    if nome == "ouro":
        # Dourado de desenho (como o puffle dourado de referência): amarelo vivo e liso, claro no meio/em cima,
        # âmbar alaranjado nas bordas e embaixo, sem faixas metálicas
        borda = ndimage.distance_transform_edt(corpo) / lado
        ys_, xs_ = np.nonzero(corpo)
        cx, cy = xs_.mean() / lado, (ys_.min() + (ys_.max() - ys_.min()) * 0.38) / lado
        raio = np.hypot((u - cx) * 0.9, v - cy) / max((ys_.max() - ys_.min()) / lado * 0.62, 1e-3)
        # Cores medidas na referência: base (251,219,12), parte clara (254,253,155), sombra leve na borda.
        # Sombreado chapado de desenho: degraus com transição curta, não degradê
        cor = np.empty((h, w, 3), np.float32)
        cor[:] = (251, 219, 12)
        claro = np.clip((0.55 - raio) / 0.06, 0, 1)[..., None]
        cor = cor * (1 - claro) + np.array([254, 253, 155], np.float32) * claro
        sombra = np.clip((0.03 - borda) / 0.012, 0, 1)[..., None] * (1 - claro)
        return cor * (1 - sombra) + np.array([243, 205, 27], np.float32) * sombra, True
    if nome == "prata":
        # Metal polido: faixas de reflexo onduladas, claro em cima
        t = 0.55 + 0.32 * np.sin(7 * (v * 0.8 + u * 0.35 + 0.35 * n1)) + 0.25 * (0.5 - v)
        return _rampa([(45, 48, 55), (110, 115, 125), (175, 180, 190), (220, 224, 230), (250, 251, 253)], t), True
    if nome == "gelo":
        cor = _rampa([(120, 175, 220), (165, 210, 240), (205, 232, 250), (240, 250, 255)], 0.25 + 0.6 * n1 + 0.2 * (0.5 - v))
        n2 = _ruido(h, w, lado * 0.18, rng, 3)
        racha = np.exp(-((n2 - 0.5) / 0.012) ** 2)[..., None]          # rachaduras finas
        cor = cor * (1 - 0.55 * racha) + np.array([255, 255, 255]) * 0.55 * racha
        borda = ndimage.distance_transform_edt(corpo) / lado
        geada = np.clip(1 - borda / 0.06, 0, 1)[..., None] * (0.5 + 0.5 * _ruido(h, w, 6, rng, 2))[..., None]
        return cor * (1 - 0.7 * geada) + 255 * 0.7 * geada, True
    if nome == "galaxia":
        # Espaço bem escuro, duas nebulosas (rosa/roxa e azul) com detalhe fino e núcleo claro, estrelas de vários tamanhos
        fino = _ruido(h, w, lado * 0.12, rng, 6)
        n2, n3 = _ruido(h, w, lado * 0.35, rng, 6), _ruido(h, w, lado * 0.3, rng, 6)
        cor = _rampa([(3, 2, 12), (10, 6, 30), (22, 10, 55)], n1 * 0.8 + fino * 0.2)
        rosa = np.clip((n2 * 0.75 + fino * 0.25 - 0.48) * 4, 0, 1)[..., None] ** 1.4
        azul = np.clip((n3 * 0.75 + fino * 0.25 - 0.52) * 4, 0, 1)[..., None] ** 1.4
        cor = cor * (1 - rosa) + _rampa([(110, 30, 150), (215, 70, 175), (255, 190, 225)], rosa[..., 0]) * rosa
        cor = cor * (1 - 0.8 * azul) + _rampa([(30, 60, 170), (70, 150, 240), (200, 235, 255)], azul[..., 0]) * 0.8 * azul
        luz = np.zeros((h, w), np.float32)
        for chance, raio in ((0.006, 0.5), (0.0012, 1.0), (0.0003, 1.8)):
            luz += ndimage.gaussian_filter((rng.random((h, w)) < chance) * rng.uniform(0.6, 1, (h, w)), raio) * (2 + raio * 4)
        return np.clip(cor + 255 * np.clip(luz, 0, 1)[..., None], 0, 255), True
    if nome == "holografico":
        # Faixas de arco-íris nítidas (pouco desfoque), cores vivas e um reflexo branco fino diagonal
        n2 = _ruido(h, w, lado * 0.5, rng, 2)
        matiz = (u * 1.6 + v * 1.1 + 0.35 * n2) % 1.0
        rgb = np.array([colorsys.hsv_to_rgb(m, 0.62, 1.0) for m in np.linspace(0, 1, 256)], np.float32) * 255
        cor = rgb[(matiz * 255).astype(int)]
        reflexo = np.exp(-((((u - v) * 3 + 0.25 * n2) % 1.0 - 0.5) / 0.035) ** 2)[..., None]
        return cor * (1 - 0.6 * reflexo) + 255 * 0.6 * reflexo, True
    if nome == "glitter":
        # Grãos com contraste forte, muitas faíscas brancas com brilho em volta
        grao = rng.random((h, w)).astype(np.float32)
        cor = base * (0.55 + 0.7 * grao[..., None] ** 4)
        faisca = (rng.random((h, w)) < 0.012).astype(np.float32)
        brilho = np.clip(faisca * 0.85 + ndimage.gaussian_filter(faisca, 1.0) * 2, 0, 0.85)[..., None]
        return np.clip(cor * (1 - brilho) + 255 * brilho, 0, 255), True
    if nome == "marmore":
        veio = (1 - np.abs(np.sin(9 * (u * 0.7 + v) + 6 * n1))) ** 6
        veio2 = (1 - np.abs(np.sin(17 * (u - v * 0.4) + 9 * _ruido(h, w, lado * 0.15, rng)))) ** 10
        cor = _rampa([(225, 225, 228), (245, 245, 246)], _ruido(h, w, lado * 0.4, rng))
        intens = np.clip(veio * 0.8 + veio2 * 0.4, 0, 1)[..., None]
        return cor * (1 - intens) + np.array([120, 120, 128]) * intens, False
    raise ValueError(nome)


def _olhos_amarelos(img, caixa):
    """Dourado: o branco dos olhos vira amarelo-claro como na referência (254,253,155). Olho = mancha branca
    na metade de cima da parte pintada; a boca/dentes (mais embaixo) ficam brancos."""
    a = np.array(img).astype(np.float32)
    rgb = a[..., :3]
    branco = (rgb.min(-1) > 190) & (rgb.max(-1) - rgb.min(-1) < 40) & (a[..., 3] > 128)
    rot, n = ndimage.label(branco)
    if n == 0:
        return img
    x0, y0, x1, y1 = caixa
    limite = y0 + (y1 - y0) * 0.55
    centros = ndimage.center_of_mass(branco, rot, range(1, n + 1))
    tamanhos = ndimage.sum(branco, rot, range(1, n + 1))
    minimo = (x1 - x0) * (y1 - y0) * 0.002
    olhos = [i + 1 for i, ((cy, cx), t) in enumerate(zip(centros, tamanhos)) if cy < limite and x0 <= cx <= x1 and t > minimo]
    m = np.isin(rot, olhos)
    if not m.any():
        return img
    # Mantém o sombreado do branco (multiplica) e suaviza a borda com o contorno
    luz = (rgb[m].mean(-1) / 255.0)[:, None]
    rgb[m] = np.array([254, 253, 155], np.float32) * luz
    a[..., :3] = rgb
    return Image.fromarray(a.clip(0, 255).astype(np.uint8))


def aplicar(img, ponto, nome, semente=7, brilhos=True):
    """Textura `nome` na parte da imagem que o clique em `ponto` (x, y) alcança. None se não achar a parte."""
    import textura
    from cristal import lab

    rng = np.random.default_rng(semente)
    img = img.convert("RGBA")
    k = max(1, min(2, round(700 / max(img.size))))   # imagem pequena: trabalha maior e reduz no fim
    grande = img.resize((img.width * k, img.height * k), Image.Resampling.LANCZOS) if k > 1 else img
    corpo = textura.regiao(grande, ponto[0] * k, ponto[1] * k)
    if corpo is None or corpo.sum() < 50:
        return None
    ys, xs = np.nonzero(corpo)
    caixa = (max(xs.min() - 4, 0), max(ys.min() - 4, 0), min(xs.max() + 5, corpo.shape[1]), min(ys.max() + 5, corpo.shape[0]))
    if nome == "ouro":   # antes dos brilhos, para a estrela branca não virar "olho"
        grande = _olhos_amarelos(grande, caixa)
    pedaco = grande.crop(caixa)
    corpo = corpo[caixa[1]:caixa[3], caixa[0]:caixa[2]]
    h, w = corpo.shape
    rgb = np.array(pedaco)[..., :3].astype(np.float32)
    base = np.median(rgb[corpo], axis=0)
    cor, brilha = _gerar(nome, h, w, corpo, base, rng)
    # Mantém o volume: onde o desenho original é mais escuro (sombra), a textura também fica
    luz = lab(rgb)[..., 0]
    sombra = np.clip(luz / max(lab(base[None, None])[0, 0, 0], 1), 0.6, 1.15)[..., None]
    if nome != "ouro":   # o dourado usa as cores exatas da referência, sem escurecer
        cor = cor * (0.55 + 0.45 * sombra)
    mistura = ndimage.gaussian_filter(corpo.astype(np.float32), 0.8)[..., None]
    saida = np.array(pedaco).astype(np.float32)
    saida[..., :3] = saida[..., :3] * (1 - mistura) + np.clip(cor, 0, 255) * mistura
    resultado = Image.fromarray(saida.clip(0, 255).astype(np.uint8))
    if brilhos and brilha and nome in BRILHOS:
        _brilhos(resultado, corpo, float(max(xs.max() - xs.min(), ys.max() - ys.min())), rng, *BRILHOS[nome])
    resultado.putalpha(pedaco.getchannel("A"))
    final = grande.copy()
    final.paste(resultado, caixa[:2])
    return final.resize(img.size, Image.Resampling.LANCZOS) if k > 1 else final
