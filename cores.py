"""A fórmula da Matiz/saturação do PhotoCraft original (Imagem > Ajustes).

Porte de photocraft crates/compose/src/adjust.rs e crates/doc/src/adjust.rs
(PhotoCraft 0.12.0, licença MIT/Apache-2.0).
"""
import colorsys

import numpy as np
from PIL import Image

FAIXAS =["Vermelhos", "Amarelos", "Verdes", "Cianos", "Azuis", "Magentas"]
# Cores seletivas (não existem no PhotoCraft): cada uma muda só os pixels daquela cor
SELETIVAS = ["Preto", "Branco", "Cinza", "Vermelho", "Laranja", "Amarelo", "Verde", "Azul", "Roxo", "Rosa", "Marrom"]
NEUTRAS = ("Preto", "Branco", "Cinza")
# Limites de cada cor seletiva, como os das faixas: sobe, cheio, cheio, desce.
# As coloridas em graus de matiz; preto, branco e cinza, sem matiz, em % de luminosidade
LIMITES_SELETIVAS = {
    # Medidos nos puffles do projeto: o corpo do preto é um cinza de 40%, o rosa é um lilás claro (300°)
    "Preto": [0.0, 0.0, 42.0, 48.0], "Branco": [78.0, 90.0, 100.0, 100.0], "Cinza": [42.0, 48.0, 78.0, 90.0],
    "Vermelho": [-25.0, -10.0, 12.0, 28.0], "Laranja": [8.0, 18.0, 42.0, 50.0], "Amarelo": [40.0, 50.0, 70.0, 85.0],
    "Verde": [60.0, 85.0, 155.0, 180.0], "Azul": [177.0, 197.0, 247.0, 267.0], "Roxo": [245.0, 260.0, 290.0, 298.0],
    "Rosa": [290.0, 300.0, 335.0, 348.0], "Marrom": [8.0, 18.0, 38.0, 48.0],
}
TAMANHO_TABELA = 4096
LARGURA = 300


def limites_neutros(i):
    centro = 60.0 * i
    return [centro - 45.0, centro - 15.0, centro + 15.0, centro + 45.0]


def ajuste_neutro():
    return {
        "hue": 0.0,
        "saturation": 0.0,
        "lightness": 0.0,
        "colorize": False,
        "faixas": [{"hue": 0.0, "saturation": 0.0, "lightness": 0.0, "bounds": limites_neutros(i)} for i in range(6)],
        "seletivas": [_seletiva_neutra(nome) for nome in SELETIVAS],
    }


def _seletiva_neutra(nome):
    return {"hue": 0.0, "saturation": 0.0, "lightness": 0.0, "bounds": list(LIMITES_SELETIVAS[nome])}


def seletivas(ajuste):
    """Ajustes salvos antes das cores seletivas, ou dos limites delas, ganham os valores de fábrica."""
    if "seletivas" not in ajuste:
        ajuste["seletivas"] = [_seletiva_neutra(nome) for nome in SELETIVAS]
    for nome, faixa in zip(SELETIVAS, ajuste["seletivas"]):
        faixa.setdefault("bounds", list(LIMITES_SELETIVAS[nome]))
    return ajuste["seletivas"]


def mover_limite_luz(limites, k, valor):
    """Nos limites de luminosidade não há volta: cada alça fica entre as vizinhas, de 0 a 100%."""
    b = [float(v) for v in limites]
    piso = 0.0 if k == 0 else b[k - 1]
    teto = 100.0 if k == 3 else b[k + 1]
    b[k] = min(max(valor, piso), teto)
    return b


def faixa_neutra(faixa):
    return faixa["hue"] == 0 and faixa["saturation"] == 0 and faixa["lightness"] == 0


def ajuste_e_neutro(ajuste):
    if ajuste["colorize"]:
        return False
    return (
        ajuste["hue"] == 0 and ajuste["saturation"] == 0 and ajuste["lightness"] == 0
        and all(faixa_neutra(f) for f in ajuste["faixas"])
        and all(faixa_neutra(f) for f in seletivas(ajuste))
    )


def limites_canonicos(b):
    saida = [float(b[0])] * 4
    for k in range(1, 4):
        saida[k] = min(saida[k - 1] + (b[k] - saida[k - 1]) % 360.0, saida[0] + 359.0)
    centro = (saida[1] + saida[2]) / 2.0
    desvio = (centro + 30.0) % 360.0 - 30.0 - centro
    return [v + desvio for v in saida]


def mover_limite(limites, k, grau):
    b = limites_canonicos(limites)
    if k == 0:
        delta = (grau - b[0] + 180.0) % 360.0 - 180.0
        b[0] = max(min(b[0] + delta, b[1]), b[1] - 180.0)
    else:
        rel = (grau - b[0]) % 360.0
        teto = b[0] + 359.0 if k == 3 else b[k + 1]
        b[k] = min(max(b[0] + rel, b[k - 1]), teto)
    return b


