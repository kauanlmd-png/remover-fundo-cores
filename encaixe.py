"""Encaixa um recorte transparente na foto, sem IA generativa e sem mudar seu tamanho."""
import cv2
import numpy as np
from PIL import Image


def _caixa(alfa, margem=0, limite=None):
    ys, xs = np.nonzero(alfa > 8)
    if not len(xs):
        return None
    h, w = alfa.shape
    x0 = max(int(xs.min()) - margem, 0)
    y0 = max(int(ys.min()) - margem, 0)
    x1 = min(int(xs.max()) + 1 + margem, w)
    y1 = min(int(ys.max()) + 1 + margem, h)
    if limite is not None:
        x0, y0 = max(x0, limite[0]), max(y0, limite[1])
        x1, y1 = min(x1, limite[2]), min(y1, limite[3])
    return (x0, y0, x1, y1) if x0 < x1 and y0 < y1 else None


def _anel(objeto, margem):
    objeto = objeto.astype(np.uint8)
    afastado = cv2.dilate(objeto, np.ones((2 * margem + 1, 2 * margem + 1), np.uint8)) > 0
    perto = cv2.dilate(objeto, np.ones((5, 5), np.uint8)) > 0
    return afastado & ~perto


def _cor_e_luz(rgb, alfa, fundo, anel):
    """Aproxima 60% da média de luz/cor e só parcialmente do contraste, preservando a identidade."""
    objeto = alfa > 0.65
    if objeto.sum() < 30 or anel.sum() < 50:
        return rgb, "Cor: vizinhança insuficiente; mantida."
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    lab_fundo = cv2.cvtColor(fundo, cv2.COLOR_RGB2LAB).astype(np.float32)
    media = lab[objeto].mean(0)
    desvio = np.maximum(lab[objeto].std(0), 1.0)
    alvo = lab_fundo[anel].mean(0)
    desvio_alvo = np.maximum(lab_fundo[anel].std(0), 1.0)
    delta = np.clip(0.60 * (alvo - media), [-35, -25, -25], [35, 25, 25])
    escala = np.clip(1 + 0.60 * (desvio_alvo / desvio - 1), [0.82, 0.85, 0.85], [1.28, 1.20, 1.20])
    novo = (lab - media) * escala + media + delta
    novo = cv2.cvtColor(np.clip(novo, 0, 255).astype(np.uint8), cv2.COLOR_LAB2RGB)
    peso = np.clip(alfa, 0, 1)[..., None]
    return np.clip(rgb * (1 - peso) + novo * peso, 0, 255).astype(np.uint8), "Cor e luz harmonizadas (60%)."


def _foco(rgb, alfa, fundo, anel):
    objeto = alfa > 0.75
    if objeto.sum() < 50 or anel.sum() < 50:
        return rgb, alfa, 0.0, 0.0
    cinza = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    cinza_fundo = cv2.cvtColor(fundo, cv2.COLOR_RGB2GRAY)
    var_elemento = float(cv2.Laplacian(cinza, cv2.CV_32F)[objeto].var())
    var_fundo = float(cv2.Laplacian(cinza_fundo, cv2.CV_32F)[anel].var())
    if var_fundo >= var_elemento * 0.75 or var_fundo > 300:
        return rgb, alfa, var_elemento, var_fundo
    sigma = float(np.clip(0.45 * (var_elemento / max(var_fundo, 1.0)) ** 0.25, 0.35, 2.4))
    a = alfa.astype(np.float32)
    pre = rgb.astype(np.float32) * a[..., None]
    pre = cv2.GaussianBlur(pre, (0, 0), sigma)
    nova_a = cv2.GaussianBlur(a, (0, 0), sigma)
    novo = pre / np.maximum(nova_a[..., None], 1e-4)
    return np.clip(novo, 0, 255).astype(np.uint8), np.clip(nova_a, 0, 1), var_elemento, var_fundo


