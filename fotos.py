"""Ferramentas para fotos, com modelos abertos rodando no próprio PC:

- HD para fotos: Real-ESRGAN x2 (a do desenho fica no hd.py)
- Melhorar rostos: acha os rostos (YuNet, do OpenCV) e refaz cada um com o GFPGAN 1.4
- Apagar objeto: o LaMa completa a área pintada como se o objeto nunca tivesse estado ali

O "Restaurar foto antiga" do menu é outro (restaurar.py): de propósito, ele não refaz rostos.
"""
from pathlib import Path

import logging
import math
import os

import cv2
import numpy as np
from PIL import Image

PASTA = Path(__file__).resolve().parent / "modelos"
_sessoes = {}

# Onde ficam os olhos, o nariz e os cantos da boca num rosto de 512 × 512 do GFPGAN
MOLDE_ROSTO = np.array([[0.37691676, 0.46864664], [0.62285697, 0.46912813], [0.50123859, 0.61331904],
                        [0.39308822, 0.72541100], [0.61150205, 0.72490465]], np.float32) * 512


def _ia(nome):
    if nome not in _sessoes:
        import onnxruntime as ort

        # Otimização completa e todos os núcleos: o LaMa caiu de ~4,7 s para ~3,3 s por passada
        # O LaMa usa FFT, que a placa (DirectML) não roda: vai direto pro processador, sem perder tempo tentando
        if "DmlExecutionProvider" in ort.get_available_providers() and not nome.startswith("lama"):
            # Placa de vídeo (DirectML): bem mais rápido que o processador
            try:
                opcoes = ort.SessionOptions()
                opcoes.enable_mem_pattern = False
                opcoes.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
                opcoes.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_EXTENDED
                s = ort.InferenceSession(str(PASTA / nome), opcoes, providers=["DmlExecutionProvider", "CPUExecutionProvider"])
                # Teste: se a placa não roda alguma operação do modelo, fica no processador
                s.run(None, {i.name: np.zeros([1 if not isinstance(d, int) else d for d in i.shape], np.float32) for i in s.get_inputs()})
                _sessoes[nome] = s
                return s
            except Exception:
                logging.getLogger(__name__).warning("Placa de vídeo não rodou %s; usando o processador", nome)
        opcoes = ort.SessionOptions()
        opcoes.intra_op_num_threads = os.cpu_count() or 4
        # Sem a reserva de memória do ONNX: gasta um pouco mais de processador, mas não prende RAM com a IA parada
        opcoes.enable_cpu_mem_arena = True
        opcoes.enable_mem_pattern = True
        # Otimizar o modelo levava ~1 min a cada abertura: na 1ª vez salva o otimizado e depois só carrega
        otimizado = PASTA / (nome + ".otimizado.ort.onnx")
        if otimizado.exists():
            opcoes.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
            caminho = otimizado
        else:
            opcoes.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            opcoes.optimized_model_filepath = str(otimizado)
            caminho = PASTA / nome
        _sessoes[nome] = ort.InferenceSession(str(caminho), opcoes, providers=["CPUExecutionProvider"])
    return _sessoes[nome]


def _separar(imagem):
    imagem = imagem.convert("RGBA")
    a = np.array(imagem)
    return a[..., :3].copy(), a[..., 3].copy()


def _juntar(rgb, alfa):
    if alfa.shape != rgb.shape[:2]:
        alfa = np.array(Image.fromarray(alfa).resize((rgb.shape[1], rgb.shape[0]), Image.Resampling.LANCZOS))
    return Image.fromarray(np.dstack([rgb, alfa]).astype(np.uint8), "RGBA")


# ------------------------------------------------------------------ HD para fotos

