"""Seção "Continue criando", como a do Canva, embaixo do editor (é só descer a rodinha):
cada projeto vira um card com a capa (1ª página), o nome e quando foi editado.
Clique abre; duplo clique no nome ou botão direito renomeia."""
import logging
import time
import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

import projetos as pj
import tema

LARGURA_CARD, ALTURA_CAPA = 216, 150
ALTURA_CARD = ALTURA_CAPA + 74
ESPACO = 22
RAIO = 14


def editado_ha(quando):
    """'Editado agora', 'Editado há 5 min', 'há 3 h', 'há 2 dias'... como no Canva."""
    if not quando:
        return "Nunca editado"
    s = max(time.time() - quando, 0)
    if s < 60:
        return "Editado agora"
    for limite, divisor, um, varios in ((3600, 60, "min", "min"), (86400, 3600, "h", "h"), (86400 * 7, 86400, "dia", "dias"),
                                         (86400 * 30, 86400 * 7, "semana", "semanas"), (86400 * 365, 86400 * 30, "mês", "meses")):
        if s < limite:
            n = int(s // divisor)
            return f"Editado há {n} {um if n == 1 else varios}"
    n = int(s // (86400 * 365))
    return f"Editado há {n} {'ano' if n == 1 else 'anos'}"


def _arredondada(imagem, raio, fundo):
    """Imagem com cantos redondos sobre a cor do card (o Tk não tem transparência no canvas)."""
    k = 3
    mascara = Image.new("L", (imagem.width * k, imagem.height * k), 0)
    ImageDraw.Draw(mascara).rounded_rectangle((0, 0, mascara.width - 1, mascara.height - 1), raio * k, fill=255)
    mascara = mascara.resize(imagem.size, Image.Resampling.LANCZOS)
    base = Image.new("RGB", imagem.size, fundo)
    base.paste(imagem.convert("RGB"), mask=mascara)
    return base


class Secao(tk.Frame):
    def __init__(self, pai, app):
        super().__init__(pai, bg=tema.FUNDO)
        self.app = app
        self.fotos = []
        self.capas = {}          # id -> Image da capa, para não reabrir a cada redesenho
        self.faltando = []       # projetos sem capa ainda: feitas uma por vez, sem travar a tela
        self.lista = []
        self.colunas = 0
        self.desatualizada = True
        self.editando = None     # (caixa, item) enquanto o nome de um card está sendo trocado
        self.posicoes = {}       # id -> (x, y) do card, para o Renomear do botão direito

        cabeca = tk.Frame(self, bg=tema.FUNDO)
        cabeca.pack(fill="x", pady=(18, 14))
        tk.Label(cabeca, text="Continue criando", bg=tema.FUNDO, fg=tema.TEXTO, font=("Segoe UI Semibold", 20)).pack(side="left")
        subir = tk.Label(cabeca, text="Voltar ao editor  ↑", bg=tema.FUNDO, fg=tema.TEXTO, font=("Segoe UI Semibold", 11), cursor="hand2")
        subir.pack(side="right", padx=(0, 14))
        subir.bind("<Button-1>", lambda _e: app.ir_para_editor())
        tk.Label(cabeca, text="Clique para abrir  •  Clique no nome: renomear  •  X: apagar (Ctrl+Z desfaz)", bg=tema.FUNDO,
                 fg=tema.APAGADO, font=("Segoe UI", 9)).pack(side="right", padx=(0, 24))

        self.tela = tk.Canvas(self, bg=tema.FUNDO, highlightthickness=0, height=ALTURA_CARD)
        self.tela.pack(fill="x")
        self.tela.bind("<Configure>", lambda _e: self._talvez_redesenhar())
        self.areas, self.sobre = [], None
        self.tela.bind("<Motion>", self._mouse)
        self.tela.bind("<Leave>", lambda _e: self._realcar(None))

    # ------------------------------------------------------------------ Dados

    def desatualizar(self):
        self.desatualizada = True

    def ver_se_aparece(self):
        """Chamado quando a página rola: se a seção está na tela e algo mudou, refaz os cards."""
        if not self.desatualizada or not self.winfo_ismapped():
            return
        topo_visivel = self.app.rolagem.canvasy(0) + self.app.rolagem.winfo_height()
        if self.winfo_y() < topo_visivel:
            self.recarregar()

    def recarregar(self):
        self.desatualizada = False
        self.app.tarefas.join()   # o que está sendo gravado entra na lista já atualizado
        self.lista = pj.listar(self.app._pasta_projeto("x").parent)
        atual = self.app.projeto_id
        # O projeto aberto sempre aparece (mesmo se ainda não foi gravado) e com a capa de agora
        if not any(p["id"] == atual for p in self.lista):
            self.lista.insert(0, {"id": atual, "nome": self.app.projeto_nome, "atualizado": time.time(),
                                  "paginas": len(self.app.paginas), "largura": self.app.largura_pagina,
                                  "altura": self.app.altura_pagina, "capa": None})
        for p in self.lista:
            if p["id"] == atual:
                p["nome"], p["paginas"] = self.app.projeto_nome, len(self.app.paginas)
        capa = self.app._capa_atual()
        if capa is not None:
            self.capas[atual] = capa
        for p in self.lista:
            if p["id"] in self.capas or p["id"] in self.faltando:
                continue
            if p["capa"] is not None:
                try:
                    with Image.open(p["capa"]) as im:
                        self.capas[p["id"]] = im.convert("RGB")
                    continue
                except OSError:
                    pass
            self.faltando.append(p["id"])
        self._talvez_redesenhar(forcar=True)
        if self.faltando:
            self.after(60, self._fazer_capa)

    def _fazer_capa(self):
        if not self.faltando:
            return
        identificador = self.faltando.pop(0)
        try:
            caminho = self.app.capa_de_projeto(identificador)
            with Image.open(caminho) as im:
                self.capas[identificador] = im.convert("RGB")
        except Exception:
            logging.exception("Não consegui fazer a capa do projeto %s", identificador)
            self.capas[identificador] = None
        self._talvez_redesenhar(forcar=True)
        if self.faltando:
            self.after(30, self._fazer_capa)

    # ------------------------------------------------------------------ Desenho

    def _talvez_redesenhar(self, forcar=False):
        largura = self.tela.winfo_width()
        if largura < 50:
            return
        colunas = max((largura + ESPACO) // (LARGURA_CARD + ESPACO), 1)
        if forcar or colunas != self.colunas:
            self.colunas = colunas
            self.desenhar()

    def desenhar(self):
        if self.editando is not None:
            return   # não apaga a caixinha do nome no meio da digitação
        t = self.tela
        t.delete("all")
        self.posicoes = {}
        self.areas = []
        self.sobre = None
        self.fotos = []
        itens = [None] + self.lista     # o primeiro card é o "+ Novo projeto"
        for n, projeto in enumerate(itens):
            linha, coluna = divmod(n, self.colunas)
            x = coluna * (LARGURA_CARD + ESPACO) + 1
            y = linha * (ALTURA_CARD + ESPACO) + 2
            if projeto is None:
                self._card_novo(x, y)
            else:
                self._card(projeto, x, y, n)
        linhas = (len(itens) + self.colunas - 1) // self.colunas
        t.configure(height=linhas * (ALTURA_CARD + ESPACO))

    def _moldura(self, x, y, tag, escolhido=False):
        cor = tema.DESTAQUE if escolhido else tema.BORDA
        return tema.arredondado(self.tela, x, y, x + LARGURA_CARD, y + ALTURA_CAPA, RAIO, fill=tema.CARD, outline=cor,
                                width=2 if escolhido else 1, tags=(tag, tag + "_moldura"))

    def _passar(self, tag, escolhido, tag_x=None):
        """Guarda a área do card; o realce e o X seguem o mouse pela posição (não por item,
        senão o X sumia no caminho entre a capa e ele)."""
        x0, y0, x1, y1 = self.tela.bbox(tag + "_moldura")
        self.areas.append(((x0, y0, x1, y1 + 60), tag, escolhido, tag_x))

    def _mouse(self, evento):
        x, y = self.tela.canvasx(evento.x), self.tela.canvasy(evento.y)
        achado = next((a for a in self.areas if a[0][0] <= x <= a[0][2] and a[0][1] <= y <= a[0][3]), None)
        self._realcar(achado)

    def _realcar(self, area):
        if area is self.sobre:
            return
        t = self.tela
        if self.sobre is not None:
            _caixa, tag, escolhido, tag_x = self.sobre
            t.itemconfigure(tag + "_moldura", outline=tema.DESTAQUE if escolhido else tema.BORDA, width=2 if escolhido else 1)
            if tag_x:
                t.itemconfigure(tag_x, state="hidden")
        self.sobre = area
        if area is not None:
            _caixa, tag, _escolhido, tag_x = area
            t.itemconfigure(tag + "_moldura", outline=tema.DESTAQUE_HOVER, width=2)
            if tag_x:
                t.itemconfigure(tag_x, state="normal")
        t.configure(cursor="hand2" if area is not None else "")

    def _card_novo(self, x, y):
        t, tag = self.tela, "novo"
        self._moldura(x, y, tag)
        cx, cy = x + LARGURA_CARD / 2, y + ALTURA_CAPA / 2
        t.create_oval(cx - 26, cy - 26, cx + 26, cy + 26, fill=tema.DESTAQUE, outline="", tags=(tag,))
        t.create_text(cx, cy - 2, text="+", fill="#ffffff", font=("Segoe UI", 24), tags=(tag,))
        t.create_text(x + 4, y + ALTURA_CAPA + 22, text="Novo projeto", anchor="w", fill=tema.TEXTO, font=("Segoe UI Semibold", 12), tags=(tag,))
        t.create_text(x + 4, y + ALTURA_CAPA + 46, text="Começar do zero", anchor="w", fill=tema.APAGADO, font=("Segoe UI", 9), tags=(tag,))
        t.tag_bind(tag, "<Button-1>", lambda _e: self._novo())
        self._passar(tag, False)

    def _card(self, p, x, y, n):
        t, tag = self.tela, f"card{n}"
        self.posicoes[p["id"]] = (x, y)
        escolhido = p["id"] == self.app.projeto_id
        self._moldura(x, y, tag, escolhido)
        capa = self.capas.get(p["id"])
        margem = 12
        caixa_w, caixa_h = LARGURA_CARD - 2 * margem, ALTURA_CAPA - 2 * margem
        if capa is not None:
            im = capa.copy()
            im.thumbnail((caixa_w, caixa_h), Image.Resampling.LANCZOS)
            foto = ImageTk.PhotoImage(_arredondada(im, 7, tema.CARD))
            self.fotos.append(foto)
            t.create_image(x + LARGURA_CARD / 2, y + ALTURA_CAPA / 2, image=foto, tags=(tag,))
        else:
            texto = "Sem capa" if p["id"] in self.capas else "Preparando a capa…"
            t.create_text(x + LARGURA_CARD / 2, y + ALTURA_CAPA / 2, text=texto, fill=tema.APAGADO, font=("Segoe UI", 9), tags=(tag,))
        nome = p["nome"] if len(p["nome"]) <= 24 else p["nome"][:23] + "…"
        tag_nome = tag + "_nome"
        t.create_text(x + 4, y + ALTURA_CAPA + 22, text=nome, anchor="w", fill=tema.TEXTO, font=("Segoe UI Semibold", 12),
                      tags=(tag, tag_nome, "nome"), activefill=tema.DESTAQUE_HOVER)
        # X no canto da capa (aparece ao passar o mouse): apaga, e o Ctrl+Z traz de volta
        tag_x = tag + "_x"
        cx, cy = x + LARGURA_CARD - 16, y + 16
        t.create_oval(cx - 11, cy - 11, cx + 11, cy + 11, fill="#2b2b36", outline=tema.BORDA, state="hidden",
                      tags=(tag, tag_x, "x"), activefill=tema.VERMELHO)
        t.create_text(cx, cy - 1, text="✕", fill=tema.TEXTO, font=("Segoe UI", 9, "bold"), state="hidden", tags=(tag, tag_x, "x"))
        t.tag_bind(tag_x, "<Button-1>", lambda _e, q=p: self._apagar(q))
        t.tag_bind(tag_nome, "<Button-1>", lambda _e, q=p, nx=x, ny=y: self._editar_nome(q, nx, ny))
        paginas = p.get("paginas", 1)
        # Curto para caber no card: "27 páginas • há 13 min"; o aberto agora já tem a borda roxa
        quando = "aberto agora" if escolhido else editado_ha(p.get("atualizado")).replace("Editado ", "")
        info = f"{paginas} {'página' if paginas == 1 else 'páginas'}  •  {quando}"
        t.create_text(x + 4, y + ALTURA_CAPA + 46, text=info, anchor="w", fill=tema.APAGADO, font=("Segoe UI", 9), tags=(tag,))
        t.tag_bind(tag, "<Button-1>", lambda _e, i=p["id"]: self._abrir(i))
        t.tag_bind(tag, "<Button-3>", lambda e, q=p: self._menu(e, q))
        self._passar(tag, escolhido, tag_x)

    # ------------------------------------------------------------------ Ações

    def _abrir(self, identificador):
        # Clique no X (apagar) ou no nome (renomear) não abre o projeto
        atual = self.tela.find_withtag("current")
        if atual and {"x", "nome"} & set(self.tela.gettags(atual[0])):
            return
        if self.editando is not None:
            return
        self._abrir_agora(identificador)

    def _abrir_agora(self, identificador):
        if identificador != self.app.projeto_id:
            self.app.abrir_projeto(identificador)
        self.app.ir_para_editor()

    def _novo(self):
        self.app.novo_projeto()
        self.app.ir_para_editor()

    def _editar_nome(self, p, x, y):
        """Clique no nome: vira uma caixinha de texto ali mesmo (Enter ou clicar fora salva, Esc desiste)."""
        if self.editando is not None:
            return
        caixa = tk.Entry(self.tela, bg=tema.PASSANDO, fg=tema.TEXTO, insertbackground=tema.TEXTO, relief="flat", bd=0,
                         highlightthickness=1, highlightbackground=tema.DESTAQUE, highlightcolor=tema.DESTAQUE,
                         font=("Segoe UI Semibold", 12))
        caixa.insert(0, p["nome"])
        caixa.select_range(0, "end")
        janela = self.tela.create_window(x + 1, y + ALTURA_CAPA + 22, window=caixa, anchor="w", width=LARGURA_CARD - 2, height=28)
        self.editando = (caixa, janela)
        feito = {"ja": False}

        def terminar(salvar):
            if feito["ja"]:
                return "break"
            feito["ja"] = True
            novo = caixa.get()
            self.tela.delete(janela)
            caixa.destroy()
            self.editando = None
            if salvar and self.app.renomear_projeto_para(p["id"], p["nome"], novo) is not None:
                self.recarregar()
            return "break"

        caixa.bind("<Return>", lambda _e: terminar(True))
        caixa.bind("<KP_Enter>", lambda _e: terminar(True))
        caixa.bind("<Escape>", lambda _e: terminar(False))
        caixa.bind("<FocusOut>", lambda _e: terminar(True))
        caixa.bind("<Control-z>", lambda _e: "break")   # o Ctrl+Z aqui não mexe nos projetos
        caixa.focus_set()

    def _renomear(self, p):
        pos = self.posicoes.get(p["id"])
        if pos is not None:
            self._editar_nome(p, *pos)

    def _apagar(self, p):
        if self.editando is not None:
            return
        self.capas.pop(p["id"], None)
        self.app.apagar_projeto_x(p["id"], p["nome"])

    def _menu(self, evento, p):
        menu = tk.Menu(self, **tema.estilo_menu())
        menu.add_command(label="Abrir", command=lambda: self._abrir_agora(p["id"]))
        menu.add_command(label="Renomear", command=lambda: self._renomear(p))
        menu.add_separator()
        menu.add_command(label="Apagar (Ctrl+Z desfaz)", command=lambda: self._apagar(p))
        menu.tk_popup(evento.x_root, evento.y_root)