def _peso(faixa, graus):
    a, b, c, d = faixa["bounds"]
    rel = lambda x: (x - a) % 360.0
    b = rel(b)
    c = max(rel(c), b)
    d = max(rel(d), c)
    h = rel(graus)
    subida = np.ones_like(h) if b <= 0 else h / b
    descida = np.ones_like(h) if d <= c else (d - h) / max(d - c, 1e-9)
    return np.where(h <= b, subida, np.where(h <= c, 1.0, np.where(h <= d, descida, 0.0)))


def _tabelas(faixas):
    graus = np.arange(TAMANHO_TABELA, dtype=np.float32) / (TAMANHO_TABELA - 1) * 360.0
    dh, ds, dl = (np.zeros(TAMANHO_TABELA, dtype=np.float32) for _ in range(3))
    for faixa in faixas:
        if faixa_neutra(faixa):
            continue
        peso = _peso(faixa, graus).astype(np.float32)
        dh += peso * faixa["hue"]
        ds += peso * faixa["saturation"] / 100.0
        dl += peso * faixa["lightness"] / 100.0
    return dh, ds, dl


def _ler_tabela(tabela, v):
    x = np.clip(v, 0.0, 1.0) * (len(tabela) - 1)
    i = np.floor(x).astype(np.int32)
    j = np.minimum(i + 1, len(tabela) - 1)
    f = x - i
    return tabela[i] * (1.0 - f) + tabela[j] * f


def rgb_para_hsl(c):
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    maior, menor = c.max(axis=-1), c.min(axis=-1)
    luz = (maior + menor) / 2.0
    d = maior - menor
    cinza = np.abs(d) < 1e-7
    seguro = np.where(cinza, 1.0, d)
    soma = maior + menor
    s = np.where(luz > 0.5, seguro / np.where(cinza, 1.0, 2.0 - soma), seguro / np.where(cinza, 1.0, soma))
    h = np.where(
        maior == r, np.mod((g - b) / seguro, 6.0),
        np.where(maior == g, (b - r) / seguro + 2.0, (r - g) / seguro + 4.0),
    )
    return np.where(cinza, 0.0, h / 6.0), np.where(cinza, 0.0, s), luz


def hsl_para_rgb(h, s, luz):
    q = np.where(luz < 0.5, luz * (1.0 + s), luz + s - luz * s)
    p = 2.0 * luz - q

    def canal(t):
        t = np.mod(t, 1.0)
        return np.where(
            t < 1.0 / 6.0, p + (q - p) * 6.0 * t,
            np.where(t < 0.5, q, np.where(t < 2.0 / 3.0, p + (q - p) * (2.0 / 3.0 - t) * 6.0, p)),
        )

    saida = np.stack([canal(h + 1.0 / 3.0), canal(h), canal(h - 1.0 / 3.0)], axis=-1)
    return np.where((s <= 0.0)[..., None], luz[..., None], saida)


def luz_principal(ll):
    """A luz do tom que mais aparece, sem contar contorno preto nem olho/brilho branco."""
    meio = ll[(ll > 0.1) & (ll < 0.92)]
    return float(np.clip(np.median(meio) if meio.size else 0.5, 0.05, 0.95))


def remapear_luz(ll, base, alvo):
    """Leva a luz `base` para `alvo`; o mais escuro escurece junto e o mais claro clareia junto."""
    alvo = float(np.clip(alvo, 0.0, 1.0))
    return np.where(ll <= base, ll * (alvo / base), alvo + (1.0 - alvo) * (ll - base) / (1.0 - base))


