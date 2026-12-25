"""Conferência depois de restaurar: avisa o que pode ter saído errado. Não substitui olhar a foto."""
import cv2
import numpy as np


def conferir(antes, depois, relatorio_rostos=()):
    avisos = []
    ha, la = antes.shape[:2]
    hd, ld = depois.shape[:2]
    if abs(la / ha - ld / hd) > 0.01:
        avisos.append("A proporção da foto mudou.")
    pequeno_a = cv2.resize(antes, (256, round(256 * ha / la)), interpolation=cv2.INTER_AREA)
    pequeno_d = cv2.resize(depois, (256, round(256 * ha / la)), interpolation=cv2.INTER_AREA)
    la_, ld_ = (cv2.cvtColor(x, cv2.COLOR_RGB2LAB).astype(np.float32) for x in (pequeno_a, pequeno_d))
    # Cor: compara a média de cor das regiões (borrado), não os detalhes
    da = cv2.GaussianBlur(ld_[..., 1:], (0, 0), 6) - cv2.GaussianBlur(la_[..., 1:], (0, 0), 6)
    if np.percentile(np.hypot(da[..., 0], da[..., 1]), 95) > 25:
        avisos.append("Algumas cores mudaram bastante (normal se havia manchas fortes).")
    # Halo: bordas com reforço muito maior que no original
    g_a = cv2.Laplacian(cv2.cvtColor(pequeno_a, cv2.COLOR_RGB2GRAY), cv2.CV_32F)
    g_d = cv2.Laplacian(cv2.cvtColor(pequeno_d, cv2.COLOR_RGB2GRAY), cv2.CV_32F)
    if np.percentile(np.abs(g_d), 99.5) > 3.0 * max(np.percentile(np.abs(g_a), 99.5), 1):
        avisos.append("A nitidez ficou forte; se aparecerem contornos brancos, diminua a intensidade.")
    for r in relatorio_rostos:
        if r.get("tratado") and r["semelhanca"] < 0.55:
            avisos.append(f"O rosto {r['rosto'] + 1} mudou mais que o esperado; a força foi reduzida nele.")
    return avisos
