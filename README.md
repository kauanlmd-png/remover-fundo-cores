# Remover Fundo e Cores

Editor de imagens para Windows (apelido: "Photoshop"). Feito em Python/Tkinter, com as IAs rodando no próprio PC.

## O que ele faz

- Tira o fundo da imagem (modo rápido e modo preciso)
- Isola um objeto com um clique, pela IA ou pela cor
- Apaga objetos: pinta por cima e a IA preenche o buraco
- Muda cores (Matiz/saturação), balde de tinta e conta-gotas
- Deixa em HD desenhos e fotos
- Laço livre e retangular, borracha e espelhar
- Texto com fontes, no estilo Canva
- Contorno, brilho e texturas (cristal, ouro, prata, gelo, galáxia, holográfico, glitter, mármore)
- Recorte de tela pelo Print Screen, com o app na frente
- Várias páginas, projetos salvos, e exporta em PNG ou PDF

## Instalar do zero

1. Instale o [Python 3.12](https://www.python.org/downloads/) marcando "Add python.exe to PATH".
2. Baixe este projeto (Code > Download ZIP) e extraia em `C:\RemoverFundoCores`.
3. Coloque os modelos de IA nas pastas `modelo` e `modelos` (próxima seção).
4. Rode `instalar.bat`. Ele cria o `.venv`, instala o `requirements.txt` e põe o atalho "Photoshop" na Área de Trabalho.
5. Abra pelo atalho.

## Modelos de IA (não estão aqui)

São grandes demais para o GitHub. O [MODELOS-DE-IA.md](MODELOS-DE-IA.md) diz para que serve cada um, o caminho exato, o tamanho e o começo do SHA256 para conferir.

- **Com link de download no arquivo:** U2Net, BiRefNet lite e SAM.
- **Sem link confirmado (guarde uma cópia):** LaMa, os três Real-ESRGAN, GFPGAN e YuNet.

Sem um modelo, a função que depende dele não funciona.

## Mapa do código

| Arquivo | Função |
| --- | --- |
| `remover_fundo_cores.py` | Programa principal: janela, ferramentas, atalhos, salvar |
| `ia_trabalhador.py` | IAs de tirar o fundo e isolar, num processo separado para não travar a tela |
| `ia_local.py` | Abre os modelos na placa de vídeo (DirectML) ou no processador |
| `lama_servidor.py` | Mantém a IA de apagar objetos carregada |
| `fotos.py`, `hd.py` | Apagar objetos, HD de fotos, rostos, HD de desenhos |
| `restaurar.py`, `restauracao/`, `janela_restauracao.py` | Restaurar foto antiga (o botão está escondido no app) |
| `cores.py`, `janela_cores.py` | Matiz/saturação: a conta e a janela |
| `selecao_cor.py`, `encaixe.py`, `recorte_tela.py` | Marcar pela cor, encaixar recorte, recorte de tela |
| `texto.py`, `editor_texto.py`, `barra_texto.py` | Texto |
| `contorno.py`, `efeitos.py`, `cristal.py`, `textura.py`, `texturas.py` | Efeitos |
| `paginas.py`, `projetos.py`, `continue_criando.py` | Páginas e projetos |
| `tema.py`, `icones.py` | Visual |

## Decisões para manter ao refazer

- IA pesada roda em outro processo; a janela nunca pode travar.
- Tudo local: nenhuma imagem é enviada para a internet.
- O LaMa não roda na placa de vídeo pelo DirectML; fica no processador.
- O HD processa a imagem em pedaços, para caber na memória.
- O app abre uma janela só por vez.

## Histórico

- **25/12/2026:** primeira versão no GitHub.
- **25/12/2026:** removido o Visualizador 3D (`visualizador_3d.py`, `visualizador_3d/`, `modelos_3d/`, o botão no rodapé e o `pywebview`). O app foi aberto depois disso e iniciou sem erro.

Ficam fora do repositório, pelo `.gitignore`: `.venv`, modelos de IA, `projetos`, `versoes-anteriores` e logs.

## Créditos

A Matiz/saturação é um porte do [PhotoCraft](https://github.com/storytold/photocraft) 0.12.0 (MIT/Apache-2.0).
