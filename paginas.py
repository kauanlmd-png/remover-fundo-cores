"""Páginas e imagens soltas nelas: posição, tamanho, giro e a montagem para tela e arquivo."""
import math

from PIL import Image, ImageChops, ImageFilter, ImageOps

import cores

TAMANHOS = [
    ("Quadrado (1080 × 1080)", 1080, 1080),
    ("Paisagem (1920 × 1080)", 1920, 1080),
    ("Slide 16:9 (1920 × 1080)", 1920, 1080),
    ("Slide 4:3 (1024 × 768)", 1024, 768),
    ("Story (1080 × 1920)", 1080, 1920),
    ("A4 em pé (1240 × 1754)", 1240, 1754),
    ("A4 deitado (1754 × 1240)", 1754, 1240),
]
MENOR_LADO = 8
# Fundo da página: None é branco, uma cor "#rrggbb", TRANSPARENTE ou uma imagem que cobre a página toda
TRANSPARENTE = "transparente"
CORES_FUNDO = [
    ("Branco", "#ffffff"), ("Preto", "#000000"), ("Cinza", "#808080"), ("Vermelho", "#e53935"), ("Laranja", "#fb8c00"),
    ("Amarelo", "#fdd835"), ("Verde", "#43a047"), ("Azul", "#1e88e5"), ("Roxo", "#8e24aa"), ("Rosa", "#ec407a"),
]
_fundos_prontos = {}


def nova_pagina(fundo=None, foto=False):
    """`foto`: página foto, onde o Ctrl+V cola a imagem inteira, sem tirar o fundo."""
    return {"elementos": [], "mini": None, "fundo": fundo, "foto": foto}


def xadrez(tamanho, lado=12):
    """O quadriculado que mostra onde a página está transparente."""
    w, h = max(math.ceil(tamanho[0] / lado), 1), max(math.ceil(tamanho[1] / lado), 1)
    pequeno = Image.new("L", (w, h))
    pequeno.putdata([236 if (x + y) % 2 else 204 for y in range(h) for x in range(w)])
    return pequeno.resize((w * lado, h * lado), Image.Resampling.NEAREST).crop((0, 0) + tuple(tamanho)).convert("RGBA")


def fundo_da_pagina(pagina, tamanho, tela):
    """O fundo em RGBA; na tela o transparente vira xadrez, no arquivo fica transparente de verdade."""
    fundo = pagina.get("fundo")
    if fundo is None:
        return Image.new("RGBA", tamanho, "white")
    if fundo == TRANSPARENTE:
        return xadrez(tamanho) if tela else Image.new("RGBA", tamanho, (0, 0, 0, 0))
    if isinstance(fundo, str):
        return Image.new("RGBA", tamanho, fundo)
    # A imagem cobre a página sem deformar, cortando as sobras; guardada para não refazer a cada quadro
    chave = (id(fundo), tuple(tamanho))
    if chave not in _fundos_prontos:
        if len(_fundos_prontos) > 8:
            _fundos_prontos.clear()
        _fundos_prontos[chave] = (fundo, ImageOps.fit(fundo.convert("RGBA"), tamanho, Image.Resampling.LANCZOS))
    return _fundos_prontos[chave][1].copy()


def transparente(pagina):
    return pagina.get("fundo") == TRANSPARENTE


def novo_elemento(recorte, interior, largura, altura, preencher, cheio=None, origem=None):
    """Imagem centralizada, reduzida só se não couber na página."""
    escala = min(1.0, 0.8 * largura / recorte.width, 0.8 * altura / recorte.height)
    elemento = {
        "recorte": recorte, "cheio": cheio, "origem": origem, "preciso": False, "interior": interior, "ajustes": [], "imagem": None,
        "x": largura / 2, "y": altura / 2, "escala": escala, "angulo": 0.0, "_cache": None,
    }
    montar(elemento, preencher)
    return elemento


def montar(elemento, preencher):
    """Recorte, depois interior, depois cada ajuste de cor confirmado, nessa ordem."""
    if elemento.get("texto"):
        montar_texto(elemento)
        return
    if elemento["interior"]:
        if elemento.get("cheio") is None:
            elemento["cheio"] = preencher(elemento["recorte"])
        imagem = elemento["cheio"]
    else:
        imagem = elemento["recorte"]
    for ajuste in elemento["ajustes"]:
        imagem = cores.aplicar_imagem(imagem, ajuste)
    elemento["imagem"] = imagem
    elemento["_cache"] = None


