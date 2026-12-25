"""Texto com fontes, como no Canva: janela com a lista das fontes instaladas (cada nome escrito na própria
fonte), tamanho, cor, negrito, contorno e prévia. O texto vira uma imagem PNG transparente."""
import math
import re
from functools import lru_cache
import tkinter as tk
import winreg
from pathlib import Path
from tkinter import colorchooser
from tkinter import font as tkfont

from PIL import Image, ImageDraw, ImageFont, ImageTk

import tema

FUNDO, PAINEL, TEXTO, APAGADO, DESTAQUE = tema.FUNDO, tema.PAINEL, tema.TEXTO, tema.APAGADO, tema.DESTAQUE
PASTAS = [Path(r"C:\Windows\Fonts"), Path.home() / r"AppData\Local\Microsoft\Windows\Fonts"]
PASTA_FONTE_LOCAL = Path(__file__).resolve().parent / "fontes"
FONTES_LOCAIS = {
    "Inter": {"normal": "Inter-Regular.ttf", "negrito": "Inter-SemiBold.ttf"},
    "Inter Medium": {"normal": "Inter-Medium.ttf"},
    "Inter SemiBold": {"normal": "Inter-SemiBold.ttf"},
    "JetBrains Mono": {"normal": "JetBrainsMono-Regular.ttf"},
}
ALINHAMENTOS = ("esquerda", "centro", "direita")
_fontes = None


