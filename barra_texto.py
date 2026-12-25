"""Barra de texto contextual, como a do Canva: aparece em cima da caixa de texto selecionada
(editando ou não) com fonte, tamanho, cor, estilos, alinhamento, espaçamento, opacidade,
duplicar e excluir. Também tem o painel "Inserir texto" (título, subtítulo e corpo)."""
import time
import tkinter as tk
from tkinter import colorchooser
from tkinter import font as tkfont

import paginas as pg
import tema
import texto as texto_modulo

BOTAO = 30
ALINHAR = ("esquerda", "centro", "direita")

# Estilos do painel Inserir texto (página de 1920 px, como as proporções do Canva)
ESTILOS = (
    ("titulo", "Adicionar título", ("Segoe UI Black", 20), {"texto": "Adicione um título", "tamanho": 128, "negrito": True, "largura": 1200}),
    ("subtitulo", "Adicionar subtítulo", ("Segoe UI Semibold", 14), {"texto": "Adicione um subtítulo", "tamanho": 72, "negrito": True, "largura": 900}),
)
LISTAS = ("", "marcadores", "numeros")


class BotaoIcone(tk.Canvas):
    """Botãozinho desenhado no canvas: acende ao passar o mouse e fica roxo quando ligado."""

    def __init__(self, pai, desenho, acao, dica=None, largura=BOTAO):
        super().__init__(pai, width=largura, height=BOTAO, bg=tema.CARD, highlightthickness=0, cursor="hand2")
        self.desenho, self.acao, self.ligado, self.dentro = desenho, acao, False, False
        self.bind("<Enter>", lambda _e: self._estado(True))
        self.bind("<Leave>", lambda _e: self._estado(False))
        self.bind("<ButtonRelease-1>", lambda e: self.acao() if 0 <= e.x < self.winfo_width() and 0 <= e.y < BOTAO else None)
        self.dica = dica
        self.pintar()

    def _estado(self, dentro):
        self.dentro = dentro
        self.pintar()

    def pintar(self):
        self.delete("all")
        w = int(self.cget("width"))
        fundo = tema.DESTAQUE if self.ligado else (tema.PASSANDO if self.dentro else tema.CARD)
        tema.arredondado(self, 1, 1, w - 1, BOTAO - 1, 7, fill=fundo, outline="")
        self.desenho(self, w, "#ffffff" if self.ligado else tema.TEXTO)


def _linhas(alinhamento):
    def desenhar(c, w, cor):
        for i, comprimento in enumerate((16, 10, 16, 10)):
            y = 9 + i * 4
            x0 = {"esquerda": w / 2 - 8, "centro": w / 2 - comprimento / 2, "direita": w / 2 + 8 - comprimento}[alinhamento]
            c.create_line(x0, y, x0 + comprimento, y, fill=cor, width=2)
    return desenhar


def _letra(texto, fonte, sublinhar=False):
    def desenhar(c, w, cor):
        c.create_text(w / 2, BOTAO / 2, text=texto, fill=cor, font=fonte)
        if sublinhar:
            c.create_line(w / 2 - 6, BOTAO / 2 + 9, w / 2 + 6, BOTAO / 2 + 9, fill=cor, width=2)
    return desenhar


def _lista(tipo):
    """Ícone do botão de tópicos: bolinhas (ou 1/2/3) com tracinhos, como no Canva."""
    def desenhar(c, w, cor):
        for i in range(3):
            y = 9 + i * 6
            if tipo == "numeros":
                c.create_text(w / 2 - 6, y, text=str(i + 1), fill=cor, font=("Segoe UI", 6, "bold"))
            else:
                c.create_oval(w / 2 - 8, y - 1.5, w / 2 - 5, y + 1.5, fill=cor, outline=cor)
            c.create_line(w / 2 - 2, y, w / 2 + 8, y, fill=cor, width=2)
    return desenhar