def montar_texto(elemento):
    """Texto editável: a imagem é refeita dos parâmetros, então projeto/PNG/PDF ficam fiéis."""
    import texto

    elemento["texto"] = texto.normalizar_params(elemento["texto"])
    imagem = texto.desenhar_caixa(**elemento["texto"])
    elemento.update(recorte=imagem, cheio=None, origem=imagem, preciso=True, interior=False, imagem=imagem, _cache=None)


def transformada(imagem, escala, angulo, final=False):
    tamanho = (max(round(imagem.width * escala), 1), max(round(imagem.height * escala), 1))
    saida = imagem
    if tamanho != imagem.size:
        filtro = Image.Resampling.LANCZOS if final else Image.Resampling.BICUBIC
        saida = imagem.resize(tamanho, filtro, reducing_gap=None if final else 2.0)
    if angulo % 360:
        # Pré-multiplicado, para a cor do fundo removido não vazar nas bordas giradas
        saida = saida.convert("RGBa").rotate(-angulo, Image.Resampling.BICUBIC, expand=True).convert("RGBA")
    return saida


def _desenhada(elemento, fator):
    chave = (id(elemento["imagem"]), round(elemento["escala"] * fator, 5), elemento["angulo"])
    guardada = elemento.get("_cache")
    if guardada and guardada[0] == chave:
        return guardada[1]
    imagem = transformada(elemento["imagem"], elemento["escala"] * fator, elemento["angulo"])
    elemento["_cache"] = (chave, imagem)
    return imagem


def desenhar_pagina(pagina, largura, altura, fator, previa=None):
    """Monta a página para a tela; `previa` é (elemento, ajuste) para a janela de cores."""
    tamanho = (max(round(largura * fator), 1), max(round(altura * fator), 1))
    base = fundo_da_pagina(pagina, tamanho, tela=True).convert("RGB")
    for elemento in pagina["elementos"]:
        imagem = _desenhada(elemento, fator)
        if previa and previa[0] is elemento:
            imagem = cores.aplicar_imagem(imagem, previa[1])
        x = round(elemento["x"] * fator - imagem.width / 2)
        y = round(elemento["y"] * fator - imagem.height / 2)
        base.paste(imagem, (x, y), imagem)
    return base


def desenhar_camada(elementos, largura, altura, fator):
    """Os elementos sobre um fundo transparente, para ficarem por cima de quem está sendo movido."""
    tamanho = (max(round(largura * fator), 1), max(round(altura * fator), 1))
    base = Image.new("RGBA", tamanho, (0, 0, 0, 0))
    for elemento in elementos:
        imagem = _desenhada(elemento, fator)
        x = round(elemento["x"] * fator - imagem.width / 2)
        y = round(elemento["y"] * fator - imagem.height / 2)
        caixa = (max(-x, 0), max(-y, 0), min(tamanho[0] - x, imagem.width), min(tamanho[1] - y, imagem.height))
        if caixa[0] < caixa[2] and caixa[1] < caixa[3]:
            base.alpha_composite(imagem.crop(caixa), (max(x, 0), max(y, 0)))
    return base


def exportar_pagina(pagina, largura, altura, aceita_transparente=True):
    """A página em tamanho real, com a melhor qualidade; o PDF não aceita transparente e recebe branco."""
    base = fundo_da_pagina(pagina, (largura, altura), tela=False)
    for elemento in pagina["elementos"]:
        imagem = transformada(elemento["imagem"], elemento["escala"], elemento["angulo"], final=True)
        x, y = round(elemento["x"] - imagem.width / 2), round(elemento["y"] - imagem.height / 2)
        caixa = (max(-x, 0), max(-y, 0), min(largura - x, imagem.width), min(altura - y, imagem.height))
        if caixa[0] < caixa[2] and caixa[1] < caixa[3]:
            base.alpha_composite(imagem.crop(caixa), (max(x, 0), max(y, 0)))
    if transparente(pagina) and aceita_transparente:
        return base
    branco = Image.new("RGBA", base.size, "white")
    branco.alpha_composite(base)
    return branco.convert("RGB")


def exportar_elemento(elemento):
    """A imagem sozinha, com fundo transparente, na resolução original e com o giro aplicado."""
    return transformada(elemento["imagem"], 1.0, elemento["angulo"], final=True)


def rapida(prova, escala_relativa, angulo):
    """Versão leve para enquanto o mouse se move; a final é refeita ao soltar."""
    tamanho = (max(round(prova.width * escala_relativa), 1), max(round(prova.height * escala_relativa), 1))
    saida = prova if tamanho == prova.size else prova.resize(tamanho, Image.Resampling.BILINEAR)
    if angulo % 360:
        saida = saida.rotate(-angulo, Image.Resampling.BILINEAR, expand=True)
    return saida