def hd_foto(imagem, progresso=None, entrada_maxima=640, pedaco=320, sobra=16):
    # 640 na entrada vira 1280 na saída, uns 10 s no processador; mais que isso demoraria demais
    """Dobra o tamanho com o Real-ESRGAN de fotos; devolve (imagem, fator)."""
    original = imagem.size
    if max(imagem.size) > entrada_maxima:
        f = entrada_maxima / max(imagem.size)
        imagem = imagem.resize((round(imagem.width * f), round(imagem.height * f)), Image.Resampling.LANCZOS)
    rgb, alfa = _separar(imagem)
    sessao = _ia("real_esrgan_x2.onnx")
    entrada = rgb.astype(np.float32) / 255.0
    a, l = rgb.shape[:2]
    saida = np.zeros((a * 2, l * 2, 3), np.float32)
    pedacos = [(y, x) for y in range(0, a, pedaco) for x in range(0, l, pedaco)]
    for n, (y, x) in enumerate(pedacos):
        y0, x0, y1, x1 = max(y - sobra, 0), max(x - sobra, 0), min(y + pedaco + sobra, a), min(x + pedaco + sobra, l)
        bloco = entrada[y0:y1, x0:x1]
        # O modelo dobra separando pixels em pares: largura e altura têm que ser pares
        bloco = np.pad(bloco, ((0, bloco.shape[0] % 2), (0, bloco.shape[1] % 2), (0, 0)), mode="edge")
        r = sessao.run(None, {"input": bloco.transpose(2, 0, 1)[None]})[0][0].transpose(1, 2, 0)
        ya, xa = min(pedaco, a - y) * 2, min(pedaco, l - x) * 2
        saida[y * 2:y * 2 + ya, x * 2:x * 2 + xa] = r[(y - y0) * 2:(y - y0) * 2 + ya, (x - x0) * 2:(x - x0) * 2 + xa]
        if progresso:
            progresso((n + 1) / len(pedacos))
    nova = _juntar((np.clip(saida, 0, 1) * 255 + 0.5).astype(np.uint8), alfa)
    return nova, nova.width / original[0]


# ------------------------------------------------------------------ Rostos

def achar_rostos(rgb):
    """Lista de 5 pontos (olhos, nariz, cantos da boca) de cada rosto achado."""
    a, l = rgb.shape[:2]
    escala = min(1.0, 1280 / max(a, l))
    pequena = cv2.resize(rgb, (round(l * escala), round(a * escala))) if escala < 1 else rgb
    detector = cv2.FaceDetectorYN.create(str(PASTA / "face_detection_yunet_2023mar.onnx"), "", (pequena.shape[1], pequena.shape[0]), 0.7, 0.3, 50)
    _, achados = detector.detect(cv2.cvtColor(pequena, cv2.COLOR_RGB2BGR))
    if achados is None:
        return []
    return [r[4:14].reshape(5, 2).astype(np.float32) / escala for r in achados]


def melhorar_rostos(imagem, forca=0.85, progresso=None):
    """Cada rosto é recortado, refeito pelo GFPGAN e devolvido no lugar com borda macia; devolve (imagem, quantos)."""
    rgb, alfa = _separar(imagem)
    rostos = achar_rostos(rgb)
    if not rostos:
        return None, 0
    sessao = _ia("gfpgan_1.4.onnx")
    saida = rgb.astype(np.float32)
    a, l = rgb.shape[:2]
    # Máscara macia do rosto no quadro de 512: some nas bordas para a emenda não aparecer
    macia = np.zeros((512, 512), np.float32)
    cv2.rectangle(macia, (40, 40), (472, 472), 1.0, -1)
    macia = cv2.GaussianBlur(macia, (0, 0), 24)
    for n, pontos in enumerate(rostos):
        m, _ = cv2.estimateAffinePartial2D(pontos, MOLDE_ROSTO, method=cv2.LMEDS)
        if m is None:
            continue
        rosto = cv2.warpAffine(rgb, m, (512, 512), borderMode=cv2.BORDER_REPLICATE)
        entrada = ((rosto.astype(np.float32) / 255.0 - 0.5) / 0.5).transpose(2, 0, 1)[None]
        novo = sessao.run(None, {"input": entrada})[0][0].transpose(1, 2, 0)
        novo = (np.clip(novo, -1, 1) + 1) / 2 * 255
        volta = cv2.invertAffineTransform(m)
        rosto_no_lugar = cv2.warpAffine(novo, volta, (l, a), borderMode=cv2.BORDER_REPLICATE)
        peso = cv2.warpAffine(macia, volta, (l, a))[..., None] * forca
        saida = saida * (1 - peso) + rosto_no_lugar * peso
        if progresso:
            progresso((n + 1) / len(rostos))
    return _juntar(np.clip(saida, 0, 255).astype(np.uint8), alfa), len(rostos)


