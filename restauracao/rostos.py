"""Rostos com o GFPGAN 1.4: opcional, com intensidade, por rosto, e conferindo se o rosto continua parecido.

O GFPGAN redesenha o rosto: o que ele devolve é uma estimativa, não detalhe recuperado de verdade.
Se o rosto novo ficar diferente demais do original (formato, posição de olhos/boca), a força baixa sozinha.
"""
from pathlib import Path

import cv2
import numpy as np

PASTA = Path(__file__).resolve().parent.parent / "modelos"
MOLDE = np.array([[0.37691676, 0.46864664], [0.62285697, 0.46912813], [0.50123859, 0.61331904],
                  [0.39308822, 0.72541100], [0.61150205, 0.72490465]], np.float32) * 512
_sessao = None


def _ia():
    global _sessao
    if _sessao is None:
        import onnxruntime as ort

        import ia_local; _sessao = ia_local.sessao(PASTA / "gfpgan_1.4.onnx")
    return _sessao


def liberar():
    global _sessao
    _sessao = None


def achar(rgb):
    """Rostos: lista de dicionários com os 5 pontos e a caixa, do maior para o menor."""
    a, l = rgb.shape[:2]
    escala = min(1.0, 1280 / max(a, l))
    pequena = cv2.resize(rgb, (round(l * escala), round(a * escala))) if escala < 1 else rgb
    det = cv2.FaceDetectorYN.create(str(PASTA / "face_detection_yunet_2023mar.onnx"), "", (pequena.shape[1], pequena.shape[0]), 0.6, 0.3, 50)
    _, achados = det.detect(cv2.cvtColor(pequena, cv2.COLOR_RGB2BGR))
    rostos = []
    for r in [] if achados is None else achados:
        rostos.append({"caixa": (r[:4] / escala).tolist(), "pontos": r[4:14].reshape(5, 2).astype(np.float32) / escala, "confianca": float(r[14])})
    return sorted(rostos, key=lambda r: -r["caixa"][2] * r["caixa"][3])


def semelhanca(a, b):
    """0..1: estrutura parecida (SSIM simples) entre dois recortes de rosto em cinza, num tamanho pequeno."""
    a = cv2.resize(cv2.cvtColor(a.astype(np.uint8), cv2.COLOR_RGB2GRAY), (96, 96)).astype(np.float32)
    b = cv2.resize(cv2.cvtColor(b.astype(np.uint8), cv2.COLOR_RGB2GRAY), (96, 96)).astype(np.float32)
    a, b = cv2.GaussianBlur(a, (0, 0), 2), cv2.GaussianBlur(b, (0, 0), 2)
    ma, mb = a.mean(), b.mean()
    va, vb, cov = a.var(), b.var(), ((a - ma) * (b - mb)).mean()
    c1, c2 = 6.5, 58.5
    return float(((2 * ma * mb + c1) * (2 * cov + c2)) / ((ma ** 2 + mb ** 2 + c1) * (va + vb + c2)))


FIEL_RAIO = 4.0   # no quadro de 512: o que é maior que isso (formas, sombras) fica do original


def restaurar(rgb, intensidade=0.7, quais=None, progresso=None, minimo_semelhanca=0.55, fiel=True):
    """Devolve (rgb, relatorio). `quais`: índices dos rostos a tratar (None = todos)."""
    rostos = achar(rgb)
    relatorio = []
    if not rostos:
        return rgb, relatorio
    s = _ia()
    saida = rgb.astype(np.float32)
    a, l = rgb.shape[:2]
    macia = np.zeros((512, 512), np.float32)
    cv2.rectangle(macia, (48, 48), (464, 464), 1.0, -1)
    macia = cv2.GaussianBlur(macia, (0, 0), 26)
    for i, rosto in enumerate(rostos):
        if quais is not None and i not in quais:
            relatorio.append({"rosto": i, "tratado": False})
            continue
        m, _ = cv2.estimateAffinePartial2D(rosto["pontos"], MOLDE, method=cv2.LMEDS)
        if m is None:
            continue
        recorte = cv2.warpAffine(rgb, m, (512, 512), borderMode=cv2.BORDER_REPLICATE)
        entrada = ((recorte.astype(np.float32) / 255 - 0.5) / 0.5).transpose(2, 0, 1)[None]
        novo = (np.clip(s.run(None, {"input": entrada})[0][0].transpose(1, 2, 0), -1, 1) + 1) / 2 * 255
        if np.std(rgb) and np.allclose(rgb[..., 0], rgb[..., 1], atol=3):
            # Foto P&B: o rosto novo também sem cor
            novo = np.repeat(novo.mean(-1, keepdims=True), 3, -1)
        if fiel:
            # Rosto fiel: formato, olhos, nariz, boca, sombras e expressão vêm da foto (a parte "grossa" da imagem);
            # do GFPGAN entra só o detalhe fino, a nitidez. Assim ele não troca o rosto da pessoa.
            orig = recorte.astype(np.float32)
            novo = cv2.GaussianBlur(orig, (0, 0), FIEL_RAIO) + (novo - cv2.GaussianBlur(novo, (0, 0), FIEL_RAIO))
            novo = np.clip(novo, 0, 255)
        parecido = semelhanca(recorte, novo)
        forca = intensidade if parecido >= minimo_semelhanca else intensidade * 0.4
        volta = cv2.invertAffineTransform(m)
        no_lugar = cv2.warpAffine(novo, volta, (l, a), borderMode=cv2.BORDER_REPLICATE)
        peso = cv2.warpAffine(macia, volta, (l, a))[..., None] * forca
        saida = saida * (1 - peso) + no_lugar * peso
        relatorio.append({"rosto": i, "tratado": True, "semelhanca": round(parecido, 2), "forca": round(forca, 2)})
        if progresso:
            progresso((i + 1) / len(rostos))
    return np.clip(saida, 0, 255).astype(np.uint8), relatorio
