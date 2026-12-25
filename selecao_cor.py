"""Marca um item pela cor dele: em desenho, a IA de clique vê cada gomo como um objeto separado."""
import numpy as np
from PIL import Image, ImageFilter

PARECIDA = 26
ESCURO = 70
MENOR_PEDACO = 12
FUNDO_PARECIDO = 28
PANO_PARECIDO = 13


def parece_desenho(imagem):
    """Desenho tem poucas cores chapadas; em foto, elas se espalham."""
    a = np.array(imagem.convert("RGBA"))
    opacos = a[a[..., 3] >= 128][:, :3]
    if len(opacos) < 100:
        return False
    grupos = (opacos.astype(np.uint32) >> 3)
    _, quantos = np.unique(grupos[:, 0] << 10 | grupos[:, 1] << 5 | grupos[:, 2], return_counts=True)
    return np.sort(quantos)[-10:].sum() / len(opacos) >= 0.75


def tirar_fundo_liso(imagem):
    """Desenho em fundo de uma cor: apaga só o fundo ligado à borda, então o branco dos olhos fica. None se não servir."""
    from scipy.ndimage import binary_dilation, distance_transform_edt, label

    imagem = imagem.convert("RGBA")
    a = np.array(imagem).astype(np.float32)
    transparente = a[..., 3] < 128
    # O que já é transparente conta como fundo branco: é o caso de um recorte com halo colado de novo
    pixels = a[..., :3] * (a[..., 3:] / 255.0) + 255.0 * (1.0 - a[..., 3:] / 255.0)
    borda = np.concatenate([pixels[0], pixels[-1], pixels[:, 0], pixels[:, -1]])
    cor = np.median(borda, axis=0)
    if (np.linalg.norm(borda - cor, axis=1) <= FUNDO_PARECIDO).mean() < 0.6:
        return None
    distancia = np.linalg.norm(pixels - cor, axis=2)
    partes, _ = label(distancia <= FUNDO_PARECIDO)
    ligadas = np.unique(np.concatenate([partes[0], partes[-1], partes[:, 0], partes[:, -1]]))
    fundo = np.isin(partes, ligadas[ligadas > 0]) | transparente

    objetos, quantos = label(~fundo, structure=np.ones((3, 3)))
    if not quantos:
        return None
    tamanhos = np.bincount(objetos.ravel())
    tamanhos[0] = 0
    maior = int(np.argmax(tamanhos))
    if tamanhos[maior] < fundo.size * 0.02:
        return None
    # Pedaço cortado pela borda é sobra de outra imagem que veio junto no print; cisco também sai
    manter = tamanhos >= tamanhos[maior] * 0.002
    manter[np.unique(np.concatenate([objetos[0], objetos[-1], objetos[:, 0], objetos[:, -1]]))] = False
    manter[maior] = True
    manter[0] = False
    objeto = manter[objetos]
    recorte = np.uint8(np.dstack([pixels, objeto * 255.0]).round())
    if not parece_desenho(Image.fromarray(recorte)):
        return None

    # Na beirada, separa a cor do traço da cor do fundo, para não sobrar halo em outro fundo
    miolo = objeto & ~binary_dilation(~objeto, iterations=2)
    if not miolo.any():
        return Image.fromarray(recorte)
    fora = binary_dilation(objeto, iterations=1) & ~miolo
    indices = distance_transform_edt(~miolo, return_distances=False, return_indices=True)
    solida = pixels[tuple(indices)]
    referencia = np.maximum(np.linalg.norm(solida - cor, axis=2), 1.0)
    alfa = np.where(objeto, 255.0, 0.0)
    alfa[fora] = np.clip(distancia[fora] / referencia[fora], 0, 1) * 255.0
    saida = pixels.copy()
    saida[fora] = solida[fora]
    return Image.fromarray(np.uint8(np.dstack([saida, alfa]).round()))


