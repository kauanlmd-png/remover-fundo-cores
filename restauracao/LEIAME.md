# Restauração de fotos — o que foi feito (06/11/2026)

## Onde fica no app
Botão direito na imagem:
- **Restaurar Fotografia…** — janela com modo (Fiel / Equilibrada / Intensa), intensidade, rostos (liga/desliga + força),
  resolução (original / 2x / 4x), tom de foto P&B (sépia / neutro / original), prévia **antes/depois**, **zoom 100%**
  (arrasta para andar), **Aplicar** (Ctrl+Z desfaz) e **Salvar cópia restaurada** (nunca por cima do original).
- **Restauração (uma etapa)** — Remover Manchas, Remover Mofo, Remover Riscos, Melhorar Qualidade,
  Aumentar Resolução 2x / 4x, Restaurar Rostos.
- **Melhorar foto** — HD para fotos, Melhorar rostos, Apagar objeto (LaMa; manual, fora da restauração automática).

## Módulos (`restauracao/`)
| Módulo | Faz | Técnica |
|---|---|---|
| analise.py | decide o que ligar | P&B/sépia, amarelado, ruído, nitidez, contraste, exposição |
| danos.py | manchas de cor, mofo, pontos e riscos | correção de cor + regressão da luz que a mancha puxou; mofo: luz volta à da vizinhança; pontos/riscos: `cv2.inpaint` (Telea) só em áreas pequenas — danos grandes não são preenchidos e geram aviso |
| cor.py | tons e cor | nivelar iluminação, curva com ombro nos claros (não estoura pele), CLAHE fraco; sépia só tinge o cinza (não coloriza); foto colorida: balanço de branco, contraste, saturação |
| nitidez.py | ruído, textura do papel, nitidez | Non-Local Means; **notch no espectro (FFT)** para listras/textura de papel; máscara de nitidez com limite (sem halo) |
| ampliar.py | 2x e 4x | Real-ESRGAN x2 e General x4v3, em blocos; `fidelidade` mistura com a ampliação comum |
| rostos.py | rostos opcionais | YuNet acha; GFPGAN 1.4 refaz; **modo fiel**: do GFPGAN entra só o detalhe fino, formato/olhos/nariz/boca/expressão ficam os da foto; confere semelhança e baixa a força se mudar demais |
| qualidade.py | conferência | proporção, mudança de cor, halos, rostos alterados |
| pipeline.py | 3 modos + etapas avulsas | só roda o que a foto precisa; amplia **depois** de limpar |
| ~~microsoft.py~~ (REMOVIDO em 06/11/2026, junto com o redesenho Stable Diffusion e o botão "Reparar foto": lento na GTX 1650, mudava rostos e não limpava como o ChatGPT) | riscos e desgaste (Bringing Old Photos) | ambiente isolado `bop/.venv` (PyTorch 2.x CPU, Python 3.12), por subprocesso; só a **Etapa 1** (detecção de riscos + restauração geral, modo HR); etapas de rosto da Microsoft não usadas (redesenham o rosto). Foto reduzida a 1000 px no lado maior (a atenção non-local pedia 48 GB na foto cheia) e volta ao tamanho original. Menu: Restauração (uma etapa) → IA Microsoft. Teste: foto das crianças, 59 s |

## Testado (foto das duas crianças, 1101×1600, CPU)
- Fiel: 2 s. Equilibrada/Intensa com 2x e rostos: ~60 s.
- Manchas laranja/azul das roupas: removidas. Listras do papel: removidas. Rostos: continuam os mesmos.
- Limite honesto: a pele da foto original é manchada; o resultado não fica liso como uma recriação por IA generativa
  (ChatGPT etc.), porque aqui nada é redesenhado.

## Não feito
- **GPU**: há uma GTX 1650, mas os modelos rodam no processador (onnxruntime CPU). Usar a placa exigiria
  instalar onnxruntime-gpu/DirectML.
- **Desativar restauração por rosto individualmente** existe no código (`quais=`), ainda sem controle na janela.

## Licenças (conferir antes de uso comercial)
| Componente | Licença do código | Pesos / observação |
|---|---|---|
| OpenCV | Apache-2.0 | — |
| YuNet (detector de rosto, opencv_zoo) | MIT | ok |
| Real-ESRGAN | BSD-3-Clause | pesos oficiais BSD; o x2 em ONNX veio do facefusion-assets (conversão de terceiros; conferir) |
| GFPGAN | Apache-2.0 com partes de terceiros (StyleGAN2 etc.) | o GitHub não identifica a licença automaticamente: **conferir antes de uso comercial** |
| LaMa | Apache-2.0 | só no "Apagar objeto" manual |
| Bringing Old Photos | MIT | pesos do release v1.0 do próprio repositório; dlib (Boost) e landmarks do dlib instalados mas não usados |
