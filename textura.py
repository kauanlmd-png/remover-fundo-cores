"""Copiar e colar textura: pega o "tecido" de uma parte (o corpo de um puffle de cristal) e veste em outra.

A parte é o que o clique alcança sem atravessar o contorno escuro; olhos e boca, cercados de contorno, ficam de fora.
"""
import numpy as np
from PIL import Image
from scipy import ndimage

import cores

CONTORNO = 40       # brilho (0 a 255) abaixo do qual o pixel é linha de contorno
PARECIDA = 20       # pedaços soltos com cor média tão parecida assim entram junto (tufos de pelo)
MENOR_PEDACO = 0.004
FRESTA = 2          # quantos pixels a linha engrossa para fechar frestas entre partes vizinhas


def _brilho(rgb):
    return rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114


def regiao(imagem, x, y, juntar_parecidos=True):
    """Máscara da parte clicada; None se o clique caiu no contorno ou no transparente."""
    a = np.array(imagem.convert("RGBA")).astype(np.float32)
    h, w = a.shape[:2]
    x, y = int(round(x)), int(round(y))
    if not (0 <= x < w and 0 <= y < h):
        return None
    # Contorno é escuro e sem cor; um azul escuro de faceta tem cor e continua fazendo parte
    croma = a[..., :3].max(-1) - a[..., :3].min(-1)
    # Contorno colorido bem escuro (o vinho em volta de um puffle vermelho) continua sendo linha
    livre = (a[..., 3] > 128) & ((_brilho(a[..., :3]) > CONTORNO) | ((croma > 50) & (a[..., :3].max(-1) > 100)))
    # Linha fina deixa frestas que juntam partes vizinhas (o boné com o corpo): separa com a linha
    # 1 pixel mais grossa e, no fim, devolve à parte a beirada que ficou de fora
    separado = livre & ~ndimage.binary_dilation(~livre, iterations=FRESTA)
    if not separado[y, x]:
        # Clique em cima de uma linha: usa o pixel livre mais perto
        dist, (iy, ix) = ndimage.distance_transform_edt(~separado, return_indices=True)
        if dist[y, x] > 8:
            return None
        y, x = iy[y, x], ix[y, x]
    rot, n = ndimage.label(separado)
    mascara = rot == rot[y, x]
    if juntar_parecidos and n > 1:
        # Desenho chapado: os tufos de pelo separados por linhas têm a mesma cor e entram junto
        base = np.median(a[..., :3][mascara], axis=0)
        # Só quando a parte é de cor lisa (sem contar a beirada misturada com o contorno)
        cores_parte = a[..., :3][mascara]
        if (np.percentile(cores_parte, 95, axis=0) - np.percentile(cores_parte, 5, axis=0)).max() < 70:
            cores = np.stack([ndimage.mean(a[..., c], rot, np.arange(1, n + 1)) for c in range(3)], 1)
            tamanhos = ndimage.sum(separado, rot, np.arange(1, n + 1))
            perto = (np.linalg.norm(cores - base, axis=1) < PARECIDA) & (tamanhos > mascara.sum() * MENOR_PEDACO)
            mascara |= np.isin(rot, 1 + np.where(perto)[0])
    return ndimage.binary_dilation(mascara, iterations=FRESTA) & livre


def pintar(imagem, x, y, cor):
    """Balde de tinta: a parte clicada vira a cor, sem passar do contorno; devolve a imagem nova ou None.

    O tom principal da parte fica exatamente na cor; as sombras e os brilhos do desenho continuam,
    mais escuros e mais claros que ela na mesma medida (preto que vira vermelho fica vermelho vivo,
    não vinho)."""
    mascara = regiao(imagem, x, y, juntar_parecidos=False)
    if mascara is None or mascara.sum() < 4:
        return None
    a = np.array(imagem.convert("RGBA")).astype(np.float32)
    miolo = ndimage.binary_erosion(mascara, iterations=2)
    ll = cores.rgb_para_hsl(a[..., :3][mascara] / 255.0)[2]
    base = cores.luz_principal(cores.rgb_para_hsl(a[..., :3][miolo if miolo.sum() > 20 else mascara] / 255.0)[2])
    h, s, alvo = (float(v) for v in cores.rgb_para_hsl(np.array(cor[:3], np.float32) / 255.0))
    novo = cores.hsl_para_rgb(np.full_like(ll, h), np.full_like(ll, s), cores.remapear_luz(ll, base, alvo))
    a[..., :3][mascara] = novo * 255.0
    return Image.fromarray(np.floor(a + 0.5).clip(0, 255).astype(np.uint8), "RGBA")


def mesma_cor(imagem, x, y):
    """Os pixels ligados ao clique que têm a mesma cor dele (com sombra e brilho), mesmo sem contorno fechado."""
    a = np.array(imagem.convert("RGBA")).astype(np.float32)
    h, w = a.shape[:2]
    x, y = int(round(x)), int(round(y))
    if not (0 <= x < w and 0 <= y < h) or a[y, x, 3] < 128:
        return None
    hh, ss, ll = cores.rgb_para_hsl(a[..., :3] / 255.0)
    if ss[y, x] < 0.2 or not (0.1 < ll[y, x] < 0.92):
        return None
    dif = np.abs(hh - hh[y, x])
    dif = np.minimum(dif, 1.0 - dif)
    parecido = (a[..., 3] > 128) & (dif < 15 / 360) & (ss > 0.35) & (ll > 0.12) & (ll < 0.92)
    rot, _ = ndimage.label(parecido)
    return rot == rot[y, x] if rot[y, x] else None


