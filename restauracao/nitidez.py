"""Ruído e nitidez: tira o grão sem apagar textura e realça só o que já existe, sem halo."""
import cv2
import numpy as np


def tirar_ruido(rgb, nivel, forca=1.0, monocromatica=False):
    """Non-Local Means na força medida do ruído; textura de papel (grão fino e regular) também sai."""
    h = float(np.clip(nivel * 0.8 * forca, 1.5, 12))   # mais forte que isso deixa a foto com cara de aquarela
    if monocromatica:
        cinza = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
        limpo = cv2.fastNlMeansDenoising(cinza, None, h=h, templateWindowSize=7, searchWindowSize=21)
        return np.dstack([limpo] * 3)
    return cv2.fastNlMeansDenoisingColored(rgb, None, h, max(h * 0.6, 2), 7, 21)


def tirar_textura_do_papel(L, forca=1.0):
    """Papel de foto texturizado (linho, risquinhos regulares): é um padrão repetido, que no espectro vira picos
    isolados longe do centro. Esses picos são abaixados; o resto da imagem (formas, bordas) não muda.
    L float 0..255 -> (L, achou_textura)."""
    a, l = L.shape
    F = np.fft.fftshift(np.fft.fft2(L - L.mean()))
    mag = np.log1p(np.abs(F))
    # Fundo do espectro: a mesma imagem bem suavizada; pico é o que sobra muito acima dele
    fundo = cv2.GaussianBlur(cv2.medianBlur(mag.astype(np.float32), 5), (0, 0), 6)
    yy, xx = np.ogrid[:a, :l]
    raio = np.hypot((yy - a / 2) / (a / 2), (xx - l / 2) / (l / 2))
    pico = (mag - fundo > 1.6) & (raio > 0.08)
    if pico.sum() < 4:
        return L, False
    # Notch macio em volta de cada pico
    notch = cv2.GaussianBlur(cv2.dilate(pico.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(np.float32), (0, 0), 2)
    ganho = 1 - np.clip(notch, 0, 1) * min(forca, 1.0)
    limpo = np.real(np.fft.ifft2(np.fft.ifftshift(F * ganho))) + L.mean()
    return limpo.astype(np.float32), True


def realcar(rgb, quanto=0.6, raio=1.4):
    """Máscara de nitidez na luz, com limite: só bordas reais, e o reforço é cortado para não fazer halo."""
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    L = lab[..., 0]
    borrado = cv2.GaussianBlur(L, (0, 0), raio)
    detalhe = L - borrado
    detalhe = np.where(np.abs(detalhe) < 2, 0, detalhe)        # ruído baixo não é realçado
    reforco = np.clip(detalhe * quanto, -14, 14)                 # nada de halo branco/preto
    lab[..., 0] = np.clip(L + reforco, 0, 255)
    return cv2.cvtColor(lab.astype(np.uint8), cv2.COLOR_LAB2RGB)