# ------------------------------------------------------------------ Apagar objeto

def _fundo_liso(rgb, m):
    """Reconhece desfoque liso pela textura fina do entorno, sem confundir um gradiente com textura."""
    mu = m.astype(np.uint8)
    anel = (cv2.dilate(mu, np.ones((41, 41), np.uint8)) > 0) & ~(cv2.dilate(mu, np.ones((5, 5), np.uint8)) > 0)
    if anel.sum() < 40:
        return False
    cinza = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float32)
    fino = cinza - cv2.GaussianBlur(cinza, (0, 0), 1.2)
    # Percentil robusto: um pedacinho de objeto fora da máscara não faz o fundo inteiro parecer texturizado.
    return float(np.percentile(np.abs(fino[anel]), 90)) < 2.2


def _suavizar_area_lisa(rgb, preenchida, m):
    """Em fundo desfocado, tira grão/manchas do preenchimento e faz uma emenda com feather."""
    if not _fundo_liso(rgb, m):
        return preenchida
    lisa = cv2.bilateralFilter(preenchida, 0, 14, 3)
    lisa = cv2.GaussianBlur(lisa, (0, 0), 1.4)
    peso = cv2.GaussianBlur(m.astype(np.float32), (0, 0), 1.8)[..., None]
    peso = np.maximum(peso, m[..., None])
    saida = preenchida.astype(np.float32) * (1 - peso) + lisa.astype(np.float32) * peso
    return np.clip(saida, 0, 255).astype(np.uint8)