def cor_principal(pixels):
    """A cor de uma parte de uma cor só, mesmo com sombra e brilho (o corpo vermelho de um puffle).

    Devolve None quando a parte tem várias cores (cristal, desenho estampado): aí é textura."""
    rgb = pixels.astype(np.float32) / 255.0
    h, s, l = cores.rgb_para_hsl(rgb)
    meio = (l > 0.1) & (l < 0.92)
    if meio.sum() < 4:
        return None
    colorido = meio & (s > 0.2)
    if colorido.sum() < meio.sum() * 0.6:
        # Quase sem cor (cinza, preto, branco): é lisa se o claro/escuro não varia demais
        cinza = (np.percentile(rgb[meio], 90, axis=0) - np.percentile(rgb[meio], 10, axis=0)).max() < 0.25
        return tuple(int(v) for v in np.median(pixels[meio], axis=0)) if cinza else None
    # Uma cor só = todas as matizes juntas (média circular com pouca dispersão)
    ang = h[colorido] * 2 * np.pi
    juntas = np.hypot(np.cos(ang).mean(), np.sin(ang).mean())
    if juntas < 0.94:
        return None
    # O tom principal é o que mais aparece entre os mais claros (a sombra não manda na cor)
    claros = colorido & (l >= np.median(l[colorido]))
    return tuple(int(v) for v in np.median(pixels[claros], axis=0))


def copiar(imagem, x, y):
    """A textura da parte clicada, recortada no tamanho dela, com os buracos (olhos, boca) tapados."""
    mascara = regiao(imagem, x, y, juntar_parecidos=False)
    if mascara is None or mascara.sum() < 50:
        return None
    rgb = np.array(imagem.convert("RGB"))
    # Branco grande (olho que vazou pela linha fina) não é textura; brilhinhos pequenos são e ficam
    cor = rgb.astype(np.float32)
    branco = mascara & (_brilho(cor) > 215) & ((cor.max(-1) - cor.min(-1)) < 40)
    rot, n = ndimage.label(ndimage.binary_dilation(branco, iterations=2) & mascara)
    if n:
        tamanhos = ndimage.sum(branco, rot, np.arange(1, n + 1))
        mascara &= ~np.isin(rot, 1 + np.where(tamanhos > mascara.sum() * 0.01)[0])
    # A borda encosta no contorno e vem escurecida: fica de fora
    miolo = ndimage.binary_erosion(mascara, iterations=2)
    if miolo.sum() > 50:
        mascara = miolo
    ys, xs = np.nonzero(mascara)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    recorte, m = rgb[y0:y1, x0:x1], mascara[y0:y1, x0:x1]
    # Buracos ganham a cor do pedaço de textura mais perto, para não levar branco de olho para o outro
    _, (iy, ix) = ndimage.distance_transform_edt(~m, return_indices=True)
    return Image.fromarray(recorte[iy, ix])


def colar(imagem, x, y, textura):
    """Veste a textura na parte clicada, esticada no tamanho dela; devolve a imagem nova ou None."""
    mascara = regiao(imagem, x, y)
    if mascara is None or mascara.sum() < 50:
        return None
    a = np.array(imagem.convert("RGBA")).astype(np.float32)
    ys, xs = np.nonzero(mascara)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    # Só os TONS da origem, não o desenho dela: cada pixel do destino pega a cor da origem que está no
    # mesmo nível de claro/escuro (pelo percentil). O desenho, as sombras e os detalhes do destino ficam;
    # olho, boca e contorno da origem nunca vêm junto.
    origem = np.array(textura.convert("RGB")).reshape(-1, 3).astype(np.float32)
    origem = origem[np.argsort(_brilho(origem), kind="stable")]
    # Paleta lisa: a origem em 256 faixas de claro/escuro, cada uma com a cor média (sem chuvisco)
    faixas = np.array_split(origem, min(256, len(origem)))
    paleta = np.array([f.mean(0) for f in faixas if len(f)], np.float32)
    trecho = a[y0:y1, x0:x1, :3]
    m = mascara[y0:y1, x0:x1]
    # Destino: cada pixel fica tão mais claro/escuro que o meio da origem quanto ele já era em relação ao
    # meio dele mesmo. Cor lisa vira o tom do meio da origem, liso; sombra e luz do desenho continuam
    brilho = ndimage.gaussian_filter(_brilho(trecho), 1.0)
    brilho_paleta = _brilho(paleta)
    desejado = np.median(brilho_paleta) + (brilho[m] - np.median(brilho[m]))
    idx = np.clip(np.searchsorted(brilho_paleta, desejado), 0, len(paleta) - 1)
    novo = trecho.copy()
    cor = paleta[idx]
    # Se a origem não tem um tom tão escuro/claro quanto o pedido, escurece/clareia o mais próximo
    ajuste = np.clip(desejado / np.maximum(brilho_paleta[idx], 1.0), 0.4, 1.6)[:, None]
    novo[m] = np.clip(cor * ajuste, 0, 255)
    # Encosta no contorno sem serrilhado: a borda mistura um pouco com o que já tinha
    suave = ndimage.gaussian_filter(mascara.astype(np.float32), 0.7)[y0:y1, x0:x1][..., None] * m[..., None]
    a[y0:y1, x0:x1, :3] = trecho * (1 - suave) + novo * suave
    return Image.fromarray(a.clip(0, 255).astype(np.uint8), "RGBA")
