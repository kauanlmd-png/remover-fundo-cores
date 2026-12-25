"""Edição de caixas de texto direto na página, no estilo Canva.

O Tkinter não tem um campo de texto transparente para colocar por cima do canvas.
Por isso o editor usa um Text escondido só como "buffer" (teclas, colar, desfazer) e
desenha tudo no canvas: o texto (a mesma imagem que vai para o PNG/PDF), o cursor e a
seleção. Cursor, cliques e seleção usam o layout de texto.py, então caem exatamente
nas letras que aparecem na tela.
"""
import re
import tkinter as tk

from PIL import ImageTk

import paginas as pg
import tema
import texto as texto_modulo

COR_SELECAO = "#9cc3ff"
PLACEHOLDERS = {"Adicione um título", "Adicione um subtítulo", "Adicione um texto"}


class EditorTexto:
    """Edita um elemento de texto. O App chama iniciar/terminar e repassa cliques."""

    def __init__(self, app, elemento, criando=False):
        self.app = app
        self.tela = app.tela
        self.elemento = elemento
        self.criando = criando
        self.destruido = False
        self.item_texto = None
        self.item_cursor = None
        self.foto = None
        self.cursor_visivel = True
        self.blink = None
        self.atualizacao = 0
        self.editor = None
        self.lay = None
        self.ancora = 0

    @property
    def params(self):
        return self.elemento["texto"]

    # ------------------------------------------------------------------ ciclo de vida

    def iniciar(self):
        el = self.elemento
        el["texto"] = texto_modulo.normalizar_params(el.get("texto"))
        self.editor = tk.Text(self.tela, wrap="none", undo=True, maxundo=200, autoseparators=True,
                              bd=0, highlightthickness=0, width=4, height=1)
        self.editor.place(x=-4000, y=-4000)
        self.editor.insert("1.0", el["texto"].get("texto", ""))
        self.editor.edit_reset()
        self.editor.edit_modified(False)
        e = self.editor
        e.bind("<<Modified>>", self._agendar_conteudo)
        e.bind("<KeyRelease>", self._agendar_conteudo)
        e.bind("<Escape>", self._esc)
        # Texto de exemplo ("Adicione um título"...): some na primeira tecla digitada
        self.placeholder = el["texto"].get("texto", "") in PLACEHOLDERS
        e.bind("<KeyPress>", self._limpar_placeholder, add="+")
        teclas = {
            "<Control-z>": self._desfazer, "<Control-Z>": self._desfazer,
            "<Control-y>": self._refazer, "<Control-Y>": self._refazer,
            "<Control-a>": self._selecionar_tudo, "<Control-A>": self._selecionar_tudo,
            "<Control-c>": self._copiar, "<Control-C>": self._copiar,
            "<Control-x>": self._cortar, "<Control-X>": self._cortar,
            "<Control-v>": self._colar, "<Control-V>": self._colar,
            "<Control-d>": lambda _e: "break", "<Control-D>": lambda _e: "break",
            "<Control-b>": lambda _e: self._atalho_estilo("negrito"), "<Control-B>": lambda _e: self._atalho_estilo("negrito"),
            "<Control-i>": lambda _e: self._atalho_estilo("italico"), "<Control-I>": lambda _e: self._atalho_estilo("italico"),
            "<Control-u>": lambda _e: self._atalho_estilo("sublinhado"), "<Control-U>": lambda _e: self._atalho_estilo("sublinhado"),
            "<Tab>": lambda _e: "break",
        }
        for tecla, acao in teclas.items():
            e.bind(tecla, acao)
        for tecla, direcao in (("Up", -1), ("Down", 1)):
            e.bind(f"<{tecla}>", lambda _e, d=direcao: self._vertical(d, False))
            e.bind(f"<Shift-{tecla}>", lambda _e, d=direcao: self._vertical(d, True))
        for tecla, direcao in (("Left", -1), ("Right", 1)):
            e.bind(f"<{tecla}>", lambda _e, d=direcao: self._horizontal(d, False))
            e.bind(f"<Shift-{tecla}>", lambda _e, d=direcao: self._horizontal(d, True))
        for tecla, fim in (("Home", False), ("End", True)):
            e.bind(f"<{tecla}>", lambda _e, f=fim: self._ponta_linha(f, False))
            e.bind(f"<Shift-{tecla}>", lambda _e, f=fim: self._ponta_linha(f, True))
        self._refazer_layout()
        # A página passa a ser desenhada sem este texto: quem aparece é a prévia ao vivo
        self.app.desenhar()
        e.focus_set()
        e.mark_set("insert", "end-1c")
        self.ancora = self._off("insert")
        self._atualizar_cursor()
        self._piscar_cursor()

    def _limpar_placeholder(self, evento):
        if not getattr(self, "placeholder", False) or self.editor is None:
            return
        apagar = evento.keysym in ("BackSpace", "Delete")
        digitou = bool(evento.char) and evento.char.isprintable() and not (evento.state & 0x4)
        if apagar or digitou:
            self.placeholder = False
            self.editor.tag_remove("sel", "1.0", "end")
            self.editor.delete("1.0", "end")
            self.editor.mark_set("insert", "1.0")
            self.ancora = 0
            if apagar:
                self._agendar_conteudo()
                return "break"

    def destruir_widgets(self):
        if self.destruido:
            return
        self.destruido = True
        if self.blink is not None:
            self.app.raiz.after_cancel(self.blink)
            self.blink = None
        if self.editor is not None:
            self.editor.destroy()
        self.editor = None
        self.tela.delete("texto_edicao")

    def terminar(self):
        if self.destruido:
            return
        app, el = self.app, self.elemento
        conteudo = self.editor.get("1.0", "end-1c") if self.editor is not None else el["texto"].get("texto", "")
        el["texto"]["texto"] = conteudo
        self.destruir_widgets()
        if app.edicao_texto is self:
            app.edicao_texto = None
        app.tela.focus_set()
        if not conteudo.strip():
            app.pagina["elementos"] = [e for e in app.pagina["elementos"] if e is not el]
            app.selecionado = None
            app._mudou_imagem()
            app.avisar("Texto vazio removido.")
            return
        pg.montar_texto(el)
        app.pagina["mini"] = None
        app.camadas = None
        app._atualizar_controles()
        app.desenhar()
        app.desenhar_faixa()
        app.pedir_salvamento()
        app.avisar("Texto pronto. Duplo clique (ou clique de novo nele) edita; Ctrl+Z desfaz.", tema.VERDE)

    def recriar_itens(self):
        """A tela inteira foi redesenhada por baixo; volta com a prévia por cima."""
        if self.destruido:
            return
        self.item_texto = self.item_cursor = None
        self._pintar_overlay()

    def aplicar(self, **mudancas):
        if self.destruido:
            return
        el = self.elemento
        el["texto"].update(mudancas)
        el["texto"]["texto"] = self.editor.get("1.0", "end-1c")
        self._refazer_layout()
        self._pintar_overlay()
        self.app.pagina["mini"] = None
        self.app.pedir_salvamento()
        self.editor.focus_set()

    # ------------------------------------------------------------------ cliques do App

    def clicou(self, x_tela, y_tela, estender=False):
        """Clique dentro da caixa: posiciona o cursor (Shift estende a seleção). Devolve se tratou."""
        if self.destruido:
            return False
        px, py = self.app._para_pagina(x_tela, y_tela)
        if not pg.dentro(self.elemento, px, py, so_caixa=True):
            return False
        off = self._off_em(x_tela, y_tela)
        if estender:
            self._selecionar(self.ancora, off)
        else:
            self.ancora = off
            self._selecionar(off, off)
        self.editor.focus_set()
        return True

    def arrastou(self, x_tela, y_tela):
        """Arrastar com o botão apertado seleciona letras, como num editor de verdade."""
        if self.destruido:
            return
        self._selecionar(self.ancora, self._off_em(x_tela, y_tela))

    def duplo(self, x_tela, y_tela):
        """Duplo clique seleciona a palavra."""
        if self.destruido:
            return
        conteudo = self.editor.get("1.0", "end-1c")
        off = self._off_em(x_tela, y_tela)
        a = b = off
        while a > 0 and re.match(r"\w", conteudo[a - 1]):
            a -= 1
        while b < len(conteudo) and re.match(r"\w", conteudo[b]):
            b += 1
        if a == b and b < len(conteudo):
            b += 1
        self.ancora = a
        self._selecionar(a, b)

    def triplo(self, x_tela, y_tela):
        """Triplo clique seleciona o parágrafo."""
        if self.destruido:
            return
        conteudo = self.editor.get("1.0", "end-1c")
        off = self._off_em(x_tela, y_tela)
        a = conteudo.rfind("\n", 0, off) + 1
        b = conteudo.find("\n", off)
        b = len(conteudo) if b < 0 else b
        self.ancora = a
        self._selecionar(a, b)

    def selecionar_tudo(self):
        self._selecionar_tudo()

    # ------------------------------------------------------------------ layout e coordenadas

    def _refazer_layout(self):
        pg.montar_texto(self.elemento)
        self.lay = texto_modulo.layout_caixa(self.params)

    def _off(self, indice):
        return len(self.editor.get("1.0", indice))

    @staticmethod
    def _indice(off):
        return f"1.0 + {max(int(off), 0)} chars"

    def _local_para_tela(self, u, v):
        el = self.elemento
        w, h = el["imagem"].size
        # Itálico "falso" inclina cada linha: o ponto anda junto com a letra
        u += texto_modulo.desvio_italico(self.lay, v)
        px, py = pg.ponto_local(el, u - w / 2, v - h / 2)
        return self.app._para_tela(px, py)

    def _tela_para_local(self, x, y):
        el = self.elemento
        u, v = pg.para_local(el, *self.app._para_pagina(x, y))
        return u - texto_modulo.desvio_italico(self.lay, v), v

    def _linha_de(self, off):
        linhas = self.lay["linhas"]
        for i, linha in enumerate(linhas):
            if linha["inicio"] <= off <= linha["fim"]:
                return i
        return len(linhas) - 1

    def _x_de(self, off):
        linha = self.lay["linhas"][self._linha_de(off)]
        col = min(max(off - linha["inicio"], 0), len(linha["xs"]) - 1)
        return linha["x0"] + linha["xs"][col]

    def _off_na_linha(self, i, u):
        linha = self.lay["linhas"][i]
        xs = linha["xs"]
        alvo = u - linha["x0"]
        melhor = min(range(len(xs)), key=lambda k: abs(xs[k] - alvo))
        return linha["inicio"] + melhor

    def _off_em(self, x_tela, y_tela):
        u, v = self._tela_para_local(x_tela, y_tela)
        lay = self.lay
        i = int((v - lay["margem"]) // max(lay["altura_linha"], 1))
        i = min(max(i, 0), len(lay["linhas"]) - 1)
        return self._off_na_linha(i, u)

    # ------------------------------------------------------------------ desenho

    def _pintar_overlay(self):
        if self.destruido:
            return
        app, el = self.app, self.elemento
        imagem = pg.transformada(el["imagem"], el["escala"] * app.fator, el["angulo"])
        self.foto = ImageTk.PhotoImage(imagem)
        cx, cy = app._para_tela(el["x"], el["y"])
        x, y = round(cx - imagem.width / 2), round(cy - imagem.height / 2)
        if self.item_texto is None:
            self.item_texto = self.tela.create_image(x, y, image=self.foto, anchor="nw", tags=("texto_edicao",))
        else:
            self.tela.itemconfigure(self.item_texto, image=self.foto)
            self.tela.coords(self.item_texto, x, y)
        if app.selecionado is el and app.isolar is None:
            app._desenhar_selecao()
        self.tela.tag_raise(self.item_texto)
        self.tela.tag_raise("selecao")
        self._atualizar_cursor()

    def _quad(self, u0, v0, u1, v1):
        return [v for c in ((u0, v0), (u1, v0), (u1, v1), (u0, v1)) for v in self._local_para_tela(*c)]

    def _pintar_selecao(self):
        self.tela.delete("texto_sel")
        try:
            a, b = self._off("sel.first"), self._off("sel.last")
        except tk.TclError:
            return
        lay = self.lay
        altura = lay["ascendente"] + lay["descendente"]
        meio_espaco = self.params["tamanho"] * 0.25
        for linha in lay["linhas"]:
            s, e = max(a, linha["inicio"]), min(b, linha["fim"])
            continua = b > linha["fim"]
            if s > e or (s == e and not continua) or a > linha["fim"] or b < linha["inicio"]:
                continue
            x0 = linha["x0"] + linha["xs"][s - linha["inicio"]]
            x1 = linha["x0"] + linha["xs"][e - linha["inicio"]] + (meio_espaco if continua else 0)
            self.tela.create_polygon(*self._quad(x0, linha["y"], x1, linha["y"] + altura), fill=COR_SELECAO,
                                     outline="", tags=("texto_edicao", "texto_sel"))
        if self.item_texto is not None:
            self.tela.tag_lower("texto_sel", self.item_texto)

    def _atualizar_cursor(self):
        if self.destruido or self.lay is None:
            return
        self._pintar_selecao()
        off = self._off("insert")
        linha = self.lay["linhas"][self._linha_de(off)]
        u = self._x_de(off)
        altura = self.lay["ascendente"] + self.lay["descendente"]
        x0, y0 = self._local_para_tela(u, linha["y"])
        x1, y1 = self._local_para_tela(u, linha["y"] + altura)
        tem_selecao = bool(self.editor.tag_ranges("sel"))
        if self.item_cursor is None:
            self.item_cursor = self.tela.create_line(x0, y0, x1, y1, fill=tema.DESTAQUE, width=2, tags=("texto_edicao",))
        else:
            self.tela.coords(self.item_cursor, x0, y0, x1, y1)
        self.tela.itemconfigure(self.item_cursor, state="hidden" if tem_selecao else "normal")
        self.tela.tag_raise(self.item_cursor)
        self.cursor_visivel = True

    def _piscar_cursor(self):
        if self.destruido:
            return
        if self.editor is not None and self.item_cursor is not None and not self.editor.tag_ranges("sel"):
            focado = self.editor == self.editor.focus_get()
            self.cursor_visivel = not self.cursor_visivel if focado else True
            self.tela.itemconfigure(self.item_cursor, state="normal" if self.cursor_visivel else "hidden")
        self.blink = self.app.raiz.after(530, self._piscar_cursor)

    # ------------------------------------------------------------------ conteúdo

    def _agendar_conteudo(self, _evento=None):
        if self.destruido or self.editor is None:
            return
        if not self.editor.edit_modified():
            self._atualizar_cursor()
            return
        self.editor.edit_modified(False)
        self.atualizacao += 1
        numero = self.atualizacao
        self.app.raiz.after_idle(lambda: self._conteudo_mudou(numero))

    def _conteudo_mudou(self, numero):
        if self.destruido or numero != self.atualizacao:
            return
        self.params["texto"] = self.editor.get("1.0", "end-1c")
        if not self.editor.tag_ranges("sel"):
            self.ancora = self._off("insert")
        self._refazer_layout()
        self._pintar_overlay()
        self.app.pagina["mini"] = None
        self.app.pedir_salvamento()

    def _selecionar(self, a, b):
        e = self.editor
        e.tag_remove("sel", "1.0", "end")
        if a != b:
            e.tag_add("sel", self._indice(min(a, b)), self._indice(max(a, b)))
        e.mark_set("insert", self._indice(b))
        self._atualizar_cursor()

    def _mover(self, novo, estender):
        atual = self._off("insert")
        if estender:
            if not self.editor.tag_ranges("sel"):
                self.ancora = atual
            self._selecionar(self.ancora, novo)
        else:
            self.ancora = novo
            self._selecionar(novo, novo)
        return "break"

    def _horizontal(self, direcao, estender):
        total = len(self.editor.get("1.0", "end-1c"))
        sel = self.editor.tag_ranges("sel")
        if sel and not estender:
            # Com seleção, a seta vai para a ponta dela (como no Canva)
            a, b = self._off("sel.first"), self._off("sel.last")
            return self._mover(a if direcao < 0 else b, False)
        return self._mover(min(max(self._off("insert") + direcao, 0), total), estender)

    def _vertical(self, direcao, estender):
        off = self._off("insert")
        i = self._linha_de(off) + direcao
        if i < 0:
            return self._mover(0, estender)
        if i >= len(self.lay["linhas"]):
            return self._mover(len(self.editor.get("1.0", "end-1c")), estender)
        return self._mover(self._off_na_linha(i, self._x_de(off)), estender)

    def _ponta_linha(self, fim, estender):
        linha = self.lay["linhas"][self._linha_de(self._off("insert"))]
        return self._mover(linha["fim"] if fim else linha["inicio"], estender)

    # ------------------------------------------------------------------ teclas

    def _esc(self, _evento=None):
        # Esc sai da edição e deixa a caixa selecionada; um segundo Esc tira a seleção
        self.terminar()
        return "break"

    def _atalho_estilo(self, chave):
        self.app.barra_texto.alternar(chave)
        return "break"

    def _desfazer(self, evento=None):
        if evento is not None and evento.keysym == "Z" and evento.state & 1:
            return self._refazer()
        try:
            self.editor.edit_undo()
        except tk.TclError:
            pass
        self._agendar_conteudo()
        return "break"

    def _refazer(self, _evento=None):
        try:
            self.editor.edit_redo()
        except tk.TclError:
            pass
        self._agendar_conteudo()
        return "break"

    def _selecionar_tudo(self, _evento=None):
        total = len(self.editor.get("1.0", "end-1c"))
        self.ancora = 0
        self._selecionar(0, total)
        return "break"

    def _selecao(self):
        try:
            return self.editor.get("sel.first", "sel.last")
        except tk.TclError:
            return ""

    def _copiar(self, _evento=None):
        selecao = self._selecao()
        if selecao:
            self.editor.clipboard_clear()
            self.editor.clipboard_append(selecao)
        return "break"

    def _cortar(self, _evento=None):
        selecao = self._selecao()
        if selecao:
            self._copiar()
            self.editor.delete("sel.first", "sel.last")
            self._agendar_conteudo()
        return "break"

    def _colar(self, _evento=None):
        try:
            conteudo = self.editor.clipboard_get()
        except tk.TclError:
            return "break"
        if getattr(self, "placeholder", False):
            self.placeholder = False
            self.editor.delete("1.0", "end")
        elif self.editor.tag_ranges("sel"):
            self.editor.delete("sel.first", "sel.last")
        self.editor.insert("insert", conteudo.replace("\r\n", "\n").replace("\t", " "))
        self._agendar_conteudo()
        return "break"