def apagar(imagem, mascara, progresso=None):
    """O LaMa preenche onde `mascara` (L, branco = apagar) marca, olhando o que tem em volta.
    `progresso(fração)` (opcional) recebe o andamento de 0 a 1."""
    progresso = progresso or (lambda _f: None)
    rgb, alfa = _separar(imagem)
    m = np.array(mascara.convert("L").resize(imagem.size)) > 127
    if not m.any():
        return None
    m = cv2.dilate(m.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    ys, xs = np.nonzero(m)
    a, l = m.shape
    if max(xs.max() - xs.min(), ys.max() - ys.min()) < 40:
        # Marquinha pequena (ponto, sujeira): preenchimento clássico, instantâneo e bom nesse tamanho
        progresso(1.0)
        preenchida = cv2.inpaint(rgb, m.astype(np.uint8) * 255, 5, cv2.INPAINT_NS)
        return _juntar(_suavizar_area_lisa(rgb, preenchida, m), alfa)
    clonada = _clonar_fundo_uniforme(rgb, m)
    if clonada is not None:
        # Fundo de textura uniforme (grama, areia, parede): um pedaço vizinho de verdade, sem os borrões da IA
        progresso(1.0)
        return _juntar(clonada, alfa)
    if max(xs.max() - xs.min(), ys.max() - ys.min()) > 280:
        # Traço comprido (um poste, um fio): em pedaços, cada um numa janela de ~600 px, quase sem reduzir.
        # Reduzir a área inteira para 512 px deixava o preenchimento borrado e a IA redesenhava o objeto.
        saida = rgb.copy()
        restante = m.copy()
        # Pedaços maiores = menos passadas da IA (~3 s cada no processador)
        # 640 px por janela = quase sem reduzir para os 512 da IA (860 deixava borrado)
        lado, meio_pedaco = 640, 280
        total = int(restante.sum())
        while restante.any():
            progresso(0.05 + 0.9 * (1 - restante.sum() / total))
            ys, xs = np.nonzero(restante)
            # Pedaço = a parte do traço que cabe num quadrado a partir do primeiro ponto restante
            y_ini, x_ini = ys[0], xs[np.argmin(np.abs(ys - ys[0]))]
            pedaco = restante & (np.abs(np.arange(a)[:, None] - y_ini) < meio_pedaco) & (np.abs(np.arange(l)[None, :] - x_ini) < meio_pedaco)
            restante &= ~pedaco
            # Pedaço em fundo uniforme (céu, areia): carimbo, na hora e sem névoa; o resto vai para a IA
            clonado = _clonar_fundo_uniforme(saida, pedaco, ocultar=restante)
            saida = clonado if clonado is not None else _apagar_janela(saida, pedaco, lado, ocultar=restante)
        progresso(1.0)
        return _juntar(saida, alfa)
    # Uma passada só da IA: o andamento é estimado pelo tempo (~3 s no processador) até ela terminar
    import threading, time
    fim = threading.Event()

    def relogio():
        t0 = time.time()
        while not fim.wait(0.25):
            progresso(min(0.05 + 0.9 * (1 - math.exp(-(time.time() - t0) / 2.5)), 0.95))

    threading.Thread(target=relogio, daemon=True).start()
    try:
        saida = _apagar_janela(rgb, m, None)
    finally:
        fim.set()
    progresso(1.0)
    return _juntar(saida, alfa)


def _clonar_fundo_uniforme(rgb, m, ocultar=None):
    """Carimbo: se em volta da área for tudo a mesma textura, copia um pedaço vizinho do mesmo tamanho para cima dela,
    com o tom acertado e a emenda macia. Devolve None quando o fundo não é uniforme (aí quem resolve é a IA)."""
    ys, xs = np.nonzero(m)
    h, w = m.shape
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    bh, bw = y1 - y0, x1 - x0
    mu = m.astype(np.uint8)
    margem = max(12, int(max(bh, bw) * 0.35))
    anel = (cv2.dilate(mu, np.ones((2 * margem + 1, 2 * margem + 1), np.uint8)) > 0) & ~m
    if ocultar is not None:
        # O resto do objeto, ainda por apagar, não conta como vizinhança nem pode ser copiado
        anel &= ~ocultar
        m = m | ocultar
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    suave = cv2.GaussianBlur(lab, (0, 0), 4)
    # Uniforme = a cor média da vizinhança quase não varia (detalhe fino pode variar à vontade)
    if anel.sum() < 100 or suave[anel].std(0).max() > 9:
        return None
    alvo = suave[anel].mean(0)
    melhor = None
    # Deslocamentos que levam a área (com a margem) para fora dela mesma
    py, px = bh + 2 * margem + 6, bw + 2 * margem + 6
    for dy, dx in ((0, px), (0, -px), (py, 0), (-py, 0), (py, px), (py, -px), (-py, px), (-py, -px), (0, 2 * px), (0, -2 * px)):
        sy0, sx0 = y0 + dy - margem, x0 + dx - margem
        sy1, sx1 = y1 + dy + margem, x1 + dx + margem
        if sy0 < 0 or sx0 < 0 or sy1 > h or sx1 > w:
            continue
        # A origem não pode ter nada marcado nem fugir do padrão (sem pé de jogador, sem linha do campo)
        if m[sy0:sy1, sx0:sx1].any():
            continue
        diferenca = float(np.percentile(np.abs(suave[sy0:sy1, sx0:sx1] - alvo).max(-1), 97))
        if diferenca < 14 and (melhor is None or diferenca < melhor[0]):
            melhor = (diferenca, dy, dx)
    if melhor is None:
        return None
    _, dy, dx = melhor
    dentro = (cv2.dilate(mu, np.ones((9, 9), np.uint8)) > 0)
    yy, xx = np.nonzero(dentro)
    copia = rgb.astype(np.float32)
    copia[yy, xx] = rgb[yy + dy, xx + dx]
    # Tom: a diferença de luz/cor entre o lugar e a origem, alisada, corrige a cópia (sem emenda de tom)
    dif = cv2.GaussianBlur(rgb.astype(np.float32), (0, 0), margem / 2) - cv2.GaussianBlur(np.roll(rgb, (-dy, -dx), (0, 1)).astype(np.float32), (0, 0), margem / 2)
    dif_sem_area = cv2.inpaint(np.clip(dif + 128, 0, 255).astype(np.uint8), cv2.dilate(mu, np.ones((margem | 1, margem | 1), np.uint8)), 5, cv2.INPAINT_TELEA).astype(np.float32) - 128
    copia[yy, xx] += dif_sem_area[yy, xx]
    peso = cv2.GaussianBlur(dentro.astype(np.float32), (0, 0), 3)[..., None]
    peso = np.maximum(peso, m[..., None])
    saida = rgb.astype(np.float32) * (1 - peso) + copia * peso
    return _suavizar_area_lisa(rgb, np.clip(saida, 0, 255).astype(np.uint8), m)


def _uniformizar(trecho, m, r, escala):
    """Deixa a parte preenchida mais uniforme: some com riscos e manchas fracas que a IA inventa
    (filtro que alisa diferenças pequenas de cor e mantém bordas fortes), acerta o tom médio com a
    vizinhança e devolve o granulado da foto, para não ficar liso demais perto do resto."""
    if not m.any():
        return r
    liso = _fundo_liso(trecho, m)
    # Alisa só manchas bem fracas; em fundo desfocado não devolve nitidez nem inventa granulado.
    lisa = cv2.bilateralFilter(r, 0, 12, max(3.0, 3.0 * escala))
    if liso:
        lisa = cv2.GaussianBlur(lisa, (0, 0), 1.4)
    elif escala > 1.05:
        borrada = cv2.GaussianBlur(lisa, (0, 0), 0.8 * escala)
        lisa = cv2.addWeighted(lisa, 1 + 0.6 * min(escala - 1, 1.5), borrada, -0.6 * min(escala - 1, 1.5), 0)
    mu = m.astype(np.uint8)
    anel = (cv2.dilate(mu, np.ones((25, 25), np.uint8)) > 0) & ~m
    borda = (cv2.dilate(mu, np.ones((3, 3), np.uint8)) > 0) & m & ~(cv2.erode(mu, np.ones((25, 25), np.uint8)) > 0)
    out = lisa.astype(np.float32)
    if anel.sum() > 50 and borda.sum() > 50:
        # Diferença de tom média entre a vizinhança e a beirada preenchida, aplicada suave
        delta = trecho[anel].astype(np.float32).mean(0) - out[borda].mean(0)
        out += np.clip(delta, -12, 12) * 0.6
        fino = trecho.astype(np.float32) - cv2.GaussianBlur(trecho, (0, 0), 1.2).astype(np.float32)
        ruido = float(np.clip(fino[anel].std(), 0, 8))
        if not liso and ruido > 0.5:
            rng = np.random.default_rng(0)
            g = rng.normal(0, ruido, out.shape[:2]).astype(np.float32)
            out += cv2.GaussianBlur(g, (0, 0), 0.6)[..., None]
    return np.clip(out, 0, 255).astype(np.uint8)


def _apagar_janela(rgb, m, lado_fixo, ocultar=None):
    """O LaMa numa janela quadrada em volta da área `m` (com fundo em volta para ele entender o que completar).
    `ocultar`: o resto do traço, ainda por apagar, fica escondido da IA para ela não "continuar" o objeto."""
    ys, xs = np.nonzero(m)
    a, l = m.shape
    # Um quadrado em volta da área, com bastante fundo de cada lado para o LaMa entender o que completar
    lado = lado_fixo or int(max(xs.max() - xs.min(), ys.max() - ys.min()) * 1.7) + 32
    lado = min(max(lado, 256), max(a, l))
    cx, cy = (xs.min() + xs.max()) // 2, (ys.min() + ys.max()) // 2
    x0, y0 = int(np.clip(cx - lado // 2, 0, max(l - lado, 0))), int(np.clip(cy - lado // 2, 0, max(a - lado, 0)))
    x1, y1 = min(x0 + lado, l), min(y0 + lado, a)
    trecho, trecho_m = rgb[y0:y1, x0:x1], m[y0:y1, x0:x1]
    entrada = cv2.resize(trecho, (512, 512), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    escondido = trecho_m if ocultar is None else (trecho_m | ocultar[y0:y1, x0:x1])
    entrada_m = (cv2.resize(escondido.astype(np.uint8), (512, 512), interpolation=cv2.INTER_NEAREST) > 0).astype(np.float32)
    entrada = entrada * (1 - entrada_m[..., None])
    sessao = _ia("lama_fp32.onnx")
    r = sessao.run(None, {"image": entrada.transpose(2, 0, 1)[None], "mask": entrada_m[None, None]})[0][0].transpose(1, 2, 0)
    if r.max() <= 1.5:
        r = r * 255
    r = cv2.resize(np.clip(r, 0, 255).astype(np.uint8), (x1 - x0, y1 - y0), interpolation=cv2.INTER_CUBIC)
    r = _uniformizar(trecho, trecho_m, r, max(x1 - x0, y1 - y0) / 512)
    # Só a área marcada muda, com a beirada macia (mais larga quando a IA trabalhou reduzida)
    escala = max(x1 - x0, y1 - y0) / 512
    peso = cv2.GaussianBlur(trecho_m.astype(np.float32), (0, 0), max(2.0, 2.0 * escala))[..., None]
    peso = np.maximum(peso, trecho_m[..., None])
    saida = rgb.astype(np.float32)
    saida[y0:y1, x0:x1] = trecho * (1 - peso) + r * peso
    return np.clip(saida, 0, 255).astype(np.uint8)



# --- LaMa num processo à parte -------------------------------------------------------------------
# Abrir o LaMa (200 MB) segura o Python por ~11 s; na mesma janela do app isso congelava a tela.
# Num processo separado, a tela continua lisa enquanto ele carrega e trabalha.
_processo = None


def _pool():
    global _processo
    if _processo is None:
        from concurrent.futures import ProcessPoolExecutor
        _processo = ProcessPoolExecutor(max_workers=1)
    return _processo


def _aquecer():
    _ia("lama_fp32.onnx")


PASTA_APP = __import__("pathlib").Path(__file__).resolve().parent
_SERVIDOR, _CHAVE = ("127.0.0.1", 47613), b"remover-fundo-lama"


def _servidor(pedido, espera=None):
    """Fala com o lama_servidor.py (a IA sempre ligada). Devolve None se ele não estiver rodando."""
    from multiprocessing.connection import Client
    try:
        con = Client(_SERVIDOR, authkey=_CHAVE)
    except OSError:
        return None
    with con:
        con.send(pedido)
        return con.recv()


def aquecer_em_processo():
    """Garante a IA sempre ligada: se o servidor não estiver rodando, liga ele (e ele continua depois do app fechar)."""
    try:
        if _servidor("ping") == "pong":
            return
        import subprocess, sys
        pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        subprocess.Popen([pythonw if os.path.exists(pythonw) else sys.executable, str(PASTA_APP / "lama_servidor.py")],
                         cwd=str(PASTA_APP), creationflags=0x00000008 | 0x00000200)  # DETACHED + NEW_GROUP
    except Exception:
        logging.getLogger(__name__).exception("Não deu para ligar a IA do Remover")


def apagar_em_processo(imagem, mascara, progresso=None):
    """Igual a `apagar`, mas rodando no outro processo; o andamento vai subindo pelo tempo."""
    import threading, time
    import concurrent.futures
    futuro = concurrent.futures.ThreadPoolExecutor(1).submit(_servidor, (imagem, mascara))
    progresso = progresso or (lambda _f: None)
    t0 = time.time()
    while not futuro.done():
        progresso(min(0.05 + 0.9 * (1 - math.exp(-(time.time() - t0) / 4)), 0.95))
        time.sleep(0.25)
    progresso(1.0)
    resposta = futuro.result()
    if resposta is None:  # servidor desligado: faz aqui mesmo, num processo à parte
        return _pool().submit(apagar, imagem, mascara).result()
    if resposta[0] == "erro":
        raise RuntimeError(resposta[1])
    return resposta[1]
