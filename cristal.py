"""Efeito de cristal dos puffles: corpo e pelo viram facetas azuis e roxas, com brilhos de estrela.

Contorno, olhos e boca ficam como estão; só a cor do corpo vira cristal.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter
from scipy import ndimage
from scipy.spatial import Delaunay

PASTA = Path.home() / "OneDrive" / "Área de Trabalho" / "Site Puffle Emotions" / "puffles-isolados"
SAIDA = PASTA.with_name("puffles-cristal")

# Cores tiradas do puffle de cristal de referência, do mais escuro ao mais claro
AZUIS = np.array([(1, 71, 175), (1, 101, 213), (2, 150, 250), (40, 178, 252), (148, 228, 253)], np.float32)
# O roxo aparece pouco (uns 9% do cristal), em facetas inteiras, e é mais claro que o azul
ROXOS = np.array([(73, 69, 193), (118, 93, 221), (143, 114, 233), (164, 136, 242), (194, 157, 250)], np.float32)
MATIZ_AZUL = 208.0
PROPORCAO_ROXO = 0.09


def girar(paleta, graus):
    """A mesma paleta com a matiz girada: o cristal na cor de outro puffle, com a mesma luz e vivacidade."""
    import colorsys
    saida = []
    for r, g, b in paleta / 255.0:
        h, l, s = colorsys.rgb_to_hls(r, g, b)
        saida.append(colorsys.hls_to_rgb((h + graus / 360.0) % 1.0, l, s))
    return np.array(saida, np.float32) * 255.0


def matiz_do_corpo(base):
    import colorsys
    h, l, s = colorsys.rgb_to_hls(*(np.asarray(base) / 255.0))
    return None if s < 0.25 or l < 0.12 or l > 0.92 else h * 360.0


def rampa(paleta, t):
    t = np.clip(t, 0, 1) * (len(paleta) - 1)
    i = np.minimum(t.astype(int), len(paleta) - 2)
    f = (t - i)[..., None]
    return paleta[i] * (1 - f) + paleta[i + 1] * f


def lab(rgb):
    c = rgb / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    xyz = c @ np.array([[0.4124, 0.2126, 0.0193], [0.3576, 0.7152, 0.1192], [0.1805, 0.0722, 0.9505]], np.float32)
    xyz /= np.array([0.9505, 1.0, 1.089], np.float32)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack([116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])], -1)


def corpo_do_puffle(img, ponto=None):
    """Pixels da cor do corpo (e do pelo), sem contorno, olhos e boca; `ponto` (x, y) diz onde está o corpo."""
    a = np.array(img).astype(np.float32)
    opaco = a[..., 3] > 128
    rgb = a[..., :3]
    L = lab(rgb)
    if ponto is not None:
        # A cor do corpo é a mediana em volta do ponto clicado
        x, y = ponto
        base = np.median(rgb[max(y - 6, 0):y + 7, max(x - 6, 0):x + 7].reshape(-1, 3), axis=0)
    else:
        croma = rgb.max(-1) - rgb.min(-1)
        candidatos = opaco & (L[..., 0] > 30) & (croma > 20)
        # Cor mais comum entre os coloridos = cor do corpo
        q = (rgb[candidatos] // 16).astype(int)
        chave = q[:, 0] * 256 + q[:, 1] * 16 + q[:, 2]
        moda = np.bincount(chave).argmax()
        base = rgb[candidatos][chave == moda].mean(0)
    dist = np.linalg.norm(L - lab(base[None, None])[0, 0], axis=-1)
    corpo = opaco & (dist < 22)
    corpo = ndimage.binary_closing(corpo, iterations=1) & opaco
    # Só os pedaços grandes: tira manchinhas soltas na boca ou no olho
    rot, n = ndimage.label(corpo)
    tamanhos = ndimage.sum(corpo, rot, range(1, n + 1))
    corpo = np.isin(rot, 1 + np.where(tamanhos > corpo.sum() * 0.004)[0])
    return corpo, rgb, L, base


def estrela(d, x, y, r, alfa=255):
    """Brilho de quatro pontas, como os da referência."""
    fino = r * 0.16
    for dx, dy in ((1, 0), (0, 1)):
        d.polygon([(x - dx * r, y - dy * r), (x + dy * fino, y + dx * fino), (x + dx * r, y + dy * r), (x - dy * fino, y - dx * fino)], fill=(255, 255, 255, alfa))
    d.ellipse((x - fino * 1.3, y - fino * 1.3, x + fino * 1.3, y + fino * 1.3), fill=(255, 255, 255, alfa))


def cristalizar(caminho, semente=7, ponto=None, na_cor_dele=False):
    return cristalizar_imagem(Image.open(caminho).convert("RGBA"), semente, ponto, na_cor_dele)


def cristalizar_imagem(img, semente=7, ponto=None, na_cor_dele=False, pela_parte=False):
    """`pela_parte`: a parte é a que o clique alcança sem atravessar o contorno (como no Copiar textura do app)."""
    rng = np.random.default_rng(semente)
    img = img.convert("RGBA")
    # Trabalha maior quando a imagem é pequena: facetas e brilhos com borda lisa, depois reduz
    k = max(1, min(2, round(700 / max(img.size))))
    grande = img.resize((img.width * k, img.height * k), Image.Resampling.LANCZOS) if k > 1 else img
    if pela_parte:
        import textura
        corpo = textura.regiao(grande, ponto[0] * k, ponto[1] * k)
        if corpo is None or corpo.sum() < 50:
            return None
        rgb = L = None
    else:
        corpo, rgb, L, base = corpo_do_puffle(grande, None if ponto is None else (ponto[0] * k, ponto[1] * k))
    # Daqui em diante só o retângulo da parte: clicar num boné não faz conta na imagem inteira
    inteira = grande
    ys, xs = np.nonzero(corpo)
    caixa = (max(xs.min() - 4, 0), max(ys.min() - 4, 0), min(xs.max() + 5, corpo.shape[1]), min(ys.max() + 5, corpo.shape[0]))
    grande = inteira.crop(caixa)
    corpo = corpo[caixa[1]:caixa[3], caixa[0]:caixa[2]]
    if rgb is None:
        rgb = np.array(grande)[..., :3].astype(np.float32)
        base = np.median(rgb[corpo], axis=0)
    else:
        rgb, L = rgb[caixa[1]:caixa[3], caixa[0]:caixa[2]], None
    h, w = corpo.shape
    ys, xs = np.nonzero(corpo)
    x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
    lado = float(max(x1 - x0, y1 - y0))

    # Pontos espalhados (mais juntos nas bordas, onde fica o pelo) e triangulados: cada triângulo é uma faceta
    borda = corpo & ~ndimage.binary_erosion(corpo, iterations=int(lado * 0.04))
    passo = lado * 0.15
    gx, gy = np.meshgrid(np.arange(x0, x1 + passo, passo), np.arange(y0, y1 + passo, passo))
    pts = np.stack([gx.ravel(), gy.ravel()], 1) + rng.uniform(-passo * 0.45, passo * 0.45, (gx.size, 2))
    by, bx = np.nonzero(borda)
    escolha = rng.choice(len(bx), size=min(len(bx), int(gx.size * 0.9)), replace=False)
    pts = np.vstack([pts, np.stack([bx[escolha], by[escolha]], 1), [[x0 - 5, y0 - 5], [x1 + 5, y0 - 5], [x0 - 5, y1 + 5], [x1 + 5, y1 + 5]]])
    tri = Delaunay(pts)
    # Só os pixels da parte: é neles que a cor muda, e o resto do retângulo fica como está
    yy, xx = np.nonzero(corpo)
    faceta = tri.find_simplex(np.stack([xx, yy], 1).astype(np.float64))
    n = len(tri.simplices)

    # Cada faceta: luz vinda de cima à esquerda, mais um sorteio; roxo aparece em manchas, mais no lado direito
    centros = pts[tri.simplices].mean(1)
    u = (centros[:, 0] - x0) / lado
    v = (centros[:, 1] - y0) / lado
    # Como na referência: claro em cima, azul fundo embaixo, e bastante contraste entre facetas vizinhas
    luz = 0.85 - 0.6 * (0.35 * u + 0.65 * v) + rng.normal(0, 0.22, n)
    # Facetas inteiras de roxo, poucas, um pouco mais no lado direito (como no pelo da referência)
    roxo = (rng.random(n) < PROPORCAO_ROXO * (0.5 + u)).astype(np.float32)
    # Algumas facetas bem claras, como lascas de gelo
    luz[rng.random(n) < 0.08] += 0.35
    # Brilho dentro da faceta: um degradê numa direção sorteada
    angulo = rng.uniform(0, 2 * np.pi, n)
    dx, dy = np.cos(angulo), np.sin(angulo)

    f = np.clip(faceta, 0, n - 1)
    grad = ((xx - centros[f, 0]) * dx[f] + (yy - centros[f, 1]) * dy[f]) / passo * 0.22
    t = luz[f] + grad
    # Mantém o volume do desenho: onde o original é mais escuro (sombra), o cristal também é
    luz_pixel = L[yy, xx, 0] if L is not None else lab(rgb[yy, xx])[:, 0]
    sombra = np.clip(luz_pixel / max(lab(base[None, None])[0, 0, 0], 1), 0.6, 1.15)
    t = t * (0.55 + 0.45 * sombra)
    azuis, roxos = AZUIS, ROXOS
    matiz = matiz_do_corpo(base) if na_cor_dele else None
    if matiz is not None:
        # Na cor do próprio puffle: as duas paletas viram a cor dele, uma um tiquinho mais quente,
        # para o amarelo não puxar para o verde nem o laranja para o amarelo
        azuis, roxos = girar(AZUIS, matiz - MATIZ_AZUL), girar(AZUIS, matiz - MATIZ_AZUL - 14)
        # Puffle de cor escura (marrom) ganha cristal escuro, senão vira laranja
        luz_base = lab(base[None, None])[0, 0, 0] / 100.0
        if luz_base < 0.5:
            azuis, roxos = azuis * (0.35 + luz_base), roxos * (0.35 + luz_base)
    # Cada pixel usa uma paleta só (roxo é por faceta inteira): metade das contas
    eh_roxo = roxo[f] > 0.5
    cor = np.empty((len(t), 3), np.float32)
    cor[~eh_roxo] = rampa(azuis, t[~eh_roxo])
    cor[eh_roxo] = rampa(roxos, t[eh_roxo])

    saida = np.array(grande).astype(np.float32)
    # Borda do corpo suavizada para não serrilhar encostando no contorno preto
    mistura = ndimage.gaussian_filter(corpo.astype(np.float32), 0.8)[yy, xx][:, None]
    saida[yy, xx, :3] = saida[yy, xx, :3] * (1 - mistura) + cor * mistura
    resultado = Image.fromarray(saida.clip(0, 255).astype(np.uint8))

    # Algumas arestas das facetas acesas, finas e claras
    arestas = Image.new("RGBA", resultado.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(arestas)
    for s in tri.simplices[rng.random(n) < 0.18]:
        a_, b_ = pts[s[0]], pts[s[1]]
        meio = ((a_ + b_) / 2).astype(int)
        if 0 <= meio[1] < h and 0 <= meio[0] < w and corpo[meio[1], meio[0]]:
            d.line([tuple(a_), tuple(b_)], fill=(235, 245, 255, 110), width=k)
    arestas.putalpha(Image.fromarray(np.minimum(np.array(arestas.getchannel("A")), (corpo * 255).astype(np.uint8))))
    resultado.alpha_composite(arestas)

    # Brilhos: estrelas grandes com halo e pontinhos, só em cima do corpo
    brilho = Image.new("RGBA", resultado.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(brilho)
    dentro = ndimage.binary_erosion(corpo, iterations=int(lado * 0.03))
    py, px = np.nonzero(dentro)
    if len(px) == 0:
        py, px = np.nonzero(corpo)
    # Poucos e pequenos: com muitos brilhos grandes o cristal ficava carregado
    for i in range(2):
        j = rng.integers(len(px))
        r = lado * rng.uniform(0.022, 0.035)
        estrela(d, px[j], py[j], r)
    for i in range(5):
        j = rng.integers(len(px))
        r = lado * rng.uniform(0.004, 0.007)
        d.ellipse((px[j] - r, py[j] - r, px[j] + r, py[j] + r), fill=(255, 255, 255, 220))
    halo = brilho.filter(ImageFilter.GaussianBlur(lado * 0.012))
    resultado.alpha_composite(halo)
    resultado.alpha_composite(brilho)

    resultado.putalpha(grande.getchannel("A"))
    final = inteira.copy()
    final.paste(resultado, caixa[:2])
    return final.resize(img.size, Image.Resampling.LANCZOS) if k > 1 else final


if __name__ == "__main__" and sys.argv[1:2] == ["--arquivo"]:
    # --arquivo caminho x y saída
    SAIDA.mkdir(exist_ok=True)
    r = cristalizar(Path(sys.argv[2]), ponto=(int(sys.argv[3]), int(sys.argv[4])))
    r.save(sys.argv[5])
    print("feito", sys.argv[5])
elif __name__ == "__main__":
    SAIDA.mkdir(exist_ok=True)
    cores = sys.argv[1:] or ["vermelho", "laranja", "amarelo", "verde", "azul", "roxo", "rosa", "marrom"]
    feitos = []
    for cor in cores:
        # Duas versões: cristal azul (como a referência) e cristal na cor do próprio puffle
        r = cristalizar(PASTA / f"puffle-{cor}.png")
        r.save(SAIDA / f"puffle-{cor}-cristal-azul.png")
        p = cristalizar(PASTA / f"puffle-{cor}.png", na_cor_dele=True)
        p.save(SAIDA / f"puffle-{cor}-cristal.png")
        feitos.append(p)
        print("feito", cor)
    largura = sum(f.width for f in feitos) + 20 * (len(feitos) + 1)
    folha = Image.new("RGBA", (largura, max(f.height for f in feitos) + 40), (245, 245, 245, 255))
    x = 20
    for f in feitos:
        folha.alpha_composite(f, (x, 20))
        x += f.width + 20
    folha.save(Path(__file__).with_name("cristais.png"))
