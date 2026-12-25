"""A janela Matiz/saturação do PhotoCraft original, igual à de fábrica (tema Pro cinza médio).

Toda a janela é desenhada numa imagem, como no original, com as medidas de
photocraft crates/ui-egui/src/adjust_editors.rs, widgets.rs, dialogs.rs e theme.rs
(PhotoCraft 0.12.0, licença MIT/Apache-2.0).
"""
import copy
import ctypes
import functools
import math
import tkinter as tk
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageTk

import cores
from cores import FAIXAS

# Tokens de ThemeKind::ProMedium, o tema de fábrica
CARTAO, BORDA_CARTAO, CAMPO, BORDA_CAMPO = "#535353", "#424242", "#454545", "#686868"
PASSANDO, SEPARADOR, ANEL, LINHA_ESCOLHIDA = "#626262", "#3e3e3e", "#6e6e6e", "#6b6b6b"
TEXTO, TEXTO_APAGADO, TEXTO_FRACO, ICONE = "#eeeeee", "#d4d4d4", "#a0a0a0", "#e2e2e2"
DESTAQUE, DESTAQUE_PASSANDO, DESTAQUE_APERTADO = "#378ef0", "#3280d8", "#2c72c0"

PASTA_FONTES = Path(__file__).resolve().parent / "fontes"
REGULAR, MEDIA, SEMI, MONO = "Inter-Regular.ttf", "Inter-Medium.ttf", "Inter-SemiBold.ttf", "JetBrainsMono-Regular.ttf"
SUPER = 4

# Medidas em pontos, como no original; a tela multiplica pela escala do Windows
MARGEM = 8.0
LARGURA_CONTEUDO = 440.0
LARGURA_JANELA = MARGEM * 2 + LARGURA_CONTEUDO
Y_TITULO, Y_LINHA = 16.8, 35.2
Y_LISTA, ALTURA_LISTA, LARGURA_LISTA = 50.4, 24.0, 120.0
Y_CAMPO, PASSO_LINHA, LARGURA_CAMPO, ALTURA_CAMPO = 80.8, 58.0, 74.0, 24.0
Y_TRILHA = 119.2
Y_COLORIR, Y_ESPECTRO, LARGURA_ESPECTRO = 266.4, 290.4, 300.0
Y_ROTULO_FAIXA = 344.0
ALTURA_BOTAO, LARGURA_BOTAO = 28.0, 84.0
OPCOES = ["Principal"] + FAIXAS
LINHAS = (("hue", "Matiz", "°"), ("saturation", "Saturação", "%"), ("lightness", "Luminosidade", "%"))
# Cores rápidas: atalhos para as cores seletivas do menu, na mesma ordem de cores.SELETIVAS
# (nome, amostra, e matiz, saturação e luminosidade de quando ligavam o Colorir, hoje sem uso)
Y_CORES, ALTURA_CORES, RAIO_COR, PASSO_COR = 375.0, 34.0, 10.0, 30.0
CORES_RAPIDAS = (
    ("Preto", "#161616", 0, 0, -85), ("Branco", "#f2f2f2", 0, 0, 85), ("Cinza", "#8a8a8a", 0, 0, 0),
    ("Vermelho", "#e03030", 0, 80, 0), ("Laranja", "#f08a24", 30, 85, 0), ("Amarelo", "#f2d024", 52, 85, 0),
    ("Verde", "#2fb24a", 125, 70, 0), ("Azul", "#2f6fe0", 220, 75, 0), ("Roxo", "#8a3fd1", 275, 70, 0),
    ("Rosa", "#ee5fa8", 330, 75, 0), ("Marrom", "#7a4a26", 25, 55, -35),
)
# O menu da lista tem as faixas e, logo abaixo, as cores rápidas, numa coluna só
OPCOES_LISTA = OPCOES + [nome for nome, *_ in CORES_RAPIDAS]
# As bolinhas embaixo pintam: escolhe uma e clica numa parte da imagem, que vira aquela cor (ou cristal)
CRISTAL = "Cristal"
CRISTAL_COR = "Cristal na cor da parte"
BRILHO = "Brilho"
PINTURA = "pintura"  # marca, na fila do Ctrl+Z da janela, uma pintada que já foi para a imagem
EFEITOS = (CRISTAL, CRISTAL_COR, BRILHO)
BOLINHAS = [c for c in CORES_RAPIDAS if c[0] != "Marrom"] + [
    (CRISTAL, "#5b7cf2", 0, 0, 0), (CRISTAL_COR, "#3a3a40", 0, 0, 0), (BRILHO, "#f5c400", 0, 0, 0),
]
ALTURA_OPCAO = 20.0
ZONA_PB = 0.09  # quanto da barra da Matiz é preto (ponta esquerda) e branco (ponta direita)


def carregar_fontes():
    """A janela desenha o próprio texto; nada a instalar no sistema."""


_FONTES = {}


@functools.lru_cache(maxsize=128)
def _gradiente_guardado(paradas, largura, altura):
    return cores._gradiente(list(paradas), largura, altura)