def _ruido(rgb, alfa, fundo, anel):
    objeto = alfa > 0.65
    if objeto.sum() < 50 or anel.sum() < 50:
        return rgb, 0.0
    cinza_fundo = cv2.cvtColor(fundo, cv2.COLOR_RGB2GRAY).astype(np.float32)
    fino_fundo = cinza_fundo - cv2.GaussianBlur(cinza_fundo, (0, 0), 1.2)
    alvo = float(np.percentile(np.abs(fino_fundo[anel]), 90) / 1.645)
    cinza = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    fino = cinza - cv2.GaussianBlur(cinza, (0, 0), 1.2)
    atual = float(np.percentile(np.abs(fino[objeto]), 90) / 1.645)
    intensidade = float(np.clip(np.sqrt(max(alvo * alvo - atual * atual, 0)) * 0.8, 0, 5))
    if intensidade < 0.20:
        return rgb, alvo
    rng = np.random.default_rng(rgb.shape[0] * 10007 + rgb.shape[1])
    ruido = rng.normal(0, intensidade, alfa.shape).astype(np.float32)
    novo = rgb.astype(np.float32) + ruido[..., None] * np.clip(alfa, 0, 1)[..., None]
    return np.clip(novo, 0, 255).astype(np.uint8), alvo


def _borda(rgb, alfa):
    """Tira a cor contaminada da borda sem apagar detalhe e fecha com feather de aproximadamente 1 px."""
    a8 = np.clip(alfa * 255, 0, 255).astype(np.uint8)
    borda = ((a8 > 8) & (a8 < 245)).astype(np.uint8) * 255
    if borda.any():
        limpa = cv2.inpaint(rgb, borda, 3, cv2.INPAINT_TELEA)
        peso = (borda.astype(np.float32) / 255 * 0.70)[..., None]
        rgb = np.clip(rgb * (1 - peso) + limpa * peso, 0, 255).astype(np.uint8)
    suave = cv2.GaussianBlur(a8, (0, 0), 0.8).astype(np.float32) / 255
    alfa = np.clip(0.45 * alfa + 0.55 * suave, 0, 1)
    alfa[alfa < 0.025] = 0
    return rgb, alfa