def _espacamento(c, w, cor):
    c.create_text(w / 2 + 3, BOTAO / 2, text="A", fill=cor, font=("Segoe UI Semibold", 10))
    c.create_line(w / 2 - 8, 8, w / 2 - 8, 22, fill=cor, width=1.5, arrow="both", arrowshape=(4, 4, 2))


def _opacidade(c, w, cor):
    x0, y0 = w / 2 - 7, BOTAO / 2 - 7
    for i in range(4):
        for j in range(4):
            if (i + j) % 2 == 0:
                c.create_rectangle(x0 + i * 3.5, y0 + j * 3.5, x0 + (i + 1) * 3.5, y0 + (j + 1) * 3.5, fill=cor, outline="")
    c.create_rectangle(x0, y0, x0 + 14, y0 + 14, outline=cor)


def _duplicar(c, w, cor):
    c.create_rectangle(w / 2 - 6, 10, w / 2 + 4, 20, outline=cor, width=1.5)
    c.create_rectangle(w / 2 - 3, 7, w / 2 + 7, 17, outline=cor, width=1.5, fill=tema.CARD)


def _lixeira(c, w, cor):
    m = w / 2
    c.create_line(m - 7, 9, m + 7, 9, fill=cor, width=1.5)
    c.create_line(m - 2, 7, m + 2, 7, fill=cor, width=1.5)
    c.create_polygon(m - 5, 11, m + 5, 11, m + 4, 22, m - 4, 22, outline=cor, fill="", width=1.5)