class Pintor:
    """Desenha com suavização, em 4x, só no pedaço que muda."""

    def __init__(self, imagem):
        self.imagem = imagem

    def _fonte(self, arquivo, tamanho):
        chave = (arquivo, tamanho)
        if chave not in _FONTES:
            _FONTES[chave] = ImageFont.truetype(str(PASTA_FONTES / arquivo), tamanho)
        return _FONTES[chave]

    def _pedaco(self, x0, y0, x1, y1, desenhar):
        caixa = (int(x0) - 2, int(y0) - 2, int(x1) + 3, int(y1) + 3)
        parte = self.imagem.crop(caixa)
        grande = parte.resize((parte.width * SUPER, parte.height * SUPER), Image.Resampling.NEAREST)
        desenhar(ImageDraw.Draw(grande, "RGBA"), lambda x, y: ((x - caixa[0]) * SUPER, (y - caixa[1]) * SUPER))
        self.imagem.paste(grande.resize(parte.size, Image.Resampling.BOX), caixa[:2])

    def retangulo(self, x0, y0, x1, y1, raio=0.0, cheio=None, borda=None, espessura=1.0):
        def desenhar(d, p):
            d.rounded_rectangle(
                [p(x0, y0), (p(x1, y1)[0] - 1, p(x1, y1)[1] - 1)], radius=raio * SUPER, fill=cheio,
                outline=borda, width=max(round(espessura * SUPER), 1) if borda else 0,
            )

        self._pedaco(x0, y0, x1, y1, desenhar)

    def circulo(self, cx, cy, raio, cheio=None, borda=None, espessura=1.0):
        def desenhar(d, p):
            d.ellipse(
                [p(cx - raio, cy - raio), p(cx + raio, cy + raio)], fill=cheio, outline=borda,
                width=max(round(espessura * SUPER), 1) if borda else 0,
            )

        self._pedaco(cx - raio, cy - raio, cx + raio, cy + raio, desenhar)

    def traco(self, pontos, cor, espessura):
        xs, ys = [p[0] for p in pontos], [p[1] for p in pontos]

        def desenhar(d, p):
            d.line([p(*q) for q in pontos], fill=cor, width=max(round(espessura * SUPER), 1), joint="curve")

        self._pedaco(min(xs) - espessura, min(ys) - espessura, max(xs) + espessura, max(ys) + espessura, desenhar)

    def poligono(self, pontos, cor):
        xs, ys = [p[0] for p in pontos], [p[1] for p in pontos]

        def desenhar(d, p):
            d.polygon([p(*q) for q in pontos], fill=cor)

        self._pedaco(min(xs), min(ys), max(xs), max(ys), desenhar)

    def largura_texto(self, texto, arquivo, tamanho):
        return self._fonte(arquivo, tamanho * SUPER).getlength(texto) / SUPER

    def texto(self, x, y, texto, arquivo, tamanho, cor, ancora="lm"):
        y -= 0.5
        fonte = self._fonte(arquivo, tamanho * SUPER)
        l = fonte.getlength(texto) / SUPER
        x0 = x - (l if ancora[0] == "r" else l / 2 if ancora[0] == "m" else 0)

        def desenhar(d, p):
            # O traço fino compensa o texto do original, que sai um pouco mais encorpado
            d.text(p(x, y), texto, font=fonte, fill=cor, anchor=ancora, stroke_width=1, stroke_fill=cor)

        self._pedaco(x0, y - tamanho, x0 + l, y + tamanho, desenhar)

    def gradiente(self, x0, y0, largura, altura, paradas):
        self.imagem.paste(_gradiente_guardado(tuple(paradas), max(round(largura), 1), max(round(altura), 1)), (round(x0), round(y0)))


