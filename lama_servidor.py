"""Deixa a IA da Ferramenta Remover (LaMa) sempre carregada, num processo à parte que liga com o Windows.

O app manda (imagem, máscara) por uma conexão local e recebe a imagem pronta; assim a primeira apagada já é rápida.
"""
import sys
import threading
from multiprocessing.connection import Listener

sys.path.insert(0, __import__("os").path.dirname(__file__))
import fotos  # noqa: E402

ENDERECO, CHAVE = ("127.0.0.1", 47613), b"remover-fundo-lama"


def atender(con):
    with con:
        try:
            pedido = con.recv()
            if pedido == "ping":
                con.send("pong")
                return
            imagem, mascara = pedido
            con.send(("ok", fotos.apagar(imagem, mascara)))
        except Exception as erro:
            try:
                con.send(("erro", repr(erro)))
            except Exception:
                pass


def principal():
    try:
        servidor = Listener(ENDERECO, authkey=CHAVE)
    except OSError:
        return  # já tem um rodando
    fotos._ia("lama_fp32.onnx")
    trava = threading.Lock()
    while True:
        con = servidor.accept()
        threading.Thread(target=lambda c=con: (trava.acquire(), atender(c), trava.release()), daemon=True).start()


if __name__ == "__main__":
    principal()