def tirar_fundo_pelo_contorno(imagem, alfa_ia):
    """Desenho de traço preto em fundo colorido: o que está fora do traço é fundo. None se não for o caso."""
    from scipy.ndimage import binary_dilation, binary_fill_holes, label

    imagem = imagem.convert("RGBA")
    a = np.array(imagem).astype(np.float32)
    pixels = a[..., :3] * (a[..., 3:] / 255.0) + 255.0 * (1.0 - a[..., 3:] / 255.0)
    escuro = pixels.max(axis=2) < ESCURO
    borda = np.concatenate([escuro[0], escuro[-1], escuro[:, 0], escuro[:, -1]])
    # Fundo escuro se mistura com o traço, e aí não há contorno para seguir
    if borda.mean() > 0.2:
        return None
    # Fundo branco de verdade não é sobra de fundo colorido: aí pode haver outro objeto sem traço na página
    canto = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
    if ((canto[:, 3] >= 250) & (canto[:, :3].min(axis=1) >= 235)).mean() > 0.6:
        return None
    livre, _ = label(~escuro)
    bordas = np.unique(np.concatenate([livre[0], livre[-1], livre[:, 0], livre[:, -1]]))
    pedacos, quantos = label(~np.isin(livre, bordas[bordas > 0]), structure=np.ones((3, 3)))
    if not quantos:
        return None
    tamanhos = np.bincount(pedacos.ravel())
    tamanhos[0] = 0
    objeto = binary_fill_holes(pedacos == tamanhos.argmax())
    ia = alfa_ia >= 128
    area, area_ia = objeto.sum(), ia.sum()
    # Só vale se a IA achou o mesmo objeto e deixou fundo sobrando em volta dele
    if not area_ia or area < area_ia * 0.45 or area > area_ia * 0.92 or (objeto & ia).sum() < area * 0.8:
        return None
    # A sobra tem que abraçar o objeto, como um fundo; se não, é outro objeto ao lado, e ele não pode sumir
    volta = binary_dilation(objeto, iterations=4) & ~objeto
    if (volta & ia).sum() < volta.sum() * 0.5:
        return None
    # Fundo preso numa volta do traço, como dentro de um cachinho: pequeno e da cor que está lá fora
    anel = binary_dilation(objeto, iterations=12) & ~objeto & ~escuro & (a[..., 3] >= 128)
    if anel.any():
        amostra = pixels[anel][:: max(int(anel.sum()) // 400, 1)]
        presos = np.bincount(livre[objeto].ravel())
        for parte in np.nonzero((presos > 0) & (presos < area * 0.03))[0]:
            if parte == 0:
                continue
            cor = np.median(pixels[livre == parte], axis=0)
            if np.linalg.norm(amostra - cor, axis=1).min() <= FUNDO_PARECIDO:
                objeto[binary_dilation(livre == parte, iterations=1) & ~escuro] = False
    recorte = imagem.copy()
    recorte.putalpha(Image.fromarray((objeto * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6)))
    return recorte if parece_desenho(recorte) else None


def pontos_para_completar(imagem, alfa):
    """Onde clicar para a IA de clique pegar o objeto inteiro, se a IA rápida deixou parte dele de fora; senão None."""
    from scipy.ndimage import binary_dilation, binary_erosion, binary_opening, label

    objeto = alfa >= 128
    if objeto.sum() < alfa.size * 0.01:
        return None
    lab = np.array(imagem.convert("RGB").filter(ImageFilter.GaussianBlur(1.5)).convert("LAB")).astype(np.float32)
    borda = objeto & ~binary_erosion(objeto, iterations=max(min(alfa.shape) // 60, 4))
    # O tom mais escuro da beirada é o tecido; o claro costuma ser o fundo que veio junto
    valores = lab[borda]
    tecido = np.median(valores[valores[:, 0] <= np.percentile(valores[:, 0], 40)], axis=0)
    diferenca = lab - tecido
    # A luz muda muito no mesmo pano, então a claridade pesa menos que a cor
    parecido = np.sqrt((diferenca[..., 0] * 0.45) ** 2 + diferenca[..., 1] ** 2 + diferenca[..., 2] ** 2) <= PANO_PARECIDO
    partes, _ = label(binary_opening(parecido & ~objeto, iterations=2))
    encostadas = np.unique(partes[binary_dilation(objeto, iterations=4)])
    achado = np.isin(partes, encostadas[encostadas > 0])
    if achado.sum() < objeto.sum() * 0.3:
        return None
    return _pontos_no_miolo(objeto, 3) + _pontos_no_miolo(achado, 3)


def _pontos_no_miolo(regiao, quantos):
    """Pontos bem dentro da região e longe uns dos outros."""
    from scipy.ndimage import distance_transform_edt

    d = distance_transform_edt(regiao)
    pontos = []
    linhas, colunas = np.ogrid[: d.shape[0], : d.shape[1]]
    for _ in range(quantos):
        y, x = np.unravel_index(np.argmax(d), d.shape)
        if d[y, x] < 6:
            break
        pontos.append((float(x), float(y)))
        d[(linhas - y) ** 2 + (colunas - x) ** 2 < (d[y, x] * 2.2) ** 2] = 0
    return pontos


def juntar_objeto(alfa, marcado):
    """Soma ao recorte o que a IA de clique marcou, se ela de fato pegou o objeto, e não o fundo."""
    from scipy.ndimage import binary_closing, binary_fill_holes, gaussian_filter

    objeto = alfa >= 128
    if (marcado & objeto).sum() < objeto.sum() * 0.8 or marcado.mean() > 0.92:
        return alfa
    junto = binary_fill_holes(binary_closing(objeto | marcado, iterations=3))
    suave = np.clip(gaussian_filter((junto * 255.0).astype(np.float32), 0.8), 0, 255)
    return np.maximum(alfa, suave.astype(np.uint8))

def _cor_do_clique(lab, opaco, ponto):
    x, y = int(ponto[0]), int(ponto[1])
    altura, largura = opaco.shape
    if not (0 <= x < largura and 0 <= y < altura):
        return None
    y0, x0 = max(y - 2, 0), max(x - 2, 0)
    trecho = lab[y0:y + 3, x0:x + 3][opaco[y0:y + 3, x0:x + 3]]
    return np.median(trecho, axis=0) if len(trecho) else None


def mascara(imagem, positivos, negativos=(), so_ligado=None):
    """A cor clicada, em toda a imagem, mais o contorno que encosta nela; o direito tira o pedaço clicado."""
    from scipy.ndimage import binary_opening, distance_transform_edt, label

    imagem = imagem.convert("RGBA")
    if so_ligado is None:
        # Sempre só o que foi clicado (desenho ou foto): pegar a mesma cor na imagem toda confundia
        so_ligado = True
    opaco = np.array(imagem.getchannel("A")) >= 128
    lab = np.array(imagem.convert("RGB").convert("LAB")).astype(np.float32)
    sementes = [c for c in (_cor_do_clique(lab, opaco, p) for p in positivos) if c is not None]
    if not sementes:
        return Image.new("L", imagem.size, 0)
    distancia = np.min([np.linalg.norm(lab - c, axis=2) for c in sementes], axis=0)
    marcado = opaco & (distancia <= PARECIDA)

    partes, _ = label(marcado)
    tamanhos = np.bincount(partes.ravel())
    grande = tamanhos >= MENOR_PEDACO
    grande[0] = False
    altura, largura = opaco.shape
    for x, y in negativos:
        x, y = int(x), int(y)
        if 0 <= x < largura and 0 <= y < altura:
            grande[partes[y, x]] = False
    if so_ligado:
        # Foto: só os pedaços onde clicou (antes pegava a mesma cor espalhada pela foto inteira)
        clicados = {partes[int(y), int(x)] for x, y in positivos
                    if 0 <= int(x) < largura and 0 <= int(y) < altura} - {0}
        manter = np.zeros_like(grande)
        manter[list(clicados)] = True
        grande &= manter
    marcado = grande[partes]

    # Traços escuros e bordas finas ficam com a região mais próxima: quem encosta no item é do item
    claro_o_bastante = lab[..., 0] >= ESCURO
    outros = binary_opening(opaco & ~marcado & claro_o_bastante & (distancia > PARECIDA), iterations=2)
    for x, y in negativos:
        x, y = int(x), int(y)
        if 0 <= x < largura and 0 <= y < altura and partes[y, x] and not grande[partes[y, x]]:
            outros |= partes == partes[y, x]
    if marcado.any():
        ate_item = distance_transform_edt(~marcado)
        ate_outro = distance_transform_edt(~outros) if outros.any() else np.full(opaco.shape, np.inf)
        junto = opaco & ~outros & (ate_item <= ate_outro)
        if so_ligado:
            # Foto: só puxa contorno fino (até 4 px); antes engolia regiões escuras inteiras encostadas (a cauda preta)
            junto &= ate_item <= 4
        marcado |= junto
    return Image.fromarray((marcado * 255).astype(np.uint8))