class JanelaCores(tk.Toplevel):
    """Principal ou por faixa de cor, Colorir, os dois espectros, Visualizar, OK e Cancelar."""

    def __init__(self, raiz, ao_mudar, ao_ok, ao_cancelar, ao_escolher_parte=None, ao_pintar=None, ao_voltar_pintura=None):
        super().__init__(raiz)
        self.ao_mudar, self.ao_ok, self.ao_cancelar = ao_mudar, ao_ok, ao_cancelar
        # Recebe uma função de volta e chama ela com a parte clicada na imagem, ou None
        self.ao_escolher_parte = ao_escolher_parte
        # ao_pintar(ajuste_ou_CRISTAL, parte): a parte clicada muda na hora, e a janela continua aberta
        self.ao_pintar = ao_pintar
        # ao_voltar_pintura(True) desfaz a última pintada na imagem; (False) refaz
        self.ao_voltar_pintura = ao_voltar_pintura
        self.cor_pintada = None
        # O Windows escala de 25 em 25%; o Tk arredonda um pouco diferente (120,118 em vez de 120)
        self.escala = round(raiz.winfo_fpixels("1i") / 96.0 * 8) / 8
        self.ajuste = cores.ajuste_neutro()
        self.faixa = 0
        self.visualizar = True
        self.lista_aberta = False
        self.alt = False
        self.passando = None
        self.apertado = None
        self.foco = None
        self.editando = None
        self.selecionado = False
        self.alca = None
        self.regioes = {}
        self.foto = None
        self.tamanho_foto = None
        self.espera = None
        self.pintura = None
        self.chave_fundo = None
        self.fundo = None
        self.regioes_fundo = {}
        self.desfeitos = []
        self.refeitos = []
        self.gravado = False

        self.overrideredirect(True)
        self.tela = tk.Canvas(self, highlightthickness=0, bd=0, takefocus=1)
        self.tela.pack()
        self.imagem_tela = self.tela.create_image(0, 0, anchor="nw")
        self.tela.bind("<Motion>", self._mover)
        self.tela.bind("<Leave>", self._saiu)
        self.tela.bind("<Button-1>", self._apertar)
        self.tela.bind("<B1-Motion>", self._arrastar)
        self.tela.bind("<ButtonRelease-1>", self._soltar)
        self.tela.bind("<KeyPress>", self._tecla)
        self.tela.bind("<KeyRelease>", self._tecla_solta)

        self.pintar()
        self.update_idletasks()
        # Abre ao lado do app, para a imagem continuar à vista enquanto arrasta
        x = raiz.winfo_rootx() + raiz.winfo_width() + 12
        x = min(x, raiz.winfo_screenwidth() - round(self.p(LARGURA_JANELA)) - 8)
        y = min(raiz.winfo_rooty(), raiz.winfo_screenheight() - round(self.p(self._altura() + 20)) - 48)
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self._cantos_redondos()
        if ao_escolher_parte is None:
            self.grab_set()
        else:
            # Sem prender o app: os cliques na imagem escolhem a parte. A janela fica por cima dele.
            self.attributes("-topmost", True)
        self.focus_force()
        self.tela.focus_set()

    def p(self, valor):
        return valor * self.escala

    def _cantos_redondos(self):
        try:
            janela = ctypes.windll.user32.GetParent(self.winfo_id())
            valor = ctypes.c_int(3)  # DWMWCP_ROUNDSMALL, do Windows 11
            ctypes.windll.dwmapi.DwmSetWindowAttribute(janela, 33, ctypes.byref(valor), ctypes.sizeof(valor))
        except (OSError, AttributeError):
            pass

    def _origem(self):
        if self.faixa == 0:
            return self.ajuste
        if self.faixa < len(OPCOES):
            return self.ajuste["faixas"][self.faixa - 1]
        return cores.seletivas(self.ajuste)[self.faixa - len(OPCOES)]

    def _faixa_matiz(self):
        """Fora a Principal, toda faixa e toda cor seletiva tem limites no espectro."""
        return self.faixa >= 1

    def _em_luz(self):
        """Preto, branco e cinza não têm matiz: os limites deles ficam numa barra do preto ao branco."""
        k = self.faixa - len(OPCOES)
        return k >= 0 and cores.SELETIVAS[k] in cores.NEUTRAS

    def _limites_faixa(self):
        b = self._origem()["bounds"]
        return [float(v) for v in b] if self._em_luz() else cores.limites_canonicos(b)

    def _escala(self):
        return 100.0 if self._em_luz() else 360.0

    def limites(self, chave):
        if self.ajuste["colorize"] and self.faixa == 0:
            return {"hue": (0, 360), "saturation": (0, 100), "lightness": (-100, 100)}[chave]
        return (-180, 180) if chave == "hue" else (-100, 100)

    def valor(self, chave):
        return float(self._origem()[chave])

    def definir(self, chave, valor, avisar=True):
        minimo, maximo = self.limites(chave)
        valor = float(round(min(max(valor, minimo), maximo)))
        if valor != self._origem()[chave]:
            self._lembrar()
            self._origem()[chave] = valor
            if avisar:
                self._avisar()
        self.pedir_pintura()

    def _altura(self):
        return (436.0 if self._faixa_matiz() else 416.0) + ALTURA_CORES

    def _y_abaixo(self, y):
        """Sem o texto da faixa, o que vem depois sobe 20 pontos, como no original."""
        return y if self._faixa_matiz() else y - 20.0

    def _lembrar(self):
        """Guarda como estava antes de mudar; um arrasto inteiro conta como um passo só."""
        if not self.gravado:
            self.desfeitos.append(copy.deepcopy(self.ajuste))
            self.refeitos.clear()
            self.gravado = True

    def desfazer(self):
        self.editando = None
        self.gravado = False
        if self.desfeitos and self.desfeitos[-1] == PINTURA:
            # Uma pintada das bolinhas já foi para a imagem: quem desfaz é o app
            self.refeitos.append(self.desfeitos.pop())
            self.ao_voltar_pintura(True)
        elif self.desfeitos:
            self.refeitos.append(copy.deepcopy(self.ajuste))
            self._trocar_ajuste(self.desfeitos.pop())

    def refazer(self):
        self.editando = None
        self.gravado = False
        if self.refeitos and self.refeitos[-1] == PINTURA:
            self.desfeitos.append(self.refeitos.pop())
            self.ao_voltar_pintura(False)
        elif self.refeitos:
            self.desfeitos.append(copy.deepcopy(self.ajuste))
            self._trocar_ajuste(self.refeitos.pop())

    def _trocar_ajuste(self, ajuste):
        self.ajuste = ajuste
        if ajuste["colorize"]:
            self.faixa = 0
        self._avisar()
        self.pedir_pintura()

    def pedir_pintura(self):
        if self.pintura is None:
            self.pintura = self.after_idle(self.pintar)

    def renderizar(self):
        """Só o que muda ao arrastar é redesenhado; o resto vem de uma imagem guardada."""
        sobre = None if self.passando and self.passando.startswith(("trilha", "opcao")) else self.passando
        chave = (self.faixa, self.ajuste["colorize"], self._cor_rapida_atual(), self.visualizar, bool(self.ajuste.get("parte")), self.alt, sobre, self.apertado if self.apertado in ("ok", "cancelar") else None, self.foco)
        if chave != self.chave_fundo:
            self.fundo = self._desenhar_fundo()
            self.regioes_fundo = dict(self.regioes)
            self.chave_fundo = chave
        self.regioes = dict(self.regioes_fundo)
        pintor = Pintor(self.fundo.copy())
        p = self.p
        direita = p(MARGEM + LARGURA_CONTEUDO)
        for i, (chave_linha, _, sufixo) in enumerate(LINHAS):
            ycampo = float(int(p(Y_CAMPO + i * PASSO_LINHA)))
            ymeio = ycampo + p(ALTURA_CAMPO / 2)
            fx0, fx1 = direita - p(LARGURA_CAMPO), direita
            focado = self.foco == i
            largura_sufixo = pintor.largura_texto(sufixo, MONO, p(11.0)) + p(3)
            centro = (fx0 + p(4) + fx1 - p(4) - largura_sufixo) / 2
            numero = self.editando if focado and self.editando is not None else f"{self.valor(chave_linha):.0f}"
            l = pintor.largura_texto(numero, MONO, p(12.0))
            if focado and self.selecionado:
                pintor.retangulo(centro - l / 2 - p(1), ycampo + p(4), centro + l / 2 + p(1), ycampo + p(20), cheio=DESTAQUE)
            pintor.texto(centro, ymeio, numero, MONO, p(12.0), "#ffffff" if focado and self.selecionado else TEXTO, "mm")
            if focado and not self.selecionado:
                d2 = centro + l / 2 + p(1)
                pintor.traco([(d2, ycampo + p(5)), (d2, ycampo + p(19))], TEXTO, p(1))
            self._trilha(pintor, i, chave_linha)
        esquerda = p(MARGEM)
        self._espectros(pintor, esquerda)
        if self._faixa_matiz():
            b = self._limites_faixa()
            if self._em_luz():
                g = [round(v) for v in b]
                pintor.texto(esquerda, p(Y_ROTULO_FAIXA), f"{g[0]}% / {g[1]}%  ·  {g[2]}% \\ {g[3]}%", MONO, p(11.0), TEXTO_FRACO)
            else:
                g = [round(v % 360.0) for v in b]
                pintor.texto(esquerda, p(Y_ROTULO_FAIXA), f"{g[0]}° / {g[1]}°  ·  {g[2]}° \\ {g[3]}°", MONO, p(11.0), TEXTO_FRACO)
        # O anel fica na última bolinha usada para pintar
        escolhida = self.cor_pintada
        if escolhida is not None:
            x0, y0, x1, y1 = self.regioes[f"rapida{escolhida}"]
            pintor.circulo((x0 + x1) / 2, (y0 + y1) / 2, p(RAIO_COR + 3), borda=DESTAQUE, espessura=p(2.0))
        if self.lista_aberta:
            self._lista_aberta(pintor)
        return pintor.imagem

    def _cor_rapida_atual(self):
        return self.faixa - len(OPCOES) if self.faixa >= len(OPCOES) else None

    def escolher_faixa(self, i):
        """Uma faixa ou cor seletiva só existe sem o Colorir, como no original."""
        if self.ajuste["colorize"]:
            self.trocar_colorir()
        self.faixa, self.foco, self.editando = i, None, None
        self.pedir_pintura()

    def aplicar_cor_rapida(self, i):
        self.escolher_faixa(len(OPCOES) + i)

    def _desenhar_fundo(self):
        """A parte da janela que não muda enquanto os controles são arrastados."""
        p = self.p
        largura, altura = round(p(LARGURA_JANELA)), round(p(self._altura()))
        pintor = Pintor(Image.new("RGB", (largura, altura), CARTAO))
        d = ImageDraw.Draw(pintor.imagem)
        d.rectangle([0, 0, largura - 1, altura - 1], outline=BORDA_CARTAO)
        self.regioes = {}
        esquerda, direita = p(MARGEM), p(MARGEM + LARGURA_CONTEUDO)

        # Título, × e linha fina
        pintor.texto(esquerda, p(Y_TITULO), "Matiz/saturação", SEMI, p(15.0), TEXTO)
        cx, cy = direita - p(10.4), p(Y_TITULO)
        braco = p(2.8)
        if self.passando == "fechar":
            pintor.retangulo(cx - p(9), cy - p(9), cx + p(9), cy + p(9), p(3), cheio=PASSANDO)
        pintor.traco([(cx - braco, cy - braco), (cx + braco, cy + braco)], TEXTO_APAGADO, p(1.0))
        pintor.traco([(cx - braco, cy + braco), (cx + braco, cy - braco)], TEXTO_APAGADO, p(1.0))
        self.regioes["fechar"] = (cx - p(10), cy - p(10), cx + p(10), cy + p(10))
        self.regioes["barra"] = (0, 0, cx - p(10), p(Y_LINHA))
        y = round(p(Y_LINHA))
        d.line([(round(esquerda), y), (round(direita) - 1, y)], fill=SEPARADOR)

        # Lista
        colorir = self.ajuste["colorize"]
        lx0, ly0 = esquerda, p(Y_LISTA)
        lx1, ly1 = lx0 + p(LARGURA_LISTA), ly0 + p(ALTURA_LISTA)
        fundo_lista = PASSANDO if self.passando == "lista" else CAMPO
        pintor.retangulo(lx0, ly0, lx1, ly1, p(3), cheio=fundo_lista, borda=BORDA_CAMPO)
        cor_lista = TEXTO_FRACO if colorir else TEXTO
        pintor.texto(lx0 + p(9.6), (ly0 + ly1) / 2, OPCOES_LISTA[self.faixa], REGULAR, p(12.0), cor_lista)
        sx, sy = lx1 - p(17.0), (ly0 + ly1) / 2
        pintor.traco([(sx - p(3.2), sy - p(1.6)), (sx, sy + p(1.6)), (sx + p(3.2), sy - p(1.6))], cor_lista, p(1.3))
        self.regioes["lista"] = (lx0, ly0, lx1, ly1)

        # Rótulos e caixas dos campos
        for i, (_, rotulo, sufixo) in enumerate(LINHAS):
            ycampo = float(int(p(Y_CAMPO + i * PASSO_LINHA)))
            ymeio = ycampo + p(ALTURA_CAMPO / 2)
            pintor.texto(esquerda, ymeio, rotulo, REGULAR, p(12.0), TEXTO_APAGADO)
            self.regioes[f"rotulo{i}"] = (esquerda, ycampo, esquerda + p(100), ycampo + p(ALTURA_CAMPO))
            fx0, fx1 = direita - p(LARGURA_CAMPO), direita
            pintor.retangulo(fx0, ycampo, fx1, ycampo + p(ALTURA_CAMPO), p(3), cheio=CAMPO, borda=DESTAQUE if self.foco == i else BORDA_CAMPO)
            self.regioes[f"campo{i}"] = (fx0, ycampo, fx1, ycampo + p(ALTURA_CAMPO))
            pintor.texto(fx1 - p(6), ymeio, sufixo, MONO, p(11.0), TEXTO_FRACO, "rm")

        # Colorir, cores rápidas e Visualizar
        self._caixa(pintor, "colorir", "Colorir", colorir, esquerda, p(Y_COLORIR))
        cy = p(self._y_abaixo(Y_CORES))
        pintor.texto(esquerda, cy, "Cores", REGULAR, p(12.0), TEXTO_APAGADO)
        for i, (nome, amostra, *_) in enumerate(BOLINHAS):
            cx = esquerda + p(60.0 + i * PASSO_COR)
            if self.passando == f"rapida{i}":
                pintor.circulo(cx, cy, p(RAIO_COR + 3), borda=ANEL, espessura=p(2.0))
            pintor.circulo(cx, cy, p(RAIO_COR), cheio=amostra, borda=BORDA_CARTAO, espessura=p(1.0))
            r = p(RAIO_COR * 0.6)
            topo, esq, dir_, baixo = (cx, cy - r), (cx - r * 0.8, cy - r * 0.2), (cx + r * 0.8, cy - r * 0.2), (cx, cy + r)
            if nome == CRISTAL:
                # Um diamantezinho branco dentro da bolinha
                pintor.traco([topo, dir_, baixo, esq, topo], "#ffffff", p(1.4))
                pintor.traco([esq, dir_], "#ffffff", p(1.0))
            elif nome == CRISTAL_COR:
                # Diamante de quatro cores: cristaliza na cor que a parte já tem
                meio = (cx, cy - r * 0.2)
                for tri, cor in (((topo, esq, meio), "#ffd23f"), ((topo, meio, dir_), "#ff4f6d"), ((esq, meio, baixo), "#3ecf6a"), ((meio, dir_, baixo), "#3a8bff")):
                    pintor.poligono(tri, cor)
            elif nome == BRILHO:
                # Estrela de quatro pontas em X, como a do puffle brilhante
                g, f = r * 1.1, r * 0.18
                pintor.poligono([(cx - g, cy - g), (cx + f, cy - f), (cx + g, cy + g), (cx - f, cy + f)], "#ffffff")
                pintor.poligono([(cx + g, cy - g), (cx + f, cy + f), (cx - g, cy + g), (cx - f, cy - f)], "#ffffff")
            self.regioes[f"rapida{i}"] = (cx - p(RAIO_COR + 2), cy - p(RAIO_COR + 2), cx + p(RAIO_COR + 2), cy + p(RAIO_COR + 2))
        # A prévia está sempre ligada e a parte se escolhe clicando na imagem: no lugar das caixinhas, só a dica
        y_dica = p(self._y_abaixo(375.0 + ALTURA_CORES))
        if self.ao_escolher_parte is None:
            pass
        elif self.ajuste.get("parte"):
            pintor.texto(esquerda, y_dica, "Mudando a parte clicada. Clique em outra parte para trocar.", REGULAR, p(12.0), TEXTO_APAGADO)
        else:
            pintor.texto(esquerda, y_dica, "Clique na parte da imagem que quer mudar.", REGULAR, p(12.0), DESTAQUE)

        # OK e Cancelar
        ybotao = p(self._y_abaixo(400.8 + ALTURA_CORES))
        cx1 = direita
        cx0 = cx1 - p(LARGURA_BOTAO)
        ox1 = cx0 - p(10.4)
        ox0 = ox1 - p(LARGURA_BOTAO)
        fundo_ok = {"ok": DESTAQUE_APERTADO}.get(self.apertado) or (DESTAQUE_PASSANDO if self.passando == "ok" else DESTAQUE)
        pintor.retangulo(ox0, ybotao, ox1, ybotao + p(ALTURA_BOTAO), p(ALTURA_BOTAO / 2), cheio=fundo_ok)
        pintor.texto((ox0 + ox1) / 2, ybotao + p(ALTURA_BOTAO / 2), "OK", MEDIA, p(13.0), "#ffffff", "mm")
        sobre = self.passando == "cancelar" or self.apertado == "cancelar"
        pintor.retangulo(
            cx0, ybotao, cx1, ybotao + p(ALTURA_BOTAO), p(ALTURA_BOTAO / 2), cheio=PASSANDO if sobre else None,
            borda=TEXTO if self.passando == "cancelar" else TEXTO_APAGADO, espessura=p(1.5),
        )
        pintor.texto((cx0 + cx1) / 2, ybotao + p(ALTURA_BOTAO / 2), "Redefinir" if self.alt else "Cancelar", MEDIA, p(13.0), TEXTO, "mm")
        self.regioes["ok"] = (ox0, ybotao, ox1, ybotao + p(ALTURA_BOTAO))
        self.regioes["cancelar"] = (cx0, ybotao, cx1, ybotao + p(ALTURA_BOTAO))
        return pintor.imagem

    def _trilha(self, pintor, i, chave):
        p = self.p
        direita = p(MARGEM + LARGURA_CONTEUDO)
        tx0, tx1 = p(MARGEM + 7.0), direita - p(7.0)
        cy = p(Y_TRILHA + i * PASSO_LINHA)
        minimo, maximo = self.limites(chave)
        valor = self.valor(chave)
        x = tx0 + (valor - minimo) / (maximo - minimo) * (tx1 - tx0)
        if chave == "hue" and self._com_preto_e_branco():
            # Matiz com preto na ponta esquerda e branco na direita; o arco-íris fica no meio
            largura, zona = tx1 - tx0, (tx1 - tx0) * ZONA_PB
            pintor.gradiente(tx0 + zona, cy - p(2.5), largura - 2 * zona, p(5.0), cores.PARADAS_MATIZ)
            pintor.retangulo(tx0, cy - p(2.5), tx0 + zona, cy + p(2.5), p(2), cheio="#000000")
            pintor.retangulo(tx1 - zona, cy - p(2.5), tx1, cy + p(2.5), p(2), cheio="#ffffff")
            pb = float(self.ajuste.get("pb", 0.0))
            if pb < 0:
                x = tx0 + zona * (1 + pb)
            elif pb > 0:
                x = tx1 - zona * (1 - pb)
            else:
                x = tx0 + zona + (valor - minimo) / (maximo - minimo) * (largura - 2 * zona)
            paradas = None
        elif self.faixa == 0:
            paradas = {
                "hue": cores.PARADAS_MATIZ,
                "saturation": [(128, 128, 128), cores.cor_hsv(self.ajuste["hue"] / 360.0)],
                "lightness": cores.PARADAS_LUZ,
            }[chave]
        else:
            paradas = cores.PARADAS_MATIZ if chave == "hue" else None
        if chave == "hue" and self._com_preto_e_branco():
            pass
        elif paradas:
            pintor.gradiente(tx0, cy - p(2.5), tx1 - tx0, p(5.0), paradas)
        else:
            pintor.retangulo(tx0, cy - p(1.5), tx1, cy + p(1.5), p(2), cheio=BORDA_CAMPO)
            pintor.retangulo(tx0, cy - p(1.5), max(x, tx0 + 1), cy + p(1.5), p(2), cheio=TEXTO_APAGADO)
        pintor.circulo(x, cy + p(1.0), p(6.5), cheio=(0, 0, 0, 90))
        pintor.circulo(x, cy, p(6.0), cheio="#ececec", borda="#282828", espessura=p(1.0))
        nome = f"trilha{i}"
        if self.passando == nome or self.apertado == nome:
            pintor.circulo(x, cy, p(9.5), borda=ANEL, espessura=p(2.0))
        self.regioes[nome] = (p(MARGEM), cy - p(9), direita, cy + p(9), tx0, tx1)

    def _caixa(self, pintor, nome, texto, ligado, x, cy):
        p = self.p
        lado = p(14.0)
        y0 = cy - lado / 2
        sobre = self.passando == nome
        if ligado:
            pintor.retangulo(x, y0, x + lado, y0 + lado, p(2), cheio=DESTAQUE)
            a = (x + p(3), cy + p(0.5))
            b = (x + lado / 2 - p(1), y0 + lado - p(3.5))
            c = (x + lado - p(3), y0 + p(3.5))
            pintor.traco([a, b, c], "#ffffff", lado * 0.125)
        else:
            pintor.retangulo(x, y0, x + lado, y0 + lado, p(2), cheio=CAMPO, borda=TEXTO_APAGADO if sobre else TEXTO_FRACO, espessura=p(1.5))
        xt = x + lado + p(6)
        pintor.texto(xt, cy, texto, REGULAR, p(12.0), TEXTO_APAGADO)
        self.regioes[nome] = (x, y0 - p(2), xt + pintor.largura_texto(texto, REGULAR, p(12.0)), y0 + lado + p(2))

    def _espectros(self, pintor, x0):
        p = self.p
        y0 = float(round(p(Y_ESPECTRO)))
        largura = p(LARGURA_ESPECTRO)
        fim = round(p(40.0))
        inicio_baixo = math.ceil(p(30.0))
        em_luz = self._faixa_matiz() and self._em_luz()
        pintor.gradiente(x0, y0, largura, math.ceil(p(10.0)), cores.ESCALA_LUZ if em_luz else cores.ESPECTRO_ENTRADA)
        ajustado = cores.escala_luz_ajustada(self.ajuste) if em_luz else cores.espectro_ajustado(self.ajuste)
        pintor.gradiente(x0, y0 + inicio_baixo, largura, fim - inicio_baixo, ajustado)
        self.regioes["espectro"] = (x0, y0, x0 + largura, y0 + p(40.0))
        if not self._faixa_matiz():
            return
        b = self._limites_faixa()
        meio = y0 + p(20.0)
        xde = (lambda g: x0 + g / 100.0 * largura) if em_luz else (lambda g: x0 + (g % 360.0) / 360.0 * largura)

        def banda(a, z, cor):
            xa, xz = xde(a), xde(z)
            if xa <= xz:
                pintor.retangulo(xa, meio - p(3), xz, meio + p(3), cheio=cor)
            else:
                pintor.retangulo(xa, meio - p(3), x0 + largura, meio + p(3), cheio=cor)
                pintor.retangulo(x0, meio - p(3), xz, meio + p(3), cheio=cor)

        banda(b[0], b[3], TEXTO_FRACO)
        banda(b[1], b[2], TEXTO_APAGADO)
        for k, g in enumerate(b):
            x = xde(g)
            pintor.retangulo(
                x - p(2.5), meio - p(6), x + p(2.5), meio + p(6), p(1),
                cheio=TEXTO if k in (1, 2) else CAMPO, borda=TEXTO_APAGADO, espessura=p(1),
            )

    def _lista_aberta(self, pintor):
        p = self.p
        x0, _, x1, y = self.regioes["lista"]
        # 18 opções numa coluna só: a linha é um pouco mais baixa que a do original para caber na janela
        alto = p(ALTURA_OPCAO)
        y0 = y + p(2)
        escolhida = None if self.ajuste["colorize"] else self.faixa
        # Só Principal e as cores com bolinha; as faixas antigas (Vermelhos, Amarelos…) saíram da lista,
        # mas um ajuste antigo que use alguma delas continua funcionando
        visiveis = [0] + list(range(len(OPCOES), len(OPCOES_LISTA)))
        pintor.retangulo(x0, y0, x1, y0 + alto * len(visiveis) + p(8), p(4), cheio=CAMPO, borda=BORDA_CAMPO)
        divisa = round(y0 + p(4) + alto)
        pintor.traco([(x0 + p(6), divisa), (x1 - p(6), divisa)], SEPARADOR, p(1))
        for linha, i in enumerate(visiveis):
            nome = OPCOES_LISTA[i]
            k = i - len(OPCOES)
            ly = y0 + p(4) + linha * alto
            regiao = f"opcao{i}"
            self.regioes[regiao] = (x0, ly, x1, ly + alto)
            if i == escolhida or self.passando == regiao:
                pintor.retangulo(x0 + p(4), ly, x1 - p(4), ly + alto, p(3), cheio=LINHA_ESCOLHIDA if i == escolhida else PASSANDO)
            tx = x0 + p(9.6)
            if k >= 0:
                pintor.circulo(tx + p(5), ly + alto / 2, p(5.5), cheio=CORES_RAPIDAS[k][1], borda=BORDA_CARTAO, espessura=p(1.0))
                tx += p(16)
            pintor.texto(tx, ly + alto / 2, nome, REGULAR, p(12.0), TEXTO)

    def pintar(self):
        self.pintura = None
        imagem = self.renderizar()
        if imagem.size != self.tamanho_foto:
            self.foto = ImageTk.PhotoImage(imagem)
            self.tamanho_foto = imagem.size
            self.tela.configure(width=imagem.width, height=imagem.height)
            self.tela.itemconfigure(self.imagem_tela, image=self.foto)
        else:
            self.foto.paste(imagem)

    def _regiao(self, x, y):
        ordem = list(self.regioes) if not self.lista_aberta else [f"opcao{i}" for i in range(len(OPCOES_LISTA))]
        for nome in ordem:
            r = self.regioes.get(nome)
            if r and r[0] <= x <= r[2] and r[1] <= y <= r[3]:
                return nome
        return None

    def _mover(self, evento):
        nome = self._regiao(evento.x, evento.y)
        if nome != self.passando:
            self.passando = nome
            self.tela.configure(cursor="hand2" if nome in ("colorir", "visualizar") or (nome or "").startswith("rapida") else "sb_h_double_arrow" if nome and nome.startswith(("rotulo", "campo")) else "")
            self.pedir_pintura()

    def _saiu(self, _):
        if self.passando:
            self.passando = None
            self.pedir_pintura()

    def _apertar(self, evento):
        self.focus_force()
        self.tela.focus_set()
        nome = self._regiao(evento.x, evento.y)
        if self.lista_aberta:
            self.lista_aberta = False
            if nome and nome.startswith("opcao"):
                self.escolher_faixa(int(nome[5:]))
            self.pedir_pintura()
            return
        self.apertado = nome
        self._confirmar_edicao(sem_foco=not (nome and nome.startswith("campo")))
        if nome is None:
            self.pedir_pintura()
            return
        if nome == "barra":
            self._deslocamento = (evento.x_root - self.winfo_x(), evento.y_root - self.winfo_y())
        elif nome.startswith("trilha"):
            self._arrastar_trilha(int(nome[6:]), evento.x)
        elif nome.startswith(("rotulo", "campo")):
            i = int(nome[-1])
            self._arraste = (evento.x_root, self.valor(LINHAS[i][0]), False)
            if nome.startswith("campo"):
                self.foco, self.editando, self.selecionado = i, None, True
        elif nome == "espectro":
            self._pegar_alca(evento.x)
        self.pedir_pintura()

    def _arrastar(self, evento):
        nome = self.apertado
        if not nome:
            return
        if nome == "barra":
            self.geometry(f"+{evento.x_root - self._deslocamento[0]}+{evento.y_root - self._deslocamento[1]}")
        elif nome.startswith("trilha"):
            self._arrastar_trilha(int(nome[6:]), evento.x)
        elif nome.startswith(("rotulo", "campo")):
            i = int(nome[-1])
            x0, v0, _ = self._arraste
            if abs(evento.x_root - x0) > 2:
                self.foco, self.editando = None, None
                self.definir(LINHAS[i][0], v0 + (evento.x_root - x0))
        elif nome == "espectro":
            self._mover_alca(evento.x)

    def _soltar(self, evento):
        nome, self.apertado = self.apertado, None
        self.alca = None
        self.gravado = False
        if nome and self._regiao(evento.x, evento.y) == nome:
            if nome == "ok":
                self.confirmar()
                return
            if nome == "cancelar":
                self._clicar_cancelar()
                return
            if nome == "fechar":
                self.cancelar()
                return
            if nome == "lista":
                self.lista_aberta = True
            elif nome == "colorir":
                self.trocar_colorir()
            elif nome.startswith("rapida"):
                self.pintar_com_bolinha(int(nome[6:]))
        self.pedir_pintura()

    def pintar_com_bolinha(self, i):
        """Bolinha clicada: pinta a parte escolhida na hora; sem parte ainda, espera o clique numa."""
        if self.ao_pintar is None or self.ao_escolher_parte is None:
            return
        self.cor_pintada = i
        self.chave_fundo = None
        self.pedir_pintura()
        if self.ajuste.get("parte"):
            self._pintar_parte(i, self.ajuste["parte"])
        else:
            self.ao_escolher_parte(lambda parte: self._pintar_parte(i, parte))

    def escolher_parte_clicada(self, parte):
        """O app manda cada clique na imagem: o que já foi mexido na parte anterior fica, e a nova passa a mudar."""
        if parte is None:
            return
        if not cores.ajuste_e_neutro(self.ajuste):
            self._fixar_ajuste()
        self.ajuste = cores.ajuste_neutro()
        self.ajuste["parte"] = [float(parte[0]), float(parte[1])]
        self.faixa, self.foco, self.editando, self.cor_pintada = 0, None, None, None
        self.chave_fundo = None
        self._avisar()
        self.pedir_pintura()

    def _fixar_ajuste(self):
        """Grava na imagem o ajuste atual (com a parte dele); no Ctrl+Z vira um passo só."""
        ajuste = copy.deepcopy(self.ajuste)
        if self.ao_pintar(ajuste, ajuste.get("parte")):
            # As mudanças de barra dessa parte já estão na imagem: no lugar delas fica a pintada inteira
            self.desfeitos = [d for d in self.desfeitos if d == PINTURA] + [PINTURA]
            self.refeitos.clear()

    def _pintar_parte(self, i, parte):
        if not self.winfo_exists() or parte is None:
            return
        self.focus_force()
        self.tela.focus_set()
        # O que já foi mexido nas barras para essa parte vai junto antes da cor da bolinha
        if not cores.ajuste_e_neutro(self.ajuste):
            self._fixar_ajuste()
            self.ajuste = cores.ajuste_neutro()
        self.ajuste["parte"] = [float(parte[0]), float(parte[1])]
        self._avisar()
        nome, _, matiz, sat, luz = BOLINHAS[i]
        if nome in EFEITOS:
            pintou = self.ao_pintar(nome, parte)
        else:
            # Colorir só a parte: a cor nova com a luz e a sombra do desenho
            ajuste = cores.ajuste_neutro()
            ajuste.update(colorize=True, hue=float(matiz), saturation=float(sat), lightness=float(luz), parte=[float(parte[0]), float(parte[1])])
            pintou = self.ao_pintar(ajuste, parte)
        if pintou and self.ao_voltar_pintura is not None:
            # Entra na mesma fila do Ctrl+Z da janela, junto com as mudanças das barras
            self.desfeitos.append(PINTURA)
            self.refeitos.clear()

    def _com_preto_e_branco(self):
        return self.faixa == 0 and not self.ajuste["colorize"]

    def _arrastar_trilha(self, i, x):
        r = self.regioes[f"trilha{i}"]
        fracao = min(max((x - r[4]) / (r[5] - r[4]), 0.0), 1.0)
        chave = LINHAS[i][0]
        minimo, maximo = self.limites(chave)
        if chave == "hue" and self._com_preto_e_branco():
            self._arrastar_matiz_pb(fracao, minimo, maximo)
            return
        self.definir(chave, minimo + fracao * (maximo - minimo))

    def _arrastar_matiz_pb(self, fracao, minimo, maximo):
        """Nas pontas da Matiz: quanto mais para dentro do preto (ou do branco), mais a parte vai para ele."""
        if fracao < ZONA_PB:
            pb = -(ZONA_PB - fracao) / ZONA_PB
        elif fracao > 1 - ZONA_PB:
            pb = (fracao - (1 - ZONA_PB)) / ZONA_PB
        else:
            pb = 0.0
        antes = float(self.ajuste.get("pb", 0.0))
        if pb != 0 or antes != 0:
            self._lembrar()
            self.ajuste["pb"] = pb
            # Sem cor e mais escuro (ou mais claro); voltando para o arco-íris, as duas barras voltam ao zero
            self.ajuste["saturation"] = -100.0 * min(abs(pb) * 3, 1.0) if pb else 0.0
            self.ajuste["lightness"] = float(round(85.0 * pb))
            self._avisar()
        if pb == 0:
            self.definir("hue", minimo + (fracao - ZONA_PB) / (1 - 2 * ZONA_PB) * (maximo - minimo))
        self.pedir_pintura()

    def _pegar_alca(self, x):
        self.alca = None
        if not self._faixa_matiz():
            return
        x0, _, x1, _ = self.regioes["espectro"]
        b = self._limites_faixa()
        escala = self._escala()
        # Na barra de luz não há volta: 100% fica na ponta direita, não volta para o começo
        posicao = (lambda g: g / escala) if self._em_luz() else (lambda g: (g % escala) / escala)
        distancias = [abs(x0 + posicao(g) * (x1 - x0) - x) for g in b]
        perto = min(range(4), key=distancias.__getitem__)
        # Alças empilhadas (o 0% do preto, o 100% do branco): pega a que consegue andar para dentro da barra
        juntas = [k for k in range(4) if abs(distancias[k] - distancias[perto]) < 0.5]
        if len(juntas) > 1:
            na_ponta_direita = posicao(b[juntas[0]]) >= 0.999
            perto = min(juntas) if na_ponta_direita else max(juntas)
        if distancias[perto] < self.p(10):
            self.alca = perto

    def _mover_alca(self, x):
        if self.alca is None or not self._faixa_matiz():
            return
        x0, _, x1, _ = self.regioes["espectro"]
        escala = self._escala()
        valor = min(max((x - x0) / (x1 - x0) * escala, 0.0), escala)
        self._lembrar()
        faixa = self._origem()
        mover = cores.mover_limite_luz if self._em_luz() else cores.mover_limite
        faixa["bounds"] = [float(round(v)) for v in mover(faixa["bounds"], self.alca, valor)]
        self._avisar()
        self.pedir_pintura()

    def _confirmar_edicao(self, sem_foco=False):
        if self.foco is not None and self.editando is not None:
            try:
                self.definir(LINHAS[self.foco][0], float(self.editando.replace(",", ".")))
            except ValueError:
                pass
        self.editando = None
        self.gravado = False
        if sem_foco:
            self.foco = None

    def _tecla(self, evento):
        tecla = evento.keysym
        if evento.state & 4 and tecla in ("z", "Z", "y", "Y"):
            if tecla in ("z", "Z"):
                self.desfazer()
            else:
                self.refazer()
            return
        if tecla in ("Alt_L", "Alt_R"):
            self.alt = True
        elif tecla == "Escape":
            if self.lista_aberta:
                self.lista_aberta = False
            else:
                self.cancelar()
                return
        elif tecla in ("Return", "KP_Enter"):
            self.confirmar()
            return
        elif tecla in ("Tab", "ISO_Left_Tab"):
            self._confirmar_edicao()
            passo = -1 if evento.state & 1 else 1
            self.foco = ((self.foco if self.foco is not None else -passo if passo > 0 else 0) + passo) % 3
            self.editando, self.selecionado = None, True
        elif self.foco is not None:
            chave = LINHAS[self.foco][0]
            if tecla in ("Up", "Down"):
                self._confirmar_edicao()
                salto = 10 if evento.state & 1 else 1
                self.definir(chave, self.valor(chave) + (salto if tecla == "Up" else -salto))
                self.gravado = False
                self.selecionado = True
            elif tecla == "BackSpace":
                atual = "" if self.selecionado else (self.editando if self.editando is not None else f"{self.valor(chave):.0f}")
                self.editando, self.selecionado = atual[:-1], False
            elif evento.char and evento.char in "0123456789-,.":
                atual = "" if self.selecionado else (self.editando if self.editando is not None else f"{self.valor(chave):.0f}")
                self.editando, self.selecionado = atual + evento.char, False
                try:
                    self.definir(chave, float(self.editando.replace(",", ".")))
                except ValueError:
                    pass
        self.pedir_pintura()

    def _tecla_solta(self, evento):
        if evento.keysym in ("Alt_L", "Alt_R"):
            self.alt = False
            self.pedir_pintura()

    def _clicar_cancelar(self):
        if self.alt:
            self._lembrar()
            self.gravado = False
            self.ajuste = cores.ajuste_neutro()
            self.foco, self.editando = None, None
            self._avisar()
            self.pedir_pintura()
        else:
            self.cancelar()

    def trocar_colorir(self):
        self._lembrar()
        self.gravado = False
        ligado = not self.ajuste["colorize"]
        self.ajuste["colorize"] = ligado
        h = self.ajuste["hue"]
        if ligado:
            self.faixa = 0
            self.ajuste["hue"] = h % 360.0
            self.ajuste["saturation"] = max(self.ajuste["saturation"], 25.0)
        elif h > 180.0:
            self.ajuste["hue"] = h - 360.0
        self._avisar()
        self.pedir_pintura()

    def _avisar(self):
        if self.espera is None:
            self.espera = self.after(1, self._enviar)

    def _enviar(self):
        self.espera = None
        self.ao_mudar(self.ajuste if self.visualizar else None)

    def _fechar(self):
        for pendente in (self.espera, self.pintura):
            if pendente is not None:
                self.after_cancel(pendente)
        self.grab_release()
        self.destroy()

    def confirmar(self):
        # Um valor digitado e ainda não confirmado também entra
        self._confirmar_edicao()
        ajuste = self.ajuste
        self._fechar()
        self.ao_ok(ajuste)

    def cancelar(self):
        self._fechar()
        self.ao_cancelar()
