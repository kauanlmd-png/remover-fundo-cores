"""Abre um modelo ONNX na placa de vídeo (DirectML) quando ela roda o modelo; senão, no processador.

Na GTX 1650 os modelos de HD ficam ~10x mais rápidos. O LaMa (FFT) não roda na placa e fica no processador.
"""
import logging

import numpy as np


def sessao(caminho):
    import onnxruntime as ort

    caminho = str(caminho)
    if "DmlExecutionProvider" in ort.get_available_providers() and "lama" not in caminho.lower():
        try:
            opcoes = ort.SessionOptions()
            opcoes.enable_mem_pattern = False
            opcoes.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
            s = ort.InferenceSession(caminho, opcoes, providers=["DmlExecutionProvider", "CPUExecutionProvider"])
            # Teste rápido: se alguma operação não roda na placa, fica no processador
            s.run(None, {i.name: np.zeros([d if isinstance(d, int) else 64 for d in i.shape], np.float32) for i in s.get_inputs()})
            return s
        except Exception:
            logging.getLogger(__name__).warning("Placa de vídeo não rodou %s; usando o processador", caminho)
    return ort.InferenceSession(caminho, providers=["CPUExecutionProvider"])