def cantos(elemento):
    """Os quatro cantos na página, a partir do superior esquerdo, em sentido horário."""
    w, h = elemento["imagem"].size
    return [ponto_local(elemento, dx, dy) for dx, dy in ((-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2))]


def ponto_local(elemento, dx, dy):
    a = math.radians(elemento["angulo"])
    c, s, e = math.cos(a), math.sin(a), elemento["escala"]
    return elemento["x"] + dx * e * c - dy * e * s, elemento["y"] + dx * e * s + dy * e * c


def dentro(elemento, x, y, so_caixa=False):
    """Se o ponto cai na imagem; a parte transparente não conta, a não ser na caixa de seleção."""
    a = math.radians(elemento["angulo"])
    c, s, e = math.cos(a), math.sin(a), elemento["escala"]
    dx, dy = x - elemento["x"], y - elemento["y"]
    imagem = elemento["imagem"]
    u = (dx * c + dy * s) / e + imagem.width / 2
    v = (-dx * s + dy * c) / e + imagem.height / 2
    if not (0 <= u < imagem.width and 0 <= v < imagem.height):
        return False
    # Caixa de texto: clicar no espaço em branco dentro do retângulo também seleciona, como no Canva
    return so_caixa or elemento.get("texto") is not None or imagem.getpixel((int(u), int(v)))[3] >= 20


def para_local(elemento, x, y):
    """Um ponto da página, em pixels da imagem do elemento."""
    a = math.radians(elemento["angulo"])
    c, s, e = math.cos(a), math.sin(a), elemento["escala"]
    dx, dy = x - elemento["x"], y - elemento["y"]
    return (dx * c + dy * s) / e + elemento["imagem"].width / 2, (-dx * s + dy * c) / e + elemento["imagem"].height / 2


def separar(elemento, mascara, preencher):
    """Tira do elemento a parte marcada e devolve ela como peça solta, no mesmo lugar da página."""
    suave = mascara.filter(ImageFilter.GaussianBlur(0.8))
    imagem = elemento["imagem"]
    alfa = imagem.getchannel("A")
    alfa_peca = ImageChops.multiply(alfa, suave)
    caixa = alfa_peca.point(lambda v: 255 if v >= 8 else 0).getbbox()
    if caixa is None:
        return None
    peca = imagem.copy()
    peca.putalpha(alfa_peca)
    peca = peca.crop(caixa)
    resto = imagem.copy()
    # O resto passa um pouco por baixo da peça, para não abrir um fio claro entre as duas;
    # a borda de fora conta como marcada, senão sobraria um risco solto em volta do item
    fora = alfa.point(lambda v: 0 if v >= 250 else 255)
    por_baixo = ImageChops.lighter(suave, fora).filter(ImageFilter.MinFilter(5))
    resto.putalpha(ImageChops.multiply(alfa, ImageChops.invert(por_baixo)).point(lambda v: v if v >= 8 else 0))
    x, y = ponto_local(elemento, (caixa[0] + caixa[2]) / 2 - imagem.width / 2, (caixa[1] + caixa[3]) / 2 - imagem.height / 2)
    nova = {
        "recorte": peca, "cheio": None, "origem": None, "preciso": True, "interior": False, "ajustes": [], "imagem": peca,
        "x": x, "y": y, "escala": elemento["escala"], "angulo": elemento["angulo"], "_cache": None,
    }
    # O que sobrou fica como está na tela, já com as cores: um refino atrasado não pode desfazer o corte
    elemento.update(recorte=resto, cheio=None, origem=None, preciso=True, interior=False, ajustes=[], imagem=resto, _cache=None)
    return nova


def copiar_elementos(pagina):
    return [copiar_elemento(e) for e in pagina["elementos"]]


def copiar_elemento(elemento):
    """Cópia rasa, mas os parâmetros do texto (mudados no lugar ao esticar) ganham dicionário próprio."""
    copia = dict(elemento)
    if copia.get("texto") is not None:
        copia["texto"] = dict(copia["texto"])
    return copia


def foto_do_documento(paginas):
    return [{"elementos": copiar_elementos(p), "mini": None, "fundo": p.get("fundo"), "foto": p.get("foto", False)} for p in paginas]


def so_elementos(pagina, elementos=None):
    """Cópia leve da página, com o mesmo fundo, para desenhar ou exportar à parte."""
    return {"elementos": copiar_elementos(pagina) if elementos is None else elementos, "fundo": pagina.get("fundo")}