def _direcao_da_luz(fundo, caixa):
    x0, y0, x1, y1 = caixa
    cinza = cv2.cvtColor(cv2.GaussianBlur(fundo, (0, 0), 8), cv2.COLOR_RGB2GRAY).astype(np.float32)
    esquerda = float(cinza[y0:y1, x0:(x0 + x1) // 2].mean())
    direita = float(cinza[y0:y1, (x0 + x1) // 2:x1].mean())
    topo = float(cinza[y0:(y0 + y1) // 2, x0:x1].mean())
    baixo = float(cinza[(y0 + y1) // 2:y1, x0:x1].mean())
    return esquerda - direita, topo - baixo


def _sombra(alfa, fundo, caixa_original):
    """Sombra escura, baixa e desfocada; preto com alfa equivale a multiplicar a foto ao compor."""
    h, w = alfa.shape
    x0, y0, x1, y1 = caixa_original
    ew, eh = x1 - x0, y1 - y0
    lx, ly = _direcao_da_luz(fundo, _caixa((alfa > 8 / 255).astype(np.uint8), max(20, eh // 4)) or caixa_original)
    dx = float(np.clip(lx / 255 * ew * 0.15, -ew * 0.08, ew * 0.08))
    dy = max(4.0, eh * 0.035) + max(0.0, ly / 255 * eh * 0.05)
    yy = np.arange(h, dtype=np.float32)[:, None]
    peso_baixo = np.clip((yy - (y0 + 0.55 * eh)) / max(0.40 * eh, 1), 0, 1)
    base = alfa.astype(np.float32) * peso_baixo
    deslocada = cv2.warpAffine(base, np.float32([[1, 0, dx], [0, 1, dy]]), (w, h))
    sombra = cv2.GaussianBlur(deslocada, (0, 0), max(3.0, ew * 0.025)) * 0.22
    rgba = np.zeros((h, w, 4), np.uint8)
    rgba[..., 3] = np.clip(sombra * 255, 0, 255).astype(np.uint8)
    return rgba, (dx, dy)


def _ocluir_apoio(rgb, alfa, fundo):
    """Segmentação por cor do apoio sob os pés; só corta quando a área e a cor são convincentes."""
    objeto = alfa > 0.5
    ys, xs = np.nonzero(objeto)
    if not len(xs):
        return alfa, False
    h, w = alfa.shape
    y_max = int(ys.max())
    altura_obj = max(y_max - int(ys.min()) + 1, 1)
    pes = objeto & (np.arange(h)[:, None] >= y_max - 0.16 * altura_obj)
    pxs = np.nonzero(pes)[1]
    if not len(pxs):
        return alfa, False
    x0, x1 = max(int(pxs.min()) - 12, 0), min(int(pxs.max()) + 13, w)
    y0, y1 = y_max + 2, min(y_max + max(12, int(0.12 * altura_obj)), h)
    amostra = fundo[y0:y1, x0:x1]
    if amostra.size == 0 or amostra.shape[0] < 3 or amostra.shape[1] < 3:
        return alfa, False
    lab = cv2.cvtColor(fundo, cv2.COLOR_RGB2LAB).astype(np.float32)
    lab_amostra = lab[y0:y1, x0:x1]
    cinza = cv2.cvtColor(amostra, cv2.COLOR_RGB2GRAY)
    semente = cinza <= np.percentile(cinza, 45)
    if semente.sum() < 12:
        return alfa, False
    cor = np.median(lab_amostra[semente], axis=0)
    dist_amostra = np.linalg.norm(lab_amostra[semente] - cor, axis=1)
    if np.percentile(dist_amostra, 75) > 28:
        return alfa, False
    limiar = max(18.0, float(np.percentile(dist_amostra, 85) + 7))
    candidato = np.linalg.norm(lab - cor, axis=2) < limiar
    candidato = cv2.morphologyEx(candidato.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8)) > 0
    quantas, partes = cv2.connectedComponents(candidato.astype(np.uint8))
    marcas = set(np.unique(partes[y0:y1, x0:x1][semente])) - {0}
    apoio = np.isin(partes, list(marcas)) if marcas else np.zeros_like(objeto)
    apoio = cv2.dilate(apoio.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    zona = np.arange(h)[:, None] >= y_max - 0.28 * altura_obj
    corte = apoio & objeto & zona
    area_pes = max(int((objeto & zona).sum()), 1)
    if corte.sum() < 4 or corte.sum() > area_pes * 0.65 or corte.sum() > objeto.sum() * 0.12:
        return alfa, False
    peso = cv2.GaussianBlur(corte.astype(np.float32), (0, 0), 0.65)
    return alfa * (1 - peso), True


def encaixar_na_foto(elemento, fundo, pes_atras=False, progresso=None):
    """Recebe o elemento e a foto no quadro da página; devolve recorte, metadados e sombra separada."""
    progresso = progresso or (lambda _f: None)
    rgba = np.array(elemento.convert("RGBA"))
    base = np.array(fundo.convert("RGB"))
    alfa_original = rgba[..., 3].astype(np.float32) / 255
    caixa_obj = _caixa(rgba[..., 3])
    if caixa_obj is None:
        raise ValueError("O elemento não tem pixels visíveis.")
    margem = max(28, int(max(caixa_obj[2] - caixa_obj[0], caixa_obj[3] - caixa_obj[1]) * 0.22))
    caixa = _caixa(rgba[..., 3], margem)
    x0, y0, x1, y1 = caixa
    rgb = rgba[y0:y1, x0:x1, :3].copy()
    alfa = alfa_original[y0:y1, x0:x1].copy()
    fundo_recorte = base[y0:y1, x0:x1]
    anel = _anel(alfa > 0.35, max(12, margem // 2))
    relatorio = []
    progresso(0.12)
    rgb, texto = _cor_e_luz(rgb, alfa, fundo_recorte, anel)
    relatorio.append(texto)
    progresso(0.34)
    rgb, alfa, var_elemento, var_fundo = _foco(rgb, alfa, fundo_recorte, anel)
    relatorio.append(f"Foco: desfoque da foto {var_fundo:.1f}; elemento {var_elemento:.1f}.")
    progresso(0.52)
    rgb, ruido = _ruido(rgb, alfa, fundo_recorte, anel)
    relatorio.append(f"Ruído da foto medido: {ruido:.2f}.")
    progresso(0.66)
    oclusao = False
    if pes_atras:
        alfa, oclusao = _ocluir_apoio(rgb, alfa, fundo_recorte)
        relatorio.append("Pés atrás do apoio." if oclusao else "Oclusão pulada: apoio sem confiança.")
    rgb, alfa = _borda(rgb, alfa)
    nova = np.dstack([rgb, np.clip(alfa * 255, 0, 255).astype(np.uint8)])
    progresso(0.80)
    sombra, direcao = _sombra(alfa_original, base, caixa_obj)
    caixa_sombra = _caixa(sombra[..., 3], 2)
    sombra_crop = Image.fromarray(sombra[caixa_sombra[1]:caixa_sombra[3], caixa_sombra[0]:caixa_sombra[2]]) if caixa_sombra else None
    info = {
        "caixa": caixa, "caixa_sombra": caixa_sombra, "relatorio": relatorio,
        "direcao_luz": direcao, "oclusao": oclusao,
    }
    progresso(1.0)
    return Image.fromarray(nova, "RGBA"), sombra_crop, info