class BarraTexto:
    def __init__(self, app):
        self.app = app
        self.tela = app.tela
        self.el = None
        self.frame = None
        self.popup = None
        self.painel_inserir = None
        self._ultimo_guardar = (None, 0.0)
        self._espera = None
        self.ancora_inserir = None
        # Clicar fora do painel Inserir texto (em qualquer lugar do app) fecha ele
        app.raiz.bind("<Button-1>", self._clique_fora_inserir, add="+")

    # ------------------------------------------------------------------ construção

    def _construir(self):
        f = tk.Frame(self.tela, bg=tema.CARD, padx=6, pady=5, highlightthickness=1, highlightbackground=tema.BORDA)
        self.frame = f
        self.botao_fonte = tk.Label(f, text="Inter", bg=tema.PAINEL, fg=tema.TEXTO, padx=10, pady=5, cursor="hand2",
                                    font=("Segoe UI", 9), width=14, anchor="w", highlightthickness=1,
                                    highlightbackground=tema.BORDA)
        self.botao_fonte.pack(side="left", padx=(0, 6))
        self.botao_fonte.bind("<Button-1>", lambda _e: self._escolher_fonte())

        tamanho = tk.Frame(f, bg=tema.PAINEL, highlightthickness=1, highlightbackground=tema.BORDA)
        tamanho.pack(side="left", padx=(0, 6))
        BotaoIcone(tamanho, _letra("−", ("Segoe UI", 11)), lambda: self._passo_tamanho(-1), largura=24).pack(side="left")
        self.var_tamanho = tk.StringVar()
        caixa = tk.Entry(tamanho, textvariable=self.var_tamanho, width=4, justify="center", bg=tema.PAINEL, fg=tema.TEXTO,
                         insertbackground=tema.TEXTO, relief="flat", font=("Segoe UI", 10))
        caixa.pack(side="left", ipady=4)
        caixa.bind("<Return>", lambda _e: self._tamanho_digitado())
        caixa.bind("<FocusOut>", lambda _e: self._tamanho_digitado())
        caixa.bind("<Escape>", lambda _e: self._devolver_foco())
        self.caixa_tamanho = caixa
        BotaoIcone(tamanho, _letra("+", ("Segoe UI", 11)), lambda: self._passo_tamanho(1), largura=24).pack(side="left")

        self.botao_cor = BotaoIcone(f, self._desenho_cor, self._escolher_cor)
        self.botao_cor.pack(side="left", padx=(0, 4))
        self.estilos = {
            "negrito": BotaoIcone(f, _letra("B", ("Segoe UI", 11, "bold")), lambda: self.alternar("negrito")),
            "italico": BotaoIcone(f, _letra("I", ("Georgia", 11, "italic")), lambda: self.alternar("italico")),
            "sublinhado": BotaoIcone(f, _letra("U", ("Segoe UI", 10), True), lambda: self.alternar("sublinhado")),
        }
        for botao in self.estilos.values():
            botao.pack(side="left", padx=(0, 2))
        self.botao_alinhar = BotaoIcone(f, _linhas("centro"), self._proximo_alinhamento)
        self.botao_alinhar.pack(side="left", padx=(4, 2))
        self.botao_lista = BotaoIcone(f, _lista("marcadores"), self._proxima_lista)
        self.botao_lista.pack(side="left", padx=(0, 2))
        BotaoIcone(f, _espacamento, self._popup_espacamento).pack(side="left", padx=(0, 2))
        BotaoIcone(f, _opacidade, self._popup_opacidade).pack(side="left", padx=(0, 2))
        tk.Frame(f, bg=tema.BORDA, width=1).pack(side="left", fill="y", padx=5, pady=3)
        BotaoIcone(f, _duplicar, self._duplicar).pack(side="left", padx=(0, 2))
        BotaoIcone(f, _lixeira, self._excluir).pack(side="left")

    def _desenho_cor(self, c, w, _cor):
        cor = self.el["texto"]["cor"] if self.el is not None else "#111111"
        c.create_text(w / 2, 12, text="A", fill=tema.TEXTO, font=("Segoe UI Semibold", 10))
        c.create_rectangle(w / 2 - 8, 20, w / 2 + 8, 24, fill=cor, outline=tema.BORDA)

    # ------------------------------------------------------------------ mostrar / esconder

    def mostrar(self, el):
        if self.frame is None:
            self._construir()
        if el is not self.el:
            self.fechar_popup()
        self.el = el
        self._atualizar()
        self.posicionar()

    def esconder(self):
        self.fechar_popup()
        self.el = None
        if self.frame is not None:
            self.frame.place_forget()

    def visivel(self):
        return self.frame is not None and self.el is not None and self.frame.winfo_ismapped()

    def posicionar(self):
        if self.frame is None or self.el is None:
            return
        app = self.app
        pontos = [app._para_tela(*c) for c in pg.cantos(self.el)]
        topo = min(p[1] for p in pontos)
        base = max(p[1] for p in pontos)
        meio = (min(p[0] for p in pontos) + max(p[0] for p in pontos)) / 2
        self.frame.update_idletasks()
        w, h = self.frame.winfo_reqwidth(), self.frame.winfo_reqheight()
        y = topo - h - 16
        if y < 4:
            y = base + 44   # embaixo, passando da alça de girar
        y = min(max(y, 4), max(self.tela.winfo_height() - h - 4, 4))
        x = min(max(meio - w / 2, 4), max(self.tela.winfo_width() - w - 4, 4))
        self.frame.place(x=x, y=y)
        self.frame.lift()
        if self.popup is not None:
            self.popup.place(x=min(max(x + w - self.popup.winfo_reqwidth(), 4), max(self.tela.winfo_width() - self.popup.winfo_reqwidth() - 4, 4)),
                             y=y + h + 4)
            self.popup.lift()

    def _atualizar(self):
        p = texto_modulo.normalizar_params(self.el["texto"])
        self.botao_fonte.configure(text=p["familia"])
        if self.caixa_tamanho.focus_get() is not self.caixa_tamanho:
            self.var_tamanho.set(str(p["tamanho"]))
        for chave, botao in self.estilos.items():
            botao.ligado = p[chave]
            botao.pintar()
        self.botao_alinhar.desenho = _linhas(p["alinhamento"])
        self.botao_alinhar.pintar()
        self.botao_lista.desenho = _lista(p["lista"] or "marcadores")
        self.botao_lista.ligado = bool(p["lista"])
        self.botao_lista.pintar()
        self.botao_cor.pintar()

    # ------------------------------------------------------------------ aplicar

    def aplicar(self, chave_guardar=None, **mudancas):
        el = self.el
        if el is None:
            return
        app = self.app
        editor = app.edicao_texto
        if editor is not None and editor.elemento is el:
            editor.aplicar(**mudancas)
        else:
            # Várias mudanças seguidas no mesmo controle (arrastar a régua) viram um Desfazer só
            chave = chave_guardar or tuple(sorted(mudancas))
            agora = time.monotonic()
            if self._ultimo_guardar[0] != chave or agora - self._ultimo_guardar[1] > 1.2:
                app._guardar()
            self._ultimo_guardar = (chave, agora)
            el["texto"] = texto_modulo.normalizar_params(dict(el["texto"], **mudancas))
            pg.montar_texto(el)
            app.pagina["mini"] = None
            app.camadas = None
            app.pedir_salvamento()
            app.pedir_desenho()
        if {"familia", "tamanho", "cor"} & set(mudancas):
            app.lembrar_estilo_texto(el["texto"])
        self._atualizar()
        self.posicionar()

    def alternar(self, chave):
        if self.el is not None:
            self.aplicar(**{chave: not self.el["texto"].get(chave, False)})

    def _devolver_foco(self):
        editor = self.app.edicao_texto
        (editor.editor if editor is not None and editor.editor is not None else self.tela).focus_set()

    def _proximo_alinhamento(self):
        atual = self.el["texto"].get("alinhamento", "centro")
        self.aplicar(alinhamento=ALINHAR[(ALINHAR.index(atual) + 1) % 3] if atual in ALINHAR else "esquerda")

    def _proxima_lista(self):
        atual = self.el["texto"].get("lista", "")
        self.aplicar(lista=LISTAS[(LISTAS.index(atual) + 1) % 3] if atual in LISTAS else "marcadores")

    def _passo_tamanho(self, direcao):
        atual = int(self.el["texto"]["tamanho"])
        passo = 1 if atual < 20 else 2 if atual < 60 else 4 if atual < 140 else 8
        self.aplicar(chave_guardar="tamanho", tamanho=max(atual + direcao * passo, 4))

    def _tamanho_digitado(self):
        if self.el is None:
            return
        try:
            tamanho = int(float(self.var_tamanho.get().replace(",", ".")))
        except ValueError:
            self.var_tamanho.set(str(self.el["texto"]["tamanho"]))
            return
        if tamanho != self.el["texto"]["tamanho"]:
            self.aplicar(tamanho=min(max(tamanho, 4), 800))
        self._devolver_foco()

    CORES_RAPIDAS = ("#000000", "#ffffff", "#545454", "#a6a6a6", "#ff3131", "#ff914d", "#ffde59", "#7ed957",
                     "#00bf63", "#5ce1e6", "#38b6ff", "#004aad", "#8c52ff", "#cb6ce6", "#ff66c4", "#8b4513")

    def _escolher_cor(self):
        """Paletinha como no Canva: clica numa bolinha e a cor muda na hora; '+' abre todas as cores."""
        if getattr(self, "_paleta", None) is not None and self._paleta.winfo_exists():
            self._paleta.destroy()
            self._paleta = None
            return
        janela = tk.Toplevel(self.app.raiz, bg=tema.CARD, highlightthickness=1, highlightbackground=tema.BORDA)
        janela.overrideredirect(True)
        self._paleta = janela
        atual = (self.el["texto"]["cor"] if self.el is not None else "").lower()
        lado = 26

        def escolher(cor):
            self.aplicar(cor=cor)
            fechar()

        def fechar(_e=None):
            if janela.winfo_exists():
                janela.destroy()
            self._paleta = None
            self._devolver_foco()

        def mais():
            fechar()
            cor = colorchooser.askcolor(color=atual or "#000000", parent=self.app.raiz, title="Cor do texto")[1]
            if cor:
                self.aplicar(cor=cor.lower())
            self._devolver_foco()

        for i, cor in enumerate(self.CORES_RAPIDAS + ("+",)):
            c = tk.Canvas(janela, width=lado, height=lado, bg=tema.CARD, highlightthickness=0, cursor="hand2")
            c.grid(row=i // 9, column=i % 9, padx=3, pady=3)
            if cor == "+":
                c.create_oval(2, 2, lado - 2, lado - 2, outline=tema.TEXTO, width=1.5)
                c.create_text(lado / 2, lado / 2, text="+", fill=tema.TEXTO, font=("Segoe UI Semibold", 11))
                c.bind("<Button-1>", lambda _e: mais())
            else:
                if cor == atual:
                    c.create_oval(1, 1, lado - 1, lado - 1, outline=tema.DESTAQUE, width=2)
                c.create_oval(4, 4, lado - 4, lado - 4, fill=cor, outline=tema.BORDA)
                c.bind("<Button-1>", lambda _e, k=cor: escolher(k))
        janela.update_idletasks()
        b = self.botao_cor
        janela.geometry(f"+{b.winfo_rootx()}+{b.winfo_rooty() - janela.winfo_height() - 6}")
        janela.bind("<Escape>", fechar)
        janela.bind("<FocusOut>", lambda _e: janela.after(150, lambda: janela.winfo_exists() and janela.focus_get() is None and fechar()))
        janela.focus_set()

    def _escolher_fonte(self):
        menu = tk.Menu(self.frame, **tema.estilo_menu())
        disponiveis = set(tkfont.families(self.app.raiz))
        for i, familia in enumerate(texto_modulo.fontes()):
            fonte = (familia if familia in disponiveis else "Segoe UI", 10)
            menu.add_command(label=familia, font=fonte, command=lambda f=familia: (self.aplicar(familia=f), self._devolver_foco()),
                             columnbreak=1 if i and i % 30 == 0 else 0)
        menu.tk_popup(self.botao_fonte.winfo_rootx(), self.botao_fonte.winfo_rooty() + self.botao_fonte.winfo_height() + 2)

    def _duplicar(self):
        self.app._terminar_edicao_texto()
        self.app.duplicar()

    def _excluir(self):
        app = self.app
        editor = app.edicao_texto
        if editor is not None:
            editor.destruir_widgets()
            app.edicao_texto = None
        app.excluir()

    # ------------------------------------------------------------------ popups (réguas)

    def fechar_popup(self):
        if self.popup is not None:
            self.popup.destroy()
            self.popup = None

    def _abrir_popup(self, linhas):
        """`linhas`: (rótulo, de, até, passo, chave, valor_de, valor_para)."""
        mesmo = self.popup is not None and getattr(self.popup, "linhas", None) == [l[4] for l in linhas]
        self.fechar_popup()
        if mesmo:
            return   # clicar de novo no mesmo botão fecha a régua
        pop = tk.Frame(self.tela, bg=tema.CARD, padx=12, pady=10, highlightthickness=1, highlightbackground=tema.BORDA)
        for rotulo, de, ate, passo, chave, ler, gravar in linhas:
            tk.Label(pop, text=rotulo, bg=tema.CARD, fg=tema.APAGADO, font=("Segoe UI", 9)).pack(anchor="w")
            var = tk.DoubleVar(value=ler(self.el["texto"][chave]))
            escala = tk.Scale(pop, from_=de, to=ate, resolution=passo, orient="horizontal", length=220, variable=var,
                              bg=tema.CARD, fg=tema.TEXTO, troughcolor=tema.BORDA, highlightthickness=0, bd=0,
                              sliderrelief="flat", activebackground=tema.DESTAQUE, font=("Segoe UI", 8))
            escala.configure(command=lambda _v, c=chave, g=gravar, v=var: self._regua(c, g(v.get())))
            escala.pack(anchor="w", pady=(0, 6))
        pop.linhas = [l[4] for l in linhas]
        self.popup = pop
        self.posicionar()

    def _regua(self, chave, valor):
        if self._espera is not None:
            self.app.raiz.after_cancel(self._espera)
        self._espera = self.app.raiz.after(25, lambda: self._aplicar_regua(chave, valor))

    def _aplicar_regua(self, chave, valor):
        self._espera = None
        if self.el is not None and self.el["texto"].get(chave) != valor:
            self.aplicar(chave_guardar=chave, **{chave: valor})

    def _popup_espacamento(self):
        self._abrir_popup((
            ("Espaçamento entre letras", -200, 800, 10, "espacamento", lambda v: v, lambda v: int(v)),
            ("Espaçamento entre linhas", 0.5, 3.0, 0.05, "entrelinha", lambda v: v, lambda v: round(v, 2)),
        ))

    def _popup_opacidade(self):
        self._abrir_popup((
            ("Opacidade (%)", 0, 100, 1, "opacidade", lambda v: v, lambda v: int(v)),
        ))

    # ------------------------------------------------------------------ painel Inserir texto

    def abrir_inserir(self, ancora):
        """Painel que desce do botão T: clicar num estilo já cria a caixa e some."""
        if self.painel_inserir is not None:
            self.fechar_inserir()
            return
        app = self.app
        janela = tk.Toplevel(app.raiz, bg=tema.BORDA, padx=1, pady=1)
        janela.overrideredirect(True)
        janela.attributes("-topmost", True)
        corpo = tk.Frame(janela, bg=tema.CARD, padx=10, pady=10)
        corpo.pack(fill="both", expand=True)
        tk.Label(corpo, text="Inserir texto", bg=tema.CARD, fg=tema.APAGADO, font=("Segoe UI", 9)).pack(anchor="w", pady=(0, 6))
        for chave, rotulo, fonte, _p in ESTILOS:
            item = tk.Label(corpo, text=rotulo, bg=tema.PAINEL, fg=tema.TEXTO, font=fonte, anchor="w", padx=14, pady=8,
                            cursor="hand2", width=19 if chave != "titulo" else 15)
            item.pack(fill="x", pady=3)
            item.bind("<Enter>", lambda _e, w=item: w.configure(bg=tema.PASSANDO))
            item.bind("<Leave>", lambda _e, w=item: w.configure(bg=tema.PAINEL))
            item.bind("<Button-1>", lambda _e, c=chave: self._inserir(c))
        tk.Label(corpo, text="ou clique na página para criar uma caixa ali", bg=tema.CARD, fg=tema.APAGADO,
                 font=("Segoe UI", 8)).pack(anchor="w", pady=(6, 0))
        janela.update_idletasks()
        x = ancora.winfo_rootx() + ancora.winfo_width() - janela.winfo_reqwidth()
        y = ancora.winfo_rooty() + ancora.winfo_height() + 6
        janela.geometry(f"+{max(x, 0)}+{y}")
        janela.bind("<Escape>", lambda _e: self.fechar_inserir())
        self.painel_inserir = janela
        self.ancora_inserir = ancora

    def _clique_fora_inserir(self, evento):
        janela = self.painel_inserir
        if janela is None:
            return
        nome = str(evento.widget)
        if nome.startswith(str(janela)) or (self.ancora_inserir is not None and nome.startswith(str(self.ancora_inserir))):
            return   # o próprio botão T fecha pelo comando dele
        # O clique na página continua valendo (cria a caixa onde clicou); só o painel some
        self.fechar_inserir(sair_do_modo=False)

    def fechar_inserir(self, sair_do_modo=True):
        janela, self.painel_inserir = self.painel_inserir, None
        if janela is not None:
            janela.destroy()
        if sair_do_modo and self.app.modo_texto is not None:
            self.app.modo_texto = None
            self.tela.configure(cursor="")
            self.app.cursor_atual = ""

    def _inserir(self, chave):
        params = next(p for c, _r, _f, p in ESTILOS if c == chave)
        self.fechar_inserir()
        params = dict(params)
        salvo = self.app._ultimo_estilo_texto()
        if chave == "subtitulo":
            params.pop("tamanho", None)   # subtítulo usa o último tamanho usado (se houver)
        if "largura" in salvo:
            params.pop("largura", None)   # título e subtítulo usam a última largura de caixa
        self.app.inserir_texto_estilo(params)
