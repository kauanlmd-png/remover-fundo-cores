"""Restaurar foto antiga com qualidade, sem inventar rostos.

1) Limpeza (OpenCV, < 1 s): foto P&B/sépia vira P&B neutro; poeira e riscos finos são preenchidos pela vizinhança
   (inpaint); iluminação desigual corrigida; contraste local suave (CLAHE); ruído reduzido preservando bordas.
2) IA de fotos Real-ESRGAN General x4v3 (Qualcomm, ONNX): recupera nitidez e aumenta 2x. É um modelo de restauração,
   não generativo de rostos: trabalha em pedaços e mantém o que já existe na foto.
"""
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

MODELO = Path(__file__).resolve().parent / "modelos" / "real_esrgan_general_x4v3.onnx"
ENTRADA_MAXIMA = 900      # lado maior que entra na IA (mantém rápido no processador)
SAIDA_MAXIMA = 2400
PEDACO, SOBRA = 128, 12   # o modelo recebe 128x128 fixo
_sessao = None


def _ia():
    global _sessao
    if _sessao is None:
        import onnxruntime as ort
        import ia_local; _sessao = ia_local.sessao(MODELO)
    return _sessao


def eh_monocromatica(rgb):
    mx, mn = rgb.max(-1).astype(np.float32), rgb.min(-1).astype(np.float32)
    return float(np.median((mx - mn) / np.maximum(mx, 1))) < 0.35


def limpar(cinza):
    """cinza uint8 -> uint8 limpo, mesmo tamanho."""
    lado = max(cinza.shape)
    # iluminação desigual: divide pela luz de fundo, só pela metade
    k = int(lado / 10) | 1
    fundo = cv2.GaussianBlur(cinza.astype(np.float32), (k, k), 0)
    plano = cinza / np.maximum(fundo, 12) * float(fundo.mean())
    g = np.clip(0.65 * cinza + 0.35 * plano, 0, 255).astype(np.uint8)
    # poeira e riscos finos: pontos claros/escuros pequenos que destoam (top-hat), preenchidos pela vizinhança
    ker = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    pontos = cv2.max(cv2.morphologyEx(g, cv2.MORPH_TOPHAT, ker), cv2.morphologyEx(g, cv2.MORPH_BLACKHAT, ker))
    limite = max(float(np.percentile(pontos, 99.3)), 28)
    mascara = cv2.dilate((pontos > limite).astype(np.uint8) * 255, np.ones((2, 2), np.uint8))
    g = cv2.inpaint(g, mascara, 3, cv2.INPAINT_TELEA)
    # contraste local suave (não estoura sombras nem partes claras)
    g = cv2.addWeighted(g, 0.5, cv2.createCLAHE(clipLimit=1.3, tileGridSize=(6, 6)).apply(g), 0.5, 0)
    lo, hi = np.percentile(g, 0.2), np.percentile(g, 99.8)
    g = np.clip((g.astype(np.float32) - lo) * 255 / max(hi - lo, 1), 0, 255).astype(np.uint8)
    # ruído: média não-local, preserva contornos
    return cv2.fastNlMeansDenoising(g, None, h=3, templateWindowSize=7, searchWindowSize=21)


def _ampliar(rgb, progresso):
    """rgb float32 0..1 (A, L, 3) -> 4x, em pedaços de 128 com sobra."""
    sessao = _ia()
    nome = sessao.get_inputs()[0].name
    a, l = rgb.shape[:2]
    passo = PEDACO - 2 * SOBRA
    saida = np.zeros((a * 4, l * 4, 3), np.float32)
    pos = [(y, x) for y in range(0, a, passo) for x in range(0, l, passo)]
    pad = np.pad(rgb, ((SOBRA, PEDACO), (SOBRA, PEDACO), (0, 0)), mode="reflect")
    for n, (y, x) in enumerate(pos):
        bloco = pad[y:y + PEDACO, x:x + PEDACO].transpose(2, 0, 1)[None]
        r = sessao.run(None, {nome: np.ascontiguousarray(bloco)})[0][0].transpose(1, 2, 0)
        h, w = min(passo, a - y), min(passo, l - x)
        saida[y * 4:(y + h) * 4, x * 4:(x + w) * 4] = r[SOBRA * 4:(SOBRA + h) * 4, SOBRA * 4:(SOBRA + w) * 4]
        if progresso:
            progresso(0.15 + 0.8 * (n + 1) / len(pos))
    return np.clip(saida, 0, 1)


def restaurar(imagem, progresso=None):
    imagem = imagem.convert("RGBA")
    alfa = imagem.getchannel("A")
    rgb = np.array(imagem.convert("RGB"))
    if eh_monocromatica(rgb):
        # pesa menos o azul: manchas amarelas/azuladas do papel quase somem
        cinza = np.clip(rgb[..., 0] * 0.40 + rgb[..., 1] * 0.45 + rgb[..., 2] * 0.15, 0, 255).astype(np.uint8)
        limpo = np.repeat(limpar(cinza)[..., None], 3, -1)
    else:
        ycc = cv2.cvtColor(rgb, cv2.COLOR_RGB2YCrCb)
        ycc[..., 0] = limpar(ycc[..., 0])
        limpo = cv2.cvtColor(ycc, cv2.COLOR_YCrCb2RGB)
    if progresso:
        progresso(0.15)
    base = Image.fromarray(limpo)
    if max(base.size) > ENTRADA_MAXIMA:
        f = ENTRADA_MAXIMA / max(base.size)
        base = base.resize((round(base.width * f), round(base.height * f)), Image.Resampling.LANCZOS)
    ia = _ampliar(np.asarray(base, np.float32) / 255.0, progresso)
    # tamanho final: 2x da foto (até SAIDA_MAXIMA)
    f = min(2.0, SAIDA_MAXIMA / max(imagem.size))
    tam = (round(imagem.width * f), round(imagem.height * f))
    # base fiel = foto limpa ampliada; da IA entra só o detalhe fino (passa-alta), com moderação
    fiel = np.asarray(Image.fromarray(limpo).resize(tam, Image.Resampling.LANCZOS), np.float32) / 255.0
    ia = np.asarray(Image.fromarray((ia * 255 + 0.5).astype(np.uint8)).resize(tam, Image.Resampling.LANCZOS), np.float32) / 255.0
    detalhe = ia - cv2.GaussianBlur(ia, (0, 0), 1.4)
    grande = np.clip(fiel + 0.35 * detalhe, 0, 1)
    if eh_monocromatica(limpo):
        grande = np.repeat(grande.mean(-1, keepdims=True), 3, -1)  # sem cor inventada
    final = Image.fromarray((grande * 255 + 0.5).astype(np.uint8), "RGB").convert("RGBA")
    final.putalpha(alfa.resize(final.size, Image.Resampling.LANCZOS))
    if progresso:
        progresso(1.0)
    return final