def aplicar(c, ajuste):
    """Aplica o ajuste em RGB float de 0 a 1 (..., 3)."""
    c = c.astype(np.float32)
    dh = ds = dl = None
    if not ajuste["colorize"] and any(not faixa_neutra(f) for f in ajuste["faixas"]):
        h0 = rgb_para_hsl(c)[0]
        tabela_h, tabela_s, tabela_l = _tabelas(ajuste["faixas"])
        dh, ds, dl = _ler_tabela(tabela_h, h0), _ler_tabela(tabela_s, h0), _ler_tabela(tabela_l, h0)
    matiz = ajuste["hue"] + (0.0 if dh is None else dh)
    sat = np.clip(ajuste["saturation"] / 100.0 + (0.0 if ds is None else ds), -1.0, 1.0)
    luz = float(np.clip(ajuste["lightness"] / 100.0, -1.0, 1.0))
    clarear = (lambda v: v + (1.0 - v) * luz) if luz > 0 else (lambda v: v * (1.0 + luz))

    if ajuste["colorize"]:
        ll = rgb_para_hsl(c)[2]
        s_abs = min(abs(float(sat)), 1.0)
        if s_abs > 0 or "alvo_luz" in ajuste:
            # Cor viva: o tom principal da parte vai para a luz da cor pura (ou da cor do conta-gotas);
            # sombra, brilho, contorno preto e olho branco continuam no mesmo lugar
            base = luz_principal(ll)
            alvo = float(ajuste.get("alvo_luz", base + (0.5 - base) * s_abs))
            ll = remapear_luz(ll, base, alvo)
        return hsl_para_rgb(
            np.full_like(ll, (matiz % 360.0) / 360.0),
            np.full_like(ll, s_abs),
            clarear(ll),
        ).astype(np.float32)

    hh, ss, ll = rgb_para_hsl(clarear(c))
    hh = np.mod(hh + matiz / 360.0, 1.0)
    sat = np.broadcast_to(sat, ss.shape)
    ss = np.clip(np.where(sat > 0.0, ss / np.maximum(1.0 - sat, 1.0 / 512.0), ss * (1.0 + sat)), 0.0, 1.0)
    saida = hsl_para_rgb(hh, ss, ll)
    if dl is not None:
        dl = np.clip(dl, -1.0, 1.0)
        alvo = np.where(dl > 0, saida.max(axis=-1), saida.min(axis=-1))
        saida = saida + (alvo[..., None] - saida) * np.abs(dl)[..., None]
    return _aplicar_seletivas(c, saida, seletivas(ajuste)).astype(np.float32)


def _rampa(x, a, b):
    return np.clip((x - a) / (b - a), 0.0, 1.0)


def _janela_matiz(graus, centro, cheio, borda):
    """1 até `cheio` graus do centro, caindo a 0 em `borda` graus."""
    dist = np.abs((graus - centro + 180.0) % 360.0 - 180.0)
    return 1.0 - _rampa(dist, cheio, borda)


def _trapezio(x, limites):
    """Os limites de luminosidade: sobe de a até b, cheio até c, desce até d."""
    a, b, c, d = limites
    subida = np.ones_like(x) if b <= a else _rampa(x, a, b)
    descida = np.ones_like(x) if d <= c else 1.0 - _rampa(x, c, d)
    return np.minimum(subida, descida)


def pesos_seletiva(c, nome, limites=None):
    """Quanto cada pixel pertence à cor: 0 a 1, só dentro dos limites dela, com borda suave como nas faixas."""
    limites = LIMITES_SELETIVAS[nome] if limites is None else limites
    h, _, l = rgb_para_hsl(c)
    graus = h * 360.0
    croma = c.max(axis=-1) - c.min(axis=-1)
    neutro = 1.0 - _rampa(croma, 0.08, 0.18)
    if nome in NEUTRAS:
        luz = _trapezio(l * 100.0, limites)
        if nome == "Preto":
            # O quase preto conta mesmo com um pouco de cor; marrom e vinho escuros, não
            return luz * np.maximum(neutro, 1.0 - _rampa(l, 0.08, 0.16))
        return luz * neutro
    colorido = (1.0 - neutro) * _rampa(l, 0.10, 0.20) * (1.0 - _rampa(l, 0.92, 0.98))
    # Só o vermelho bem claro já conta como rosa; o vermelho vivo dos puffles (60%) continua vermelho
    claro = _rampa(l, 0.70, 0.80)
    # Marrom é laranja escuro; vermelho escuro (vinho) continua vermelho, e laranja vivo continua laranja
    escuro = 1.0 - _rampa(l, 0.32, 0.42)
    escuro_quente = _janela_matiz(graus, 28.0, 10.0, 20.0) * escuro
    faixa = _peso({"bounds": limites}, graus)
    if nome == "Vermelho":
        return colorido * faixa * (1.0 - claro) * (1.0 - escuro_quente)
    if nome == "Laranja":
        return colorido * faixa * (1.0 - escuro_quente)
    if nome == "Rosa":
        return colorido * np.maximum(faixa, _janela_matiz(graus, 0.0, 12.0, 28.0) * claro)
    if nome == "Marrom":
        return colorido * faixa * escuro
    return colorido * faixa


