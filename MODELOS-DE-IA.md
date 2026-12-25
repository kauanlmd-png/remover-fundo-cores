# Modelos de IA do RemoverFundoCores

Anotado em 25/12/2026. Para que serve cada um foi conferido no código do app.
"SHA256" são os 16 primeiros caracteres do hash, para conferir se o arquivo baixado é o mesmo.

| Modelo | Para que serve no app | Onde é usado | Arquivo | MB | SHA256 |
| --- | --- | --- | --- | --- | --- |
| U2Net | Tirar o fundo, modo rápido | ia_trabalhador.py | modelo/models/u2net/u2net.onnx | 168 | 8D10D2F3BB75AE3B |
| BiRefNet general lite | Tirar o fundo, modo preciso | ia_trabalhador.py | modelo/models/birefnet-general-lite/birefnet-general-lite.onnx | 214 | 5600024376F572A5 |
| SAM ViT-B (encoder) | Isolar um objeto da imagem | ia_trabalhador.py | modelo/models/sam/sam_vit_b_01ec64.encoder.onnx | 343 | 62A29C39EBC8AE4D |
| SAM ViT-B (decoder) | Par do encoder acima | ia_trabalhador.py | modelo/models/sam/sam_vit_b_01ec64.decoder.onnx | 16 | 9820A48A2D002AEA |
| LaMa | Apagar uma área e preencher o buraco | fotos.py, lama_servidor.py | modelos/lama_fp32.onnx | 198 | 1FAEF5301D78DB7D |
| Real-ESRGAN x2 | Dobrar o tamanho de fotos | fotos.py | modelos/real_esrgan_x2.onnx | 66 | 5BE2D62AB3B03579 |
| Real-ESRGAN anime 4B32F | "Deixar em HD" desenhos (4x) | hd.py | modelos/RealESRGAN_x4plus_anime_4B32F.onnx | 5 | 2208C7AE8DB79333 |
| Real-ESRGAN general x4v3 (Qualcomm) | Restaurar foto antiga | restaurar.py | modelos/real_esrgan_general_x4v3.onnx + .data | 5 | 09E6B675A0A18A97 / 512D0EC9940C2E9D |
| GFPGAN 1.4 | Refazer e melhorar rostos | fotos.py | modelos/gfpgan_1.4.onnx | 325 | ACCC4757B26BDB89 |
| YuNet 2023mar | Achar os rostos para o GFPGAN | fotos.py | modelos/face_detection_yunet_2023mar.onnx | 0,2 | 8F2383E4DD3CFBB4 |

## Não precisa guardar

- `modelos/lama_fp32.onnx.otimizado.ort.onnx` (197 MB): o app cria de novo sozinho na primeira vez.
- `modelo/models/models/u2net/u2net.onnx` e `modelos/models/u2net/u2net.onnx` (168 MB cada): cópias idênticas do U2Net.

## Onde baixar de novo

Links tirados do código da biblioteca rembg instalada no app (download não testado):

- U2Net: https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net.onnx
- BiRefNet lite: https://github.com/danielgatis/rembg/releases/download/v0.0.0/BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx (renomear para birefnet-general-lite.onnx)
- SAM encoder: https://github.com/danielgatis/rembg/releases/download/v0.0.0/sam_vit_b_01ec64.encoder.onnx
- SAM decoder: https://github.com/danielgatis/rembg/releases/download/v0.0.0/sam_vit_b_01ec64.decoder.onnx

Origem ainda não confirmada (não apagar sem ter cópia): LaMa, os três Real-ESRGAN, GFPGAN e YuNet.