def fontes():
    """{família: {"normal": arquivo, "negrito": arquivo}} a partir do registro do Windows (sistema e usuário)."""
    global _fontes
    if _fontes is not None:
        return _fontes
    achadas = {}
    for raiz in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        try:
            registro = winreg.OpenKey(raiz, r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts")
        except OSError:
            continue
        i = 0
        while True:
            try:
                nome, arquivo, _ = winreg.EnumValue(registro, i)
            except OSError:
                break
            i += 1
            if not str(arquivo).lower().endswith((".ttf", ".otf")):
                continue
            caminho = Path(arquivo)
            if not caminho.is_absolute():
                caminho = next((p / arquivo for p in PASTAS if (p / arquivo).exists()), None)
            if caminho is None:
                continue
            nome = re.sub(r"\s*\((TrueType|OpenType)\)\s*$", "", nome).split(" & ")[0].strip()
            negrito = bool(re.search(r"\bBold\b", nome)) and not re.search(r"Italic|Oblique", nome)
            italico = bool(re.search(r"Italic|Oblique", nome))
            # Mantém Regular e Bold como antes, e aproveita o Italic/Negrito-italico quando o Windows tem
            if re.search(r"Light|Thin|Black|Semi|Medium|Extra|Condensed|Narrow|Demi", nome) and not (negrito or italico):
                continue
            familia = re.sub(r"\s+(Bold|Italic|Oblique)$", "", re.sub(r"\s+Regular$", "", nome)).strip()
            chave = "negrito_italico" if negrito and italico else "italico" if italico else "negrito" if negrito else "normal"
            achadas.setdefault(familia, {})[chave] = str(caminho)
    for familia, arquivos in FONTES_LOCAIS.items():
        locais = {}
        for chave, nome in arquivos.items():
            caminho = PASTA_FONTE_LOCAL / nome
            if caminho.is_file():
                locais[chave] = str(caminho)
        if locais and "normal" in locais:
            achadas.setdefault(familia, {}).update(locais)
    _fontes = {f: v for f, v in sorted(achadas.items(), key=lambda x: x[0].lower()) if "normal" in v}
    return _fontes


@lru_cache(maxsize=64)
def _truetype(arquivo, tamanho):
    """Abrir a fonte do disco a cada tecla deixava a digitação lenta: guarda as já abertas."""
    return ImageFont.truetype(arquivo, tamanho)


def desenhar(texto, familia, tamanho, cor, negrito=False, contorno=0, cor_contorno="#000000"):
    """O texto como imagem RGBA transparente, do tamanho certinho dele (com o contorno)."""
    arquivos = fontes().get(familia) or next(iter(fontes().values()))
    arquivo = arquivos.get("negrito") if negrito and arquivos.get("negrito") else arquivos["normal"]
    fonte = _truetype(arquivo, max(int(tamanho), 4))
    texto = texto or " "
    borda = int(contorno)
    rascunho = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    x0, y0, x1, y1 = rascunho.multiline_textbbox((0, 0), texto, font=fonte, stroke_width=borda, align="center")
    margem = 4 + borda
    img = Image.new("RGBA", (x1 - x0 + 2 * margem, y1 - y0 + 2 * margem), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # Negrito "falso" quando a fonte não tem o arquivo Bold: um traço fino da própria cor engrossa a letra
    falso = 1 if negrito and not arquivos.get("negrito") else 0
    d.multiline_text((margem - x0, margem - y0), texto, font=fonte, fill=cor, align="center",
                     stroke_width=borda or falso, stroke_fill=cor_contorno if borda else cor)
    return img


def normalizar_params(params):
    """Completa textos antigos e garante os campos que a edição inline precisa."""
    p = dict(params or {})
    p["texto"] = str(p.get("texto", ""))
    disponiveis = fontes()
    if p.get("familia") not in disponiveis:
        p["familia"] = "Inter" if "Inter" in disponiveis else next(iter(disponiveis))
    p["tamanho"] = max(int(p.get("tamanho", 72)), 4)
    p["cor"] = p.get("cor") or "#ffffff"
    p["negrito"] = bool(p.get("negrito", False))
    p["italico"] = bool(p.get("italico", False))
    p["alinhamento"] = p.get("alinhamento") if p.get("alinhamento") in ALINHAMENTOS else "centro"
    p["largura"] = max(float(p.get("largura", 520)), 24)
    p["contorno"] = max(int(p.get("contorno", 0)), 0)
    p["cor_contorno"] = p.get("cor_contorno") or "#000000"
    p["sublinhado"] = bool(p.get("sublinhado", False))
    # Entrelinha: 1.0 = normal; espaçamento entre letras em milésimos do tamanho (como no Canva)
    p["entrelinha"] = min(max(float(p.get("entrelinha", 1.0)), 0.5), 3.0)
    p["espacamento"] = min(max(int(p.get("espacamento", 0)), -200), 800)
    p["opacidade"] = min(max(int(p.get("opacidade", 100)), 0), 100)
    # Altura mínima da caixa (puxando a alça de cima/baixo); 0 = só a altura do texto
    p["altura"] = max(float(p.get("altura", 0) or 0), 0.0)
    p["lista"] = p.get("lista") if p.get("lista") in ("marcadores", "numeros") else ""
    return p


def _arquivo_fonte(familia, negrito=False, italico=False):
    arquivos = fontes().get(familia) or next(iter(fontes().values()))
    for chave in (("negrito_italico" if negrito and italico else None),
                  ("italico" if italico else None), ("negrito" if negrito else None), "normal"):
        if chave and arquivos.get(chave):
            return arquivos[chave], arquivos.get("negrito") or arquivos.get("negrito_italico")
    return arquivos["normal"], arquivos.get("negrito")


def _fonte_pillow(familia, tamanho, negrito=False, italico=False):
    arquivo, negrito_real = _arquivo_fonte(familia, negrito, italico)
    estilos = fontes().get(familia) or {}
    italico_real = italico and bool(estilos.get("italico") or estilos.get("negrito_italico"))
    return _truetype(arquivo, max(int(tamanho), 4)), bool(negrito and negrito_real), italico_real


@lru_cache(maxsize=200000)
def _comprimento(fonte, trecho):
    """Medir letra por letra a cada tecla era o que travava: guarda as medidas já feitas."""
    return fonte.getlength(trecho)


def _medidor(fonte, espaco):
    """Largura de um trecho com o espaçamento entre letras (sem espaçamento usa o kerning da fonte)."""
    if not espaco:
        return lambda t: _comprimento(fonte, t)
    return lambda t: sum(_comprimento(fonte, c) for c in t) + espaco * max(len(t) - 1, 0)


def _quebrar(conteudo, medir, largura_texto):
    """Linhas da tela como (início, fim) no texto original: o cursor e a seleção usam os mesmos índices."""
    spans = []
    inicio_par = 0
    for par in str(conteudo).split("\n"):
        n, s = len(par), 0
        while True:
            if medir(par[s:]) <= largura_texto:
                spans.append((inicio_par + s, inicio_par + n))
                break
            e = None
            j = par.find(" ", s + 1)
            while j != -1 and medir(par[s:j]) <= largura_texto:
                e = j
                j = par.find(" ", j + 1)
            if e is None:
                # Palavra maior que a caixa: quebra por letra, como no Canva
                k = s + 1
                while k < n and medir(par[s:k + 1]) <= largura_texto:
                    k += 1
                spans.append((inicio_par + s, inicio_par + k))
                s = k
                continue
            spans.append((inicio_par + s, inicio_par + e))
            s = e + 1
        inicio_par += n + 1
    return spans


def layout_caixa(p):
    """Onde cada linha e cada letra cai na imagem da caixa. Desenho, cursor e seleção usam isto."""
    p = normalizar_params(p)
    fonte, negrito_real, italico_real = _fonte_pillow(p["familia"], p["tamanho"], p["negrito"], p["italico"])
    borda = max(int(p["contorno"]), 0)
    margem = 3 + borda
    largura_texto = max(round(p["largura"]), 1)
    espaco = p["espacamento"] / 1000 * p["tamanho"]
    medir = _medidor(fonte, espaco)
    conteudo = p["texto"]
    ascendente, descendente = fonte.getmetrics()
    base = ascendente + descendente + max(round(p["tamanho"] * 0.10), 2)
    altura_linha = max(round(base * p["entrelinha"]), 1)
    # Lista (botão de tópicos): cada parágrafo ganha "•" ou "1." numa margem recuada; o texto em si não muda,
    # então cursor e seleção continuam batendo com as letras
    inicios = [0] + [k + 1 for k, c in enumerate(conteudo) if c == "\n"]
    recuo = 0.0
    if p["lista"] == "numeros":
        recuo = _comprimento(fonte, f"{len(inicios)}.") + 0.5 * p["tamanho"]
    elif p["lista"] == "marcadores":
        recuo = _comprimento(fonte, "•") + 0.6 * p["tamanho"]
    numero_par = {inicio: n + 1 for n, inicio in enumerate(inicios)}
    area = max(largura_texto - recuo, 1)
    linhas = []
    for i, (a, b) in enumerate(_quebrar(conteudo, medir, area)):
        trecho = conteudo[a:b]
        xs = [0.0]
        if espaco:
            for c in trecho:
                xs.append(xs[-1] + _comprimento(fonte, c) + espaco)
        else:
            xs.extend(_comprimento(fonte, trecho[:k]) for k in range(1, len(trecho) + 1))
        largura = medir(trecho)
        if p["alinhamento"] == "esquerda":
            x0 = margem + recuo
        elif p["alinhamento"] == "direita":
            x0 = margem + largura_texto - largura
        else:
            x0 = margem + recuo + (area - largura) / 2
        marcador = ""
        if recuo and a in numero_par and conteudo.strip():
            marcador = "•" if p["lista"] == "marcadores" else f"{numero_par[a]}."
        linhas.append({"inicio": a, "fim": b, "texto": trecho, "x0": x0, "y": margem + i * altura_linha,
                       "xs": xs, "largura": largura, "marcador": marcador})
    altura_texto = (len(linhas) - 1) * altura_linha + ascendente + descendente
    altura = max(round(altura_texto), round(p["altura"]) - 2 * margem, 1) + 2 * margem
    italico_falso = p["italico"] and not italico_real
    inclinacao = 0.18
    pad_r = math.ceil(inclinacao * (ascendente + margem)) if italico_falso else 0
    pad_l = math.ceil(inclinacao * (max(altura_linha - ascendente, descendente) + margem)) if italico_falso else 0
    return {"p": p, "fonte": fonte, "negrito_real": negrito_real, "italico_real": italico_real, "borda": borda,
            "margem": margem, "linhas": linhas, "altura_linha": altura_linha, "ascendente": ascendente,
            "descendente": descendente, "espaco": espaco, "tamanho_img": (largura_texto + 2 * margem, altura),
            "italico_falso": italico_falso, "inclinacao": inclinacao, "pad_l": pad_l, "pad_r": pad_r}


def desenhar_caixa(texto, familia, tamanho, cor, negrito=False, italico=False, alinhamento="centro",
                   largura=520, contorno=0, cor_contorno="#000000", sublinhado=False, entrelinha=1.0,
                   espacamento=0, opacidade=100, altura=0, lista=""):
    """Texto de caixa do Canva: largura fixa, quebra automática e alinhamento. Imagem RGBA transparente."""
    lay = layout_caixa(locals())
    p, fonte, borda = lay["p"], lay["fonte"], lay["borda"]
    imagem = Image.new("RGBA", lay["tamanho_img"], (0, 0, 0, 0))
    d = ImageDraw.Draw(imagem)
    falso = 1 if p["negrito"] and not lay["negrito_real"] else 0
    traco = dict(stroke_width=borda or falso, stroke_fill=p["cor_contorno"] if borda else p["cor"])
    grossura = max(round(p["tamanho"] / 16), 1)
    for linha in lay["linhas"]:
        x0, y = linha["x0"], linha["y"]
        if linha["marcador"]:
            # Encostado à esquerda da linha, com um respiro (vale para qualquer alinhamento)
            fim = x0 - 0.3 * p["tamanho"]
            d.text((fim - _comprimento(fonte, linha["marcador"]), y), linha["marcador"], font=fonte, fill=p["cor"], **traco)
        if not linha["texto"]:
            continue
        if lay["espaco"]:
            for k, c in enumerate(linha["texto"]):
                d.text((x0 + linha["xs"][k], y), c, font=fonte, fill=p["cor"], **traco)
        else:
            d.text((x0, y), linha["texto"], font=fonte, fill=p["cor"], **traco)
        if p["sublinhado"]:
            yb = y + lay["ascendente"] + max(round(lay["descendente"] * 0.35), grossura)
            d.rectangle([x0, yb, x0 + linha["largura"], yb + grossura - 1], fill=p["cor"])
    if p["opacidade"] < 100:
        alfa = imagem.getchannel("A").point(lambda v: v * p["opacidade"] // 100)
        imagem.putalpha(alfa)
    if lay["italico_falso"]:
        # Fonte sem itálico (as locais, por exemplo): inclina cada linha em volta da própria linha de base,
        # como fazem os editores (inclinar a caixa inteira empurrava as linhas de baixo para a esquerda)
        incl, pad_l = lay["inclinacao"], lay["pad_l"]
        largura = imagem.width + pad_l + lay["pad_r"]
        nova = Image.new("RGBA", (largura, imagem.height), (0, 0, 0, 0))
        for i, (y0, y1) in enumerate(_faixas(lay, imagem.height)):
            base = lay["margem"] + i * lay["altura_linha"] + lay["ascendente"]
            faixa = imagem.crop((0, y0, imagem.width, y1)).transform(
                (largura, y1 - y0), Image.Transform.AFFINE,
                (1, incl, -pad_l - incl * (base - y0), 0, 1, 0), resample=Image.Resampling.BICUBIC,
            )
            nova.alpha_composite(faixa, (0, y0))
        imagem = nova
    return imagem


def _faixas(lay, altura):
    """Uma faixa horizontal por linha (a primeira pega a margem de cima; a última, o resto)."""
    n = max(len(lay["linhas"]), 1)
    cortes = [0] + [lay["margem"] + i * lay["altura_linha"] for i in range(1, n)] + [altura]
    return [(cortes[i], cortes[i + 1]) for i in range(n)]


def desvio_italico(lay, v):
    """Quanto um ponto da caixa (altura v) anda para a direita na imagem final por causa do itálico falso."""
    if not lay["italico_falso"]:
        return 0.0
    i = min(max(int((v - lay["margem"]) // max(lay["altura_linha"], 1)), 0), max(len(lay["linhas"]) - 1, 0))
    base = lay["margem"] + i * lay["altura_linha"] + lay["ascendente"]
    return lay["pad_l"] + lay["inclinacao"] * (base - v)


def criar_elemento(params, x, y, largura_pagina, altura_pagina):
    """Elemento de texto no mesmo formato das imagens: x/y são o centro da caixa."""
    p = normalizar_params(params)
    p["largura"] = min(p["largura"], max(largura_pagina - 16, 24))
    imagem = desenhar_caixa(**p)
    elemento = {
        "recorte": imagem, "cheio": None, "origem": imagem, "preciso": True, "interior": False,
        "ajustes": [], "imagem": imagem, "x": min(max(x, 0), largura_pagina), "y": min(max(y, 0), altura_pagina),
        "escala": 1.0, "angulo": 0.0, "_cache": None, "texto": p,
    }
    return elemento


class JanelaTexto(tk.Toplevel):
    """Janela do texto; `ao_ok(imagem, params)` recebe o resultado. `params` iniciais servem para editar."""

    def __init__(self, raiz, ao_ok, params=None):
        super().__init__(raiz)
        self.ao_ok = ao_ok
        p = params or {}
        self.title("Texto")
        self.configure(bg=FUNDO)
        self.transient(raiz)
        self.lista = list(fontes())
        self.familia = p.get("familia") if p.get("familia") in fontes() else ("Arial" if "Arial" in fontes() else self.lista[0])
        self.cor, self.cor_contorno = p.get("cor", "#ffffff"), p.get("cor_contorno", "#000000")
        self.tamanho = tk.IntVar(value=p.get("tamanho", 120))
        self.negrito = tk.BooleanVar(value=p.get("negrito", False))
        self.contorno = tk.IntVar(value=p.get("contorno", 0))
        rotulo = dict(bg=FUNDO, fg=APAGADO, font=("Segoe UI", 9))

        esquerda = tk.Frame(self, bg=FUNDO)
        esquerda.pack(side="left", fill="y", padx=(12, 6), pady=12)
        tk.Label(esquerda, text="Fonte (passe a rodinha)", **rotulo).pack(anchor="w")
        self.busca = tk.Entry(esquerda, bg=PAINEL, fg=TEXTO, insertbackground=TEXTO, relief="flat",
                              highlightthickness=1, highlightbackground=tema.BORDA, highlightcolor=tema.DESTAQUE,
                              font=("Segoe UI", 10))
        self.busca.pack(fill="x", pady=(4, 6))
        self.busca.bind("<KeyRelease>", lambda _e: self._listar())
        self.lista_fontes = tk.Canvas(esquerda, bg=PAINEL, width=260, height=420, highlightthickness=0)
        self.lista_fontes.pack(fill="y", expand=True)
        self.lista_fontes.bind("<MouseWheel>", lambda e: self.lista_fontes.yview_scroll(-1 if e.delta > 0 else 1, "units"))

        direita = tk.Frame(self, bg=FUNDO)
        direita.pack(side="left", fill="both", expand=True, padx=(6, 12), pady=12)
        tk.Label(direita, text="Texto", **rotulo).pack(anchor="w")
        self.caixa = tk.Text(direita, height=3, width=40, bg=PAINEL, fg=TEXTO, insertbackground=TEXTO, relief="flat", font=("Segoe UI", 12), wrap="word")
        self.caixa.pack(fill="x", pady=(4, 8))
        self.caixa.insert("1.0", p.get("texto", "Seu texto"))
        self.caixa.bind("<KeyRelease>", lambda _e: self._previa())

        linha = tk.Frame(direita, bg=FUNDO)
        linha.pack(fill="x")
        tk.Label(linha, text="Tamanho", **rotulo).pack(side="left")
        tk.Scale(linha, from_=12, to=400, orient="horizontal", variable=self.tamanho, length=180, bg=FUNDO, fg=TEXTO,
                 troughcolor=tema.BORDA, highlightthickness=0, bd=0, sliderrelief="flat", command=lambda _v: self._previa()).pack(side="left", padx=6)
        caixa_estilo = dict(bg=FUNDO, fg=TEXTO, selectcolor=PAINEL, activebackground=FUNDO, activeforeground=TEXTO, font=("Segoe UI", 10))
        tk.Checkbutton(linha, text="Negrito", variable=self.negrito, command=self._previa, **caixa_estilo).pack(side="left", padx=6)

        linha2 = tk.Frame(direita, bg=FUNDO)
        linha2.pack(fill="x", pady=6)
        self.botao_cor = tk.Button(linha2, text="Cor do texto", command=self._escolher_cor, relief="flat", font=("Segoe UI", 10), padx=10)
        self.botao_cor.pack(side="left")
        tk.Label(linha2, text="Contorno", **rotulo).pack(side="left", padx=(12, 0))
        tk.Scale(linha2, from_=0, to=30, orient="horizontal", variable=self.contorno, length=120, bg=FUNDO, fg=TEXTO,
                 troughcolor=tema.BORDA, highlightthickness=0, bd=0, sliderrelief="flat", command=lambda _v: self._previa()).pack(side="left", padx=6)
        self.botao_cor_contorno = tk.Button(linha2, text="Cor do contorno", command=self._escolher_cor_contorno, relief="flat", font=("Segoe UI", 10), padx=10)
        self.botao_cor_contorno.pack(side="left")

        self.previa = tk.Canvas(direita, bg=tema.PASSANDO, width=520, height=260, highlightthickness=0)
        self.previa.pack(fill="both", expand=True, pady=8)
        botoes = tk.Frame(direita, bg=FUNDO)
        botoes.pack(fill="x")
        tema.botao(botoes, "Colocar na página", self._ok, DESTAQUE).pack(side="right")
        tema.botao(botoes, "Cancelar", self.destroy).pack(side="right", padx=8)
        self.bind("<Escape>", lambda _e: self.destroy())
        self._pintar_botoes()
        self._listar()
        self._previa()
        self.caixa.focus_set()
        self.caixa.tag_add("sel", "1.0", "end")

    def _listar(self):
        """Cada nome escrito na própria fonte; clicar escolhe."""
        c = self.lista_fontes
        c.delete("all")
        filtro = self.busca.get().strip().lower()
        y = 4
        disponiveis = set(tkfont.families(self))
        for familia in self.lista:
            if filtro and filtro not in familia.lower():
                continue
            escolhida = familia == self.familia
            marca = f"fonte_{y}"
            c.create_rectangle(0, y, 260, y + 34, fill=DESTAQUE if escolhida else PAINEL, width=0, tags=(marca,))
            c.create_text(10, y + 17, text=familia, anchor="w", fill=TEXTO,
                          font=(familia if familia in disponiveis else "Segoe UI", 14), tags=(marca,))
            c.tag_bind(marca, "<Button-1>", lambda _e, f=familia: self._escolher_fonte(f))
            y += 36
        c.configure(scrollregion=(0, 0, 260, y))

    def _escolher_fonte(self, familia):
        self.familia = familia
        self._listar()
        self._previa()

    def _escolher_cor(self):
        cor = colorchooser.askcolor(color=self.cor, parent=self, title="Cor do texto")[1]
        if cor:
            self.cor = cor
            self._pintar_botoes()
            self._previa()

    def _escolher_cor_contorno(self):
        cor = colorchooser.askcolor(color=self.cor_contorno, parent=self, title="Cor do contorno")[1]
        if cor:
            self.cor_contorno = cor
            self._pintar_botoes()
            self._previa()

    def _pintar_botoes(self):
        for botao, cor in ((self.botao_cor, self.cor), (self.botao_cor_contorno, self.cor_contorno)):
            r, g, b = (int(cor[i:i + 2], 16) for i in (1, 3, 5))
            botao.configure(bg=cor, activebackground=cor, fg="#111111" if 0.299 * r + 0.587 * g + 0.114 * b > 150 else "#ffffff")

    def params(self):
        return {"texto": self.caixa.get("1.0", "end-1c"), "familia": self.familia, "tamanho": int(self.tamanho.get()),
                "cor": self.cor, "negrito": bool(self.negrito.get()), "contorno": int(self.contorno.get()), "cor_contorno": self.cor_contorno}

    def _previa(self):
        img = desenhar(**self.params())
        w, h = max(self.previa.winfo_width(), 520), max(self.previa.winfo_height(), 260)
        img.thumbnail((w - 20, h - 20), Image.Resampling.LANCZOS)
        self.foto = ImageTk.PhotoImage(img)
        self.previa.delete("all")
        self.previa.create_image(w // 2, h // 2, image=self.foto)

    def _ok(self):
        p = self.params()
        if not p["texto"].strip():
            return
        imagem = desenhar(**p)
        self.destroy()
        self.ao_ok(imagem, p)