def _mudar(c, faixa, nome):
    """Matiz, saturação e luminosidade de uma cor seletiva aplicados a todos os pixels."""
    h, s, l = rgb_para_hsl(c)
    matiz = faixa["hue"] / 360.0
    sat = faixa["saturation"] / 100.0
    luz = faixa["lightness"] / 100.0
    h2 = np.mod(h + matiz, 1.0)
    s2 = s + (1.0 - s) * sat if sat > 0 else s * (1.0 + sat)
    if nome in NEUTRAS:
        if faixa["hue"] != 0:
            # Preto, branco e cinza não têm matiz: aqui a Matiz pinta, como girar a do roxo.
            # Branco e preto puros não aceitam cor, então a claridade é trazida um pouco para o meio
            h2 = np.full_like(h, matiz % 1.0)
            s2 = np.full_like(s, 0.75 + 0.25 * sat if sat > 0 else 0.75 * (1.0 + sat))
            l = 0.18 + 0.64 * l
        else:
            # Sem matiz escolhida, saturar o cinza só o deixaria vermelho
            s2 = s
    l2 = l + (1.0 - l) * luz if luz > 0 else l * (1.0 + luz)
    return hsl_para_rgb(h2, np.clip(s2, 0.0, 1.0), np.clip(l2, 0.0, 1.0))


def _aplicar_seletivas(original, saida, lista):
    for nome, faixa in zip(SELETIVAS, lista):
        if faixa_neutra(faixa):
            continue
        peso = pesos_seletiva(original, nome, faixa["bounds"])[..., None]
        saida = saida * (1.0 - peso) + _mudar(saida, faixa, nome) * peso
    return saida


def mascara_da_parte(imagem, parte):
    """Peso de 0 a 1 de cada pixel na parte clicada; `parte` é (x, y) em fração da largura e da altura."""
    import textura
    from scipy import ndimage

    m = textura.regiao(imagem, parte[0] * imagem.width, parte[1] * imagem.height)
    if m is None:
        return np.zeros((imagem.height, imagem.width), np.float32)
    # Borda um pouquinho macia, para a cor nova encostar no contorno sem serrilhado
    return np.maximum(ndimage.gaussian_filter(m.astype(np.float32), 0.6), m)


def aplicar_imagem(imagem, ajuste, mascara=None):
    """Aplica o ajuste numa imagem RGBA; pixels 100% transparentes ficam como estão.

    Com "parte" no ajuste, só a parte clicada muda; `mascara` já pronta poupa o cálculo na prévia.
    """
    dados = np.array(imagem.convert("RGBA"))
    if mascara is None and ajuste.get("parte"):
        mascara = mascara_da_parte(imagem, ajuste["parte"])
    visiveis = dados[..., 3] > 0
    if mascara is not None:
        visiveis &= mascara > 0
    rgb = dados[visiveis][:, :3].astype(np.float32) / 255.0
    novo = aplicar(rgb, ajuste)
    if mascara is not None:
        peso = mascara[visiveis][:, None]
        novo = rgb * (1.0 - peso) + novo * peso
    dados[..., :3][visiveis] = np.clip(np.floor(novo * 255.0 + 0.5), 0, 255).astype(np.uint8)
    return Image.fromarray(dados)


def _srgb(v):
    return 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1 / 2.4) - 0.055


def cor_hsv(h, s=1.0):
    """Cor de tela de um matiz, como o Hsva::to_srgb da interface original."""
    return tuple(round(_srgb(v) * 255) for v in colorsys.hsv_to_rgb(h % 1.0, s, 1.0))


def _gradiente(paradas, largura, altura):
    x = np.linspace(0, len(paradas) - 1, largura)
    posicoes = np.arange(len(paradas))
    canais = [np.interp(x, posicoes, [p[i] for p in paradas]) for i in range(3)]
    linha = np.stack(canais, axis=-1).round().astype(np.uint8)
    return Image.fromarray(np.repeat(linha[None, :, :], altura, axis=0))


PARADAS_MATIZ = [cor_hsv(i / 12.0, 0.85) for i in range(13)]
PARADAS_LUZ = [(0, 0, 0), (128, 128, 128), (255, 255, 255)]
ESPECTRO_ENTRADA = [cor_hsv(i * 10.0 / 360.0) for i in range(37)]


ESCALA_LUZ = [(round(255 * i / 36),) * 3 for i in range(37)]


def escala_luz_ajustada(ajuste):
    """A barra do preto ao branco depois do ajuste, para preto, branco e cinza."""
    bruto = np.repeat((np.arange(37, dtype=np.float32) / 36.0)[:, None], 3, axis=1)
    saida = np.clip(np.floor(aplicar(bruto, ajuste) * 255.0 + 0.5), 0, 255).astype(int)
    return [tuple(int(v) for v in p) for p in saida]


def espectro_ajustado(ajuste):
    bruto = np.array([colorsys.hsv_to_rgb(i / 36.0, 1.0, 1.0) for i in range(37)], dtype=np.float32)
    saida = np.clip(np.floor(aplicar(bruto, ajuste) * 255.0 + 0.5), 0, 255).astype(int)
    return [tuple(int(v) for v in p) for p in saida]
