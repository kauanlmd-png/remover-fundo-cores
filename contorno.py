"""Contorno preto em volta da imagem (da silhueta inteira), liso, como o traço dos desenhos.

Também corrige contorno falhado ou serrilhado: a faixa preta entra um pouco para dentro da beirada,
cobrindo o que sobrou do traço antigo. Furos de dentro (o meio de uma alça, por exemplo) não ganham contorno.
"""
import numpy as np
from PIL import Image
from scipy import ndimage

# Fração do lado maior do desenho (sem a margem transparente), no padrão dos puffles: o traço do puffle preto de
# boné mede 1,07% do desenho; 0.0136 aqui dá esse mesmo traço visível (a borda macia come ~22%).
ESPESSURAS = {"médio": 0.0136}


def medir(imagem):
    """Grossura (px) do contorno escuro que a imagem já tem: área do traço escuro colado na beirada / tamanho da beirada."""
    a = np.array(imagem.convert("RGBA")).astype(np.int16)
    silhueta = ndimage.binary_fill_holes(a[..., 3] > 128)
    dentro = ndimage.distance_transform_edt(silhueta)
    escuro = silhueta & (a[..., :3].max(-1) < 90)
    # Só o escuro que encosta na beirada e fica perto dela (olho e boca no meio não contam)
    perto = escuro & (dentro <= max(dentro.max() * 0.08, 6))
    rotulos, n = ndimage.label(perto)
    na_beirada = np.unique(rotulos[(dentro <= 1.5) & perto])
    traco = np.isin(rotulos, na_beirada[na_beirada > 0])
    beirada = (dentro > 0) & (dentro <= 1.5)
    if beirada.sum() == 0 or traco.sum() == 0:
        return None
    return float(traco.sum() / beirada.sum())


LADO_MINIMO = 1600   # imagem menor que isso ganha resolução antes do traço: ampliada na página, não fica torto


def contornar(imagem, espessura="médio", cor=(0, 0, 0), pixels=None):
    """Devolve (imagem com contorno, fator): a imagem pode voltar maior (`fator` vezes) para o traço sair liso;
    quem usa divide a escala por `fator` e ela continua do mesmo tamanho na página."""
    imagem = imagem.convert("RGBA")
    # Mede o desenho, não a imagem: margem transparente grande deixava o traço grosso demais
    caixa = imagem.getchannel("A").point(lambda v: 255 if v > 128 else 0).getbbox() or (0, 0, *imagem.size)
    lado = max(caixa[2] - caixa[0], caixa[3] - caixa[1])
    fator = float(np.clip(LADO_MINIMO / max(lado, 1), 1, 4))
    if fator > 1.05:
        imagem = imagem.convert("RGBa").resize((round(imagem.width * fator), round(imagem.height * fator)), Image.Resampling.LANCZOS).convert("RGBA")
        lado *= fator
    else:
        fator = 1.0
    traco = max(pixels * fator if pixels else ESPESSURAS.get(espessura, 0.0136) * lado, 1.5)
    folga = int(np.ceil(traco)) + 4
    base = Image.new("RGBA", (imagem.width + 2 * folga, imagem.height + 2 * folga), (0, 0, 0, 0))
    base.paste(imagem, (folga, folga))
    a = np.array(base).astype(np.float32)
    alfa = a[..., 3] / 255.0
    silhueta = ndimage.binary_fill_holes(alfa > 0.5)
    dentro = ndimage.distance_transform_edt(silhueta)
    # O contorno novo é desenhado a partir do CORPO (o colorido), não da beirada da imagem: o contorno velho,
    # torto e de grossura variada, é tirado antes. Velho = escuro que encosta na beirada (até 4 traços de fundo).
    escuro = silhueta & (a[..., :3].max(-1) < 150) & (dentro <= traco * 4)
    rotulos, _ = ndimage.label(escuro)
    na_beirada = np.unique(rotulos[(dentro <= 2) & (rotulos > 0)])
    velho = np.isin(rotulos, na_beirada[na_beirada > 0])
    corpo = silhueta & ~velho
    # Liso: fecha os risquinhos finos entre tufos e alisa o serrilhado (raio na escala do traço)
    raio = max(traco * 0.6, 2)
    corpo = ndimage.gaussian_filter(corpo.astype(np.float32), raio) > 0.5
    corpo = ndimage.binary_fill_holes(corpo)
    fora = ndimage.distance_transform_edt(~corpo)
    dentro_corpo = ndimage.distance_transform_edt(corpo)
    beirada = np.where(corpo, -dentro_corpo + 0.5, fora - 0.5)   # negativo = dentro do corpo
    # Faixa com a grossura do padrão, quase toda para fora do corpo (é onde estava o contorno velho)
    de, ate = -traco * 0.2, traco * 0.8
    cobertura = np.clip(ate - beirada + 0.5, 0, 1) * np.clip(beirada - de + 0.5, 0, 1)
    cobertura = np.clip(cobertura, 0, 1)
    tinta = np.array(cor, np.float32)
    a[..., :3] = a[..., :3] * (1 - cobertura[..., None]) + tinta * cobertura[..., None]
    # Fora da beirada de fora do traço novo não sobra nada (nem o serrilhado do contorno velho)
    visivel = np.clip(ate - beirada + 0.5, 0, 1)
    a[..., 3] = np.maximum(a[..., 3] * visivel, cobertura * 255)
    return Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA"), fator
