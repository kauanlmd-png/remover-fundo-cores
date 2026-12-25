"""As IAs de remover fundo, num processo à parte, para nunca atrapalhar a tela.

A rápida responde em meio segundo; a precisa roda ao lado, sem segurar a rápida.
"""
import ctypes
import os
import queue
import sys
import threading
import time

ABAIXO_DO_NORMAL = 0x00004000
RAPIDA, PRECISA = "u2net", "birefnet-general-lite"
_TRAVA_DE_ABERTURA = threading.Lock()


def _sessao(nome):
    """Abre o modelo sem a reserva de memória do ONNX, que prenderia 7 GB mesmo com a IA parada."""
    import onnxruntime as ort
    from rembg import new_session

    original = ort.InferenceSession

    def sem_reserva(caminho, sess_options=None, **outros):
        sess_options.enable_cpu_mem_arena = False
        sess_options.enable_mem_pattern = False
        return original(caminho, sess_options=sess_options, **outros)

    with _TRAVA_DE_ABERTURA:
        ort.InferenceSession = sem_reserva
        try:
            return new_session(nome, providers=["CPUExecutionProvider"])
        finally:
            ort.InferenceSession = original


def _responder(conexao, trava, mensagem):
    with trava:
        conexao.send(mensagem)


def _recortar(pedido, sessao, conexao, trava, modo):
    identificador, tamanho, pixels = pedido
    try:
        from PIL import Image
        from rembg import remove
        import numpy as np

        inicio = time.perf_counter()
        imagem = Image.frombytes("RGBA", tamanho, pixels)
        alfa = np.array(remove(imagem, session=sessao).getchannel("A"))
        if modo == "rapido":
            # A rápida trabalha em 320 × 320: firmar a borda tira o halo que sobra ao ampliar
            alfa = np.clip((alfa.astype(np.float32) - 70.0) / 165.0 * 255.0, 0, 255).astype(np.uint8)
        _responder(conexao, trava, ("feito", (identificador, modo, alfa.tobytes(), time.perf_counter() - inicio)))
    except Exception as erro:
        _responder(conexao, trava, ("falhou", (identificador, modo, str(erro))))


def _cuidar_da_precisa(fila, conexao, trava):
    try:
        sessao = _sessao(PRECISA)
    except Exception as erro:
        _responder(conexao, trava, ("falhou", (None, "preciso", f"Não consegui carregar a IA precisa: {erro}")))
        return
    while True:
        _recortar(fila.get(), sessao, conexao, trava, "preciso")


class Isolador:
    """A IA de clique: analisa a imagem uma vez, depois cada clique responde em 0,1 s."""

    ENTRADA = (684, 1024)

    def __init__(self):
        self.sessao = None
        self.base = None
        self.matriz = None
        self.tamanho = None

    def analisar(self, tamanho, pixels):
        from PIL import Image
        import numpy as np
        from rembg.sessions.sam import warp_affine

        if self.sessao is None:
            self.sessao = _sessao("sam")
        a = np.array(Image.frombytes("RGB", tamanho, pixels))
        escala = min(self.ENTRADA[1] / a.shape[1], self.ENTRADA[0] / a.shape[0])
        self.matriz = np.array([[escala, 0, 0], [0, escala, 0], [0, 0, 1]])
        pronta = warp_affine(a, self.matriz[:2], (self.ENTRADA[0], self.ENTRADA[1]))
        entrada = self.sessao.encoder.get_inputs()[0].name
        self.base = self.sessao.encoder.run(None, {entrada: pronta.astype(np.float32)})[0]
        self.tamanho = a.shape[:2]

    def mascara(self, positivos, negativos):
        import numpy as np
        from rembg.sessions.sam import apply_coords, transform_masks
        from scipy.ndimage import label

        pontos = np.array(list(positivos) + list(negativos), dtype=np.float64)
        rotulos = np.array([1] * len(positivos) + [0] * len(negativos))
        c = np.concatenate([pontos, np.array([[0.0, 0.0]])], axis=0)[None, :, :]
        r = np.concatenate([rotulos, np.array([-1])], axis=0)[None, :].astype(np.float32)
        c = apply_coords(c, self.ENTRADA, 1024).astype(np.float32)
        c = np.concatenate([c, np.ones((1, c.shape[1], 1), dtype=np.float32)], axis=2)
        c = np.matmul(c, self.matriz.T)[:, :, :2].astype(np.float32)
        saidas, notas, _ = self.sessao.decoder.run(None, {
            "image_embeddings": self.base, "point_coords": c, "point_labels": r,
            "mask_input": np.zeros((1, 1, 256, 256), dtype=np.float32), "has_mask_input": np.zeros(1, dtype=np.float32),
            "orig_im_size": np.array(self.ENTRADA, dtype=np.float32),
        })
        todas = transform_masks(saidas, self.tamanho, np.linalg.inv(self.matriz))[0] > 0
        # A SAM devolve opções (pedaço, parte, objeto inteiro). Antes juntava todas, e o "objeto inteiro"
        # engolia o que estava encostado (a mão vinha com a cauda do tucano). Com vários cliques vale a 1ª
        # (feita para vários pontos); com um clique só, a de melhor nota entre as outras.
        if len(todas) == 1:
            m = todas[0]
        elif len(positivos) + len(negativos) > 1:
            m = todas[0]
        else:
            n = np.asarray(notas).reshape(-1)
            m = todas[1 + int(np.argmax(n[1:]))] if len(n) == len(todas) else todas[0]
        # Só fica o pedaço que recebeu clique: some o ciscos soltos em volta
        partes, quantas = label(m)
        if quantas > 1:
            altura, largura = m.shape
            manter = {partes[min(int(y), altura - 1), min(int(x), largura - 1)] for x, y in positivos} - {0}
            if not manter:
                manter = {int(np.argmax(np.bincount(partes.ravel())[1:])) + 1}
            m = np.isin(partes, list(manter))
        return (m * 255).astype(np.uint8)


def _cuidar_do_isolador(fila, conexao, trava):
    isolador = Isolador()
    # Objeto à parte: completar um recorte não pode apagar a análise de quem está isolando
    completador = Isolador()
    while True:
        tipo, identificador, dados = fila.get()
        try:
            if tipo == "completar":
                import numpy as np

                import selecao_cor

                inicio = time.perf_counter()
                tamanho, pixels, pontos, alfa = dados
                if isolador.sessao is None:
                    isolador.sessao = _sessao("sam")
                completador.sessao = isolador.sessao
                completador.analisar(tamanho, pixels)
                base = np.frombuffer(alfa, dtype=np.uint8).reshape(tamanho[1], tamanho[0])
                pronto = selecao_cor.juntar_objeto(base, completador.mascara(pontos, []) > 0)
                completador.base = None
                _responder(conexao, trava, ("feito", (identificador, "completo", pronto.tobytes(), time.perf_counter() - inicio)))
            elif tipo == "analisar":
                isolador.analisar(*dados)
                _responder(conexao, trava, ("analisado", identificador))
            else:
                # Se clicou de novo enquanto calculava, só o último pedido importa
                while not fila.empty() and fila.queue[0][0] == "pontos":
                    _, identificador, dados = fila.get()
                _responder(conexao, trava, ("mascara", (identificador, isolador.mascara(*dados).tobytes())))
        except Exception as erro:
            _responder(conexao, trava, ("falhou", (None, "isolar", str(erro))))


def principal(conexao, pasta_modelo):
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    # Quando a tela precisa do processador, ela passa na frente
    kernel32 = ctypes.windll.kernel32
    kernel32.GetCurrentProcess.restype = ctypes.c_void_p
    kernel32.SetPriorityClass.argtypes = (ctypes.c_void_p, ctypes.c_uint)
    kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), ABAIXO_DO_NORMAL)
    os.environ["U2NET_HOME"] = pasta_modelo
    trava = threading.Lock()
    try:
        from PIL import Image
        from rembg import remove

        rapida = _sessao(RAPIDA)
        remove(Image.new("RGB", (64, 64)), session=rapida)
        _responder(conexao, trava, ("pronto", None))
    except Exception as erro:
        _responder(conexao, trava, ("erro", f"Não consegui carregar a IA: {erro}"))
        return
    def manter_quente():
        # A cada 90 s um recorte minúsculo (~0,05 s de processador): o Windows não tira a IA da memória
        # quando o app fica parado, e a próxima colagem não demora 10+ s para "acordar"
        while True:
            time.sleep(90)
            try:
                remove(Image.new("RGB", (64, 64)), session=rapida)
            except Exception:
                pass

    threading.Thread(target=manter_quente, daemon=True).start()
    fila_precisa = queue.Queue()
    threading.Thread(target=_cuidar_da_precisa, args=(fila_precisa, conexao, trava), daemon=True).start()
    fila_isolar = queue.Queue()
    threading.Thread(target=_cuidar_do_isolador, args=(fila_isolar, conexao, trava), daemon=True).start()
    while True:
        try:
            pedido = conexao.recv()
        except EOFError:
            return
        if pedido is None:
            return
        modo, resto = pedido
        if modo == "preciso":
            fila_precisa.put(resto)
        elif modo in ("analisar", "pontos", "completar"):
            fila_isolar.put((modo, *resto))
        else:
            _recortar(resto, rapida, conexao, trava, "rapido")
