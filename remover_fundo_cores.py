"""Remover Fundo e Cores: cola, tira o fundo e monta em páginas, com a Matiz/saturação do PhotoCraft."""
import ctypes
import io
import logging
import math
import multiprocessing
import os
import queue
import struct
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, simpledialog

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageGrab, ImageOps, ImageTk, UnidentifiedImageError

PASTA = Path(__file__).resolve().parent
sys.path.insert(0, str(PASTA))
os.environ.setdefault("U2NET_HOME", str(PASTA / "modelo"))

import win32clipboard  # noqa: E402

import ia_trabalhador  # noqa: E402
import janela_cores  # noqa: E402
import paginas as pg  # noqa: E402
import projetos as pj  # noqa: E402
import selecao_cor  # noqa: E402
import icones  # noqa: E402
import continue_criando  # noqa: E402
import recorte_tela  # noqa: E402
import textura  # noqa: E402
import tema  # noqa: E402

FUNDO, PAINEL, TEXTO, APAGADO, DESTAQUE = tema.FUNDO, tema.PAINEL, tema.TEXTO, tema.APAGADO, tema.DESTAQUE
VERDE, AMARELO, VERMELHO = tema.VERDE, tema.AMARELO, tema.VERMELHO
LADO_MAXIMO_COLAR = 2000
# "Tintas" especiais do balde, além das cores
CRISTAL_AZUL, CRISTAL_NA_COR = "cristal", "cristal na cor"
LIMITE_DESFAZER = 50
ALTURA_MINI = 58
LADO_DO_REFINO = 640
PASTA_PROJETOS = PASTA / "projetos"
# Última fonte/cor/tamanho usados no texto: o próximo texto (botão T) já nasce assim
ARQ_ULTIMO_TEXTO = PASTA / "ultimo_texto.json"
CHAVES_ULTIMO_TEXTO = ("familia", "tamanho", "cor", "largura")
ESPERA_SALVAR = 1200
TAMANHO_BORRACHA = 40
MAIOR_LADO = 6000

logging.basicConfig(
    filename=PASTA / "remover_fundo_cores.log",
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    encoding="utf-8",
)


def preencher_interior(imagem):
    """Devolve as partes cercadas pelo objeto, como o branco de um olho, que a IA apagou."""
    from scipy.ndimage import binary_erosion, binary_fill_holes

    alfa = np.array(imagem.getchannel("A"))
    objeto = binary_fill_holes(alfa >= 128)
    alfa[binary_erosion(objeto, iterations=2)] = 255
    resultado = imagem.copy()
    resultado.putalpha(Image.fromarray(alfa))
    return resultado


def precisa_refinar(alfa, tamanho):
    """Imagem grande fica melhor com a IA precisa, e miolo semitransparente indica erro da rápida."""
    from scipy.ndimage import binary_erosion

    if max(tamanho) > LADO_DO_REFINO:
        return True
    objeto = alfa >= 26
    dentro = binary_erosion(objeto, iterations=max(min(alfa.shape) // 60, 2))
    return np.sum(dentro & (alfa < 200)) / max(np.sum(objeto), 1) > 0.02


def ler_area_de_transferencia():
    """Devolve a imagem copiada (print ou arquivo), ou None se não houver."""
    conteudo = ImageGrab.grabclipboard()
    if isinstance(conteudo, Image.Image):
        conteudo.load()
        return conteudo
    if isinstance(conteudo, list):
        for caminho in conteudo:
            try:
                with Image.open(caminho) as imagem:
                    imagem.load()
                    return imagem.copy()
            except (OSError, UnidentifiedImageError):
                continue
    return None


def _dib_branco(imagem):
    """DIB comum, com fundo branco, para programas que não entendem transparência."""
    imagem = imagem.convert("RGBA")
    plano = Image.new("RGB", imagem.size, "white")
    plano.paste(imagem, mask=imagem.getchannel("A"))
    saida = io.BytesIO()
    plano.save(saida, "BMP")
    return saida.getvalue()[14:]


def _dib_v5(imagem):
    """DIB com canal alfa, de baixo para cima, como o Windows espera."""
    imagem = imagem.convert("RGBA")
    largura, altura = imagem.size
    pixels = imagem.transpose(Image.Transpose.FLIP_TOP_BOTTOM).tobytes("raw", "BGRA")
    cabecalho = struct.pack(
        "<IiiHHIIiiIIIIII",
        124, largura, altura, 1, 32, 3, len(pixels), 2835, 2835, 0, 0,
        0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000,
    )
    cabecalho += struct.pack("<4s", b"BGRs") + bytes(36) + struct.pack("<IIII", 0, 4, 0, 0)
    cabecalho += bytes(124 - len(cabecalho))
    return cabecalho + pixels


def copiar_imagem(imagem):
    """Copia em PNG e DIB com alfa, mantendo a transparência onde o programa aceitar."""
    png = io.BytesIO()
    imagem.save(png, "PNG")
    for tentativa in range(10):
        try:
            win32clipboard.OpenClipboard()
            break
        except Exception:
            if tentativa == 9:
                raise
            time.sleep(0.1)
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.RegisterClipboardFormat("PNG"), png.getvalue())
        win32clipboard.SetClipboardData(win32clipboard.CF_DIBV5, _dib_v5(imagem))
        win32clipboard.SetClipboardData(win32clipboard.CF_DIB, _dib_branco(imagem))
    finally:
        win32clipboard.CloseClipboard()


class Dica:
    """O nome do botão num balãozinho, depois de deixar o mouse parado em cima dele um pouco."""

    def __init__(self, widget, texto, espera=450):
        self.widget, self.texto, self.espera = widget, texto, espera
        self.agendada = None
        self.janela = None
        widget.bind("<Enter>", self._entrou, add="+")
        widget.bind("<Leave>", self._saiu, add="+")
        widget.bind("<ButtonPress>", self._saiu, add="+")

    def _entrou(self, _):
        self.agendada = self.widget.after(self.espera, self._mostrar)

    def _saiu(self, _):
        if self.agendada is not None:
            self.widget.after_cancel(self.agendada)
            self.agendada = None
        if self.janela is not None:
            self.janela.destroy()
            self.janela = None

    def _mostrar(self):
        self.agendada = None
        w = self.widget
        self.janela = tk.Toplevel(w)
        self.janela.overrideredirect(True)
        self.janela.attributes("-topmost", True)
        tk.Label(self.janela, text=self.texto, bg=tema.CARD, fg=TEXTO, font=("Segoe UI", 9), padx=10, pady=5,
                 highlightthickness=1, highlightbackground=tema.BORDA).pack()
        self.janela.update_idletasks()
        # Em cima do botão, centralizado, sem sair da tela
        x = w.winfo_rootx() + w.winfo_width() // 2 - self.janela.winfo_width() // 2
        x = max(4, min(x, w.winfo_screenwidth() - self.janela.winfo_width() - 4))
        y = w.winfo_rooty() - self.janela.winfo_height() - 6
        if y < 0:
            y = w.winfo_rooty() + w.winfo_height() + 6
        self.janela.geometry(f"+{x}+{y}")


class App:
    def __init__(self, raiz):
        self.raiz = raiz
        self.ia_pronta = False
        self.saindo = False
        self.ia_processo = None
        self.ia_conexao = None
        self.trabalhos = {}
        self.proximo_trabalho = 0
        self.ultima_copia = None
        self.pendente = None
        self.ocupado = False
        self.fila = queue.Queue()
        self.foto = None
        self.fotos_mini = []
        self.janela_cores = None
        self.previa = None
        # Com a janela de cores aberta: função que recebe a parte clicada na imagem (Só a parte que eu clicar)
        self.escolhendo_parte = None
        # Conta-gotas: dois cliques numa parte pegam a cor (ou a textura); o botão direito cola em outra
        self.conta_gotas = None
        self.pegando_cor = False
        # Conta-gotas do fundo (bolinha do Fundo): o clique pega a cor e o fundo da página vira ela
        self.cor_para_fundo = False
        self.apagando = None
        # Texto estilo Canva: modo de criar esperando o clique/arraste, e a edição inline ativa
        self.modo_texto = None
        self.edicao_texto = None

        self.largura_pagina, self.altura_pagina = 1920, 1080
        self.tela_inteira = False
        self.paginas = [pg.nova_pagina()]
        self.atual = 0
        self.selecionado = None
        self.desfazer_lista = []
        self.refazer_lista = []
        self.alterado = False
        self.gesto = None
        self.espera_desenho = None
        self.espera_faixa = None
        self.fator, self.ox, self.oy = 1.0, 0, 0
        self.camadas = None
        self.isolar = None
        self.painel_isolar = None
        self.borracha = None
        self.painel_borracha = None
        # Balde de tinta, como o do Paint: {"cor": (r, g, b)} enquanto ligado
        self.balde = None
        self.painel_balde = None
        self.cursor_atual = ""
        self.espera_nitida = None
        self.projeto_id, self.projeto_nome, self.nomes_imagem = None, "", {}
        self.espera_salvar = None
        self.tarefas = queue.Queue()
        threading.Thread(target=self._fazer_tarefas, daemon=True).start()

        # Erro num clique/tecla vai para o log (com pythonw não tem console para mostrar)
        raiz.report_callback_exception = lambda tipo, valor, tb: logging.error("Erro na interface", exc_info=(tipo, valor, tb))
        raiz.title("Photoshop")
        raiz.geometry("1000x720")
        raiz.minsize(820, 560)
        raiz.configure(bg=FUNDO)
        raiz.protocol("WM_DELETE_WINDOW", self.sair)

        # A janela é uma página que rola, como a do Canva: em cima o editor (do tamanho da janela),
        # descendo a rodinha aparece o Continue criando com os projetos
        self.rolagem = tk.Canvas(raiz, bg=FUNDO, highlightthickness=0, yscrollincrement=1)
        self.rolagem.pack(fill="both", expand=True)
        self.conteudo = tk.Frame(self.rolagem, bg=FUNDO)
        self._janela_conteudo = self.rolagem.create_window(0, 0, window=self.conteudo, anchor="nw")
        editor = tk.Frame(self.conteudo, bg=FUNDO, height=720)
        editor.pack(fill="x")
        editor.pack_propagate(False)
        self.editor = editor
        self.secao_projetos = continue_criando.Secao(self.conteudo, self)
        self.secao_projetos.pack(fill="x", padx=16, pady=(6, 40))
        self.barra_rolagem = tk.Canvas(raiz, width=10, bg=FUNDO, highlightthickness=0, cursor="hand2")
        self.barra_rolagem.place(relx=1.0, x=-2, y=0, relheight=1.0, anchor="ne")
        self.rolagem.configure(yscrollcommand=self._mexeu_rolagem)
        self.rolagem.bind("<Configure>", self._tamanho_rolagem)
        self.conteudo.bind("<Configure>", lambda _e: self.rolagem.configure(scrollregion=self.rolagem.bbox("all")))
        self.barra_rolagem.bind("<Button-1>", self._arrastar_rolagem)
        self.barra_rolagem.bind("<B1-Motion>", self._arrastar_rolagem)
        raiz.bind_all("<MouseWheel>", self._roda_pagina, add="+")

        # Bolinhas do fundo da página, sempre à mão no topo; à esquerda, a marca do app
        # Na mesma linha, à direita: as ferramentas de pintar (a barra de baixo não tem mais espaço)
        topo = tk.Frame(editor, bg=FUNDO)
        topo.pack(fill="x", padx=16, pady=(12, 0))
        marca = tk.Label(topo, text="◆", bg=FUNDO, fg=DESTAQUE, font=("Segoe UI", 12))
        marca.pack(side="left", padx=(0, 10))
        self.bolinhas = tk.Canvas(topo, height=34, bg=FUNDO, highlightthickness=0)
        self.bolinhas.pack(side="left", fill="x", expand=True)
        self.topo = topo
        self.tela = tk.Canvas(editor, bg=PAINEL, highlightthickness=0)
        self.tela.pack(fill="both", expand=True, padx=16, pady=(8, 8))
        self.tela.bind("<Configure>", lambda _: self.desenhar())
        self.tela.bind("<Button-1>", self._apertar)
        self.tela.bind("<Double-Button-1>", self._duplo_clique)
        self.tela.bind("<B1-Motion>", self._arrastar)
        self.tela.bind("<ButtonRelease-1>", self._soltar)
        self.tela.bind("<Motion>", self._mover)
        self.tela.bind("<Button-3>", self._menu_imagem)
        self.tela.bind("<MouseWheel>", self._roda_borracha)
        self.tela.bind("<Leave>", lambda _: self.tela.delete("pincel"))

        faixa = tk.Frame(editor, bg=FUNDO)
        faixa.pack(fill="x", padx=16, pady=(0, 8))
        self.botao_tamanho = tk.Menubutton(
            faixa, bg=tema.CARD, fg=TEXTO, activebackground=tema.PASSANDO, activeforeground=TEXTO,
            relief="flat", bd=0, highlightthickness=1, highlightbackground=tema.BORDA,
            padx=12, pady=7, font=("Segoe UI", 9), cursor="hand2",
        )
        menu_tamanho = tk.Menu(self.botao_tamanho, **tema.estilo_menu())
        menu_tamanho.add_command(label="Tela inteira", command=self.usar_tela_inteira)
        for nome, largura, altura in pg.TAMANHOS:
            menu_tamanho.add_command(label=nome, command=lambda l=largura, a=altura: self.escolher_tamanho(l, a))
        self.botao_tamanho["menu"] = menu_tamanho
        self.botao_tamanho.pack(side="right", padx=(10, 0))
        self.faixa = tk.Canvas(faixa, height=ALTURA_MINI + 24, bg=FUNDO, highlightthickness=0)
        self.faixa.pack(side="top", fill="x", expand=True)
        # Muitas páginas: barra de rolagem embaixo e rodinha do mouse (o foco vem para a faixa ao passar o
        # mouse; no Windows a rodinha só chegava se a faixa tivesse foco, por isso as páginas depois da 12 sumiam)
        # Barra fininha e arredondada, como no Canva: só aparece com o mouse em cima das páginas
        self.barra_faixa = tk.Canvas(faixa, height=8, bg=FUNDO, highlightthickness=0)
        self.barra_faixa.pack(side="top", fill="x")
        self._rolagem = (0.0, 1.0)
        self._barra_visivel = False
        self.faixa.configure(xscrollcommand=self._mexeu_faixa)
        for w in (self.faixa, self.barra_faixa):
            w.bind("<Enter>", self._mostrar_barra, add="+")
            w.bind("<Leave>", self._talvez_esconder_barra, add="+")
        self.faixa.bind("<Enter>", lambda _e: self.faixa.focus_set(), add="+")
        # Com a faixa de páginas selecionada, as setas esquerda/direita trocam de página
        self.faixa.bind("<Left>", lambda _e: (self.ir_para(max(self.atual - 1, 0)), "break")[1])
        self.faixa.bind("<Right>", lambda _e: (self.ir_para(min(self.atual + 1, len(self.paginas) - 1)), "break")[1])
        self.barra_faixa.bind("<Button-1>", self._arrastar_barra)
        self.barra_faixa.bind("<B1-Motion>", self._arrastar_barra)
        self.barra_faixa.bind("<Configure>", lambda _e: self._pintar_barra())
        # Rodinha nas páginas rola a janela para baixo (como em qualquer lugar); para o lado: Shift+rodinha ou a barrinha
        self.faixa.bind("<Shift-MouseWheel>", lambda e: (self.faixa.xview_scroll(-3 if e.delta > 0 else 3, "units"), "break")[1])
        self.faixa.bind("<Configure>", lambda _: self.desenhar_faixa())

        rodape = tk.Frame(editor, bg=FUNDO)
        rodape.pack(fill="x", padx=16, pady=(0, 16))
        estilo = tema.estilo_opcao()
        self.manter_interior = tk.BooleanVar(value=True)
        # As duas opções de tirar fundo ficam juntas: somem na página foto, onde a foto entra intacta
        self.opcoes_fundo = tk.Frame(rodape, bg=rodape.cget("bg"))
        self.opcoes_fundo.pack(side="right")
        tk.Checkbutton(self.opcoes_fundo, text="Manter o interior", variable=self.manter_interior, command=self.trocar_interior, **estilo).pack(side="right", padx=(10, 0))
        self.tirar_fundo = tk.BooleanVar(value=True)
        tk.Checkbutton(self.opcoes_fundo, text="Tirar o fundo ao colar", variable=self.tirar_fundo, **estilo).pack(side="right", padx=(10, 0))
        # Salvar guarda só a página que está na tela, em PNG; PDF e outras opções ficam no botão direito
        self.botao_salvar = self._botao(rodape, "Salvar", lambda: self.salvar("png", False), PAINEL)
        self.botao_salvar.pack(side="right", padx=(8, 0))
        self.botao_copiar = self._botao(rodape, "Copiar", self.copiar, DESTAQUE)
        self.botao_copiar.pack(side="right", padx=(8, 0))
        self.botao_cores = self._botao(rodape, "Cores", self.abrir_cores, PAINEL)
        pass  # Cores, Isolar, Espelhar e Borracha saíram do rodapé (continuam no botão direito e nos atalhos)
        self.botao_isolar = self._botao(rodape, "Isolar", self.entrar_isolar, PAINEL)
        pass
        self.botao_espelhar = self._botao(rodape, "Espelhar", self.espelhar, PAINEL)
        pass
        self.botao_borracha = self._botao(rodape, "Borracha", self.entrar_borracha, PAINEL)
        pass
        # Ferramentas de cima só com o desenho, em grupos separados por um tracinho;
        # parando o mouse em cima aparece o nome
        self.botao_hd = self._botao_icone(self.topo, "hd", "Deixar em HD", self.deixar_em_hd)
        self.botao_balde = self._botao_icone(self.topo, "balde", "Balde de tinta", self.entrar_balde)
        self.botao_gotas = self._botao_icone(self.topo, "gotas", "Conta-gotas", self.entrar_conta_gotas)
        self.botao_laco = self._botao_icone(self.topo, "laco", "Laço (recortar à mão)", self.entrar_laco)
        self.botao_laco_ret = self._botao_icone(self.topo, "laco_ret", "Laço retangular (recortar em retângulo)", lambda: self.entrar_laco(True))
        # Empacotados da direita para a esquerda: na tela fica Remover, Borracha (juntas), Texto, Laço...
        self.botao_texto = self._botao_icone(self.topo, "texto", "Texto (fontes, como no Canva)", self.abrir_texto)
        self.botao_borracha_topo =self._botao_icone(self.topo, "borracha", "Borracha (deixa transparente)", self.entrar_borracha)
        self.botao_remover = self._botao_icone(self.topo, "remover", "Ferramenta Remover (pinte por cima do objeto)", self._remover_do_topo)
        # Print Screen com o app na frente abre o recorte (antes do Lightshot pegar a tecla)
        recorte_tela.escutar_print_screen(lambda: self.fila.put(("recorte", None)))
        # Projetos abre a tela Continue criando (cards como no Canva); o botão direito mostra o menu antigo
        self.janela_projetos = None
        self.projetos_apagados = []   # (id, nome, quando, era o aberto) para o Ctrl+Z
        pj.limpar_lixeira(PASTA_PROJETOS)
        self.botao_projetos = self._botao(rodape, "Projetos", self.abrir_continue_criando, PAINEL)
        self.botao_projetos.pack(side="left")
        self.botao_projetos.bind("<Button-3>", lambda _e: self.menu_projetos(), add="+")
        self.botao_visualizador = self._botao(rodape, "Visualizador 3D", self.abrir_visualizador_3d, PAINEL)
        self.botao_visualizador.pack(side="left", padx=(8, 0))
        self.botao_restaurar = self._botao(rodape, "Restaurar foto", self.abrir_restauracao, PAINEL)
        # Restaurar foto saiu do app (não prestava): o botão existe mas não aparece
        # Linha própria: a mensagem aparece inteira e nunca empurra os botões
        linha_status = tk.Frame(editor, bg=FUNDO)
        linha_status.pack(fill="x", padx=16, pady=(0, 6), before=rodape)
        self.status_dot = tk.Canvas(linha_status, width=12, height=12, bg=FUNDO, highlightthickness=0)
        self.status_dot.pack(side="left", padx=(2, 8))
        self._status_bolinha = self.status_dot.create_oval(2, 2, 10, 10, fill="", outline="")
        self.status = tk.Label(linha_status, bg=FUNDO, fg=APAGADO, anchor="w", font=("Segoe UI", 10))
        self.status.pack(side="left", fill="x", expand=True)
        # Barra de andamento das edições por IA (só aparece enquanto uma está rodando)
        self.barra = tk.Canvas(editor, height=8, bg=FUNDO, highlightthickness=0)

        atalhos = {
            "<Control-v>": self.colar, "<Control-V>": self.colar, "<Control-c>": self.copiar, "<Control-C>": self.copiar,
            "<Control-s>": lambda: self.salvar("png", False), "<Control-S>": lambda: self.salvar("png", False), "<Control-u>": self.abrir_cores, "<Control-U>": self.abrir_cores,
            "<Control-z>": self.desfazer, "<Control-y>": self.refazer, "<Control-Y>": self.refazer,
            "<Control-b>": self.entrar_borracha, "<Control-B>": self.entrar_borracha, "<Control-e>": self.espelhar, "<Control-E>": self.espelhar, "<Control-d>": self.duplicar, "<Control-D>": self.duplicar, "<Delete>": self.excluir, "<BackSpace>": self.excluir,
            "<Control-Return>": self.adicionar_pagina_foto, "<Prior>": lambda: self.ir_para(self.atual - 1), "<Next>": lambda: self.ir_para(self.atual + 1),
            "<Escape>": self.tirar_selecao, "<Control-i>": self.entrar_isolar, "<Control-I>": self.entrar_isolar, "<Return>": self.confirmar_isolar,
        }
        # Enquanto se digita (caixa de texto, tamanho da fonte...), Delete/Backspace/Enter/Ctrl+C/V/D
        # são do campo, não apagam nem duplicam a imagem selecionada
        sempre = {"<Escape>", "<Control-s>", "<Control-S>", "<Control-z>", "<Control-y>", "<Control-Y>", "<Prior>", "<Next>"}

        def ligar(acao, tecla):
            def rodar(evento):
                if tecla not in sempre and isinstance(evento.widget, (tk.Entry, tk.Text, tk.Spinbox)):
                    return
                acao()
            return rodar

        for tecla, acao in atalhos.items():
            raiz.bind(tecla, ligar(acao, tecla))
        # Ctrl+Shift+Z refaz (com Caps Lock, Ctrl+Z chega como "Z" sem Shift e continua desfazendo)
        raiz.bind("<Control-Z>", lambda e: self.refazer() if e.state & 1 else self.desfazer())

        def tecla_sozinha(acao):
            # Z desfaz, C copia, V cola, sem Ctrl; não atrapalha quem está digitando num campo de texto
            def rodar(evento):
                if not isinstance(evento.widget, (tk.Entry, tk.Text, tk.Spinbox)):
                    acao()
            return rodar

        for letra, acao in (("z", self.desfazer), ("c", self.copiar), ("v", self.colar)):
            raiz.bind(f"<KeyPress-{letra}>", tecla_sozinha(acao))
            raiz.bind(f"<KeyPress-{letra.upper()}>", tecla_sozinha(acao))
        def empurrar_tecla(dx, dy):
            def rodar(evento):
                if not isinstance(evento.widget, (tk.Entry, tk.Text, tk.Spinbox)):
                    self.empurrar(dx, dy)
            return rodar

        for tecla, dx, dy in (("Left", -1, 0), ("Right", 1, 0), ("Up", 0, -1), ("Down", 0, 1)):
            raiz.bind(f"<{tecla}>", empurrar_tecla(dx, dy))
            raiz.bind(f"<Shift-{tecla}>", empurrar_tecla(dx * 10, dy * 10))
        from barra_texto import BarraTexto
        self.barra_texto = BarraTexto(self)
        self.copia_texto = None
        self.tela.bind("<Triple-Button-1>", self._triplo_clique)

        self.avisar("Preparando a IA…")
        self._abrir_ao_iniciar()
        # Os cards do Continue criando são montados um pouquinho depois, para o app abrir rápido
        raiz.after(1200, self.secao_projetos.recarregar)
        self._ligar_ia()
        raiz.after(50, self._ler_fila)
        # Já deixa a IA da Ferramenta Remover carregando em outro processo: na hora de usar, está pronta
        raiz.after(4000, lambda: __import__("fotos").aquecer_em_processo())
        self._atualizar_controles()
        self.desenhar()

    def _botao(self, pai, texto, acao, cor):
        return tema.botao(pai, texto, acao, cor)

    def abrir_visualizador_3d(self):
        try:
            from visualizador_3d import abrir_em_processo
            abrir_em_processo()
        except Exception as erro:
            self.avisar(f"Não consegui abrir o Visualizador 3D: {erro}", VERMELHO)

    def _botao_icone(self, pai, nome, dica, acao):
        escala = self.raiz.winfo_fpixels("1i") / 96.0
        foto = ImageTk.PhotoImage(icones.desenhar(nome, round(20 * escala), TEXTO))
        self.fotos_icones = getattr(self, "fotos_icones", []) + [foto]
        botao = tema.botao_icone(pai, foto, acao)
        botao.pack(side="right", padx=(3, 0))
        Dica(botao, dica)
        return botao

    def avisar(self, texto, cor=APAGADO, pct=None):
        self.status.configure(text=texto, fg=cor)
        dot = getattr(self, "status_dot", None)
        if dot is not None:
            # A bolinha acompanha a mensagem: verde = deu certo, amarela = atenção, vermelha = erro
            dot.itemconfigure(self._status_bolinha, fill=cor if texto else "")
        b = getattr(self, "barra", None)
        if b is None:
            return
        if pct is None:
            if b.winfo_manager():
                b.pack_forget()
            return
        if not b.winfo_manager():
            b.pack(fill="x", padx=16, pady=(0, 4), after=self.status.master)
        b.update_idletasks()
        w = max(b.winfo_width(), 1)
        b.delete("all")
        tema.arredondado(b, 0, 1, w - 1, 7, 3, fill=tema.CARD, width=0)
        cheio = w * max(0, min(pct, 100)) / 100
        if cheio > 4:
            tema.arredondado(b, 0, 1, max(cheio, 8), 7, 3, fill=DESTAQUE, width=0)

    @property
    def pagina(self):
        return self.paginas[self.atual]

    def _atualizar_controles(self):
        tem_algo = self.selecionado is not None or any(p["elementos"] for p in self.paginas)
        if hasattr(self, "opcoes_fundo") and hasattr(self, "botao_salvar"):
            if self.pagina.get("foto"):
                self.opcoes_fundo.pack_forget()
            elif not self.opcoes_fundo.winfo_ismapped() and not self.opcoes_fundo.winfo_manager():
                self.opcoes_fundo.pack(side="right", before=self.botao_salvar)
        eh_texto = bool(self.selecionado is not None and self.selecionado.get("texto"))
        self.botao_cores.configure(state="disabled" if eh_texto or self.selecionado is None else "normal")
        self.botao_isolar.configure(state="disabled" if eh_texto or self.selecionado is None else "normal")
        self.botao_espelhar.configure(state="disabled" if eh_texto or self.selecionado is None else "normal")
        self.botao_hd.configure(state="disabled" if eh_texto or self.selecionado is None else "normal")
        foto_pronta = self.selecionado is not None and self.selecionado.get("foto") and not self.selecionado.get("_fazendo_hd")
        self.botao_restaurar.configure(state="normal" if foto_pronta else "disabled")
        self.botao_borracha.configure(state="normal" if self.pagina["elementos"] or self.borracha is not None else "disabled")
        self.botao_copiar.configure(state="normal" if tem_algo else "disabled")
        self.botao_salvar.configure(state="normal" if tem_algo else "disabled")
        self.botao_tamanho.configure(text="Tela inteira  ▾" if self.tela_inteira else f"{self.largura_pagina} × {self.altura_pagina}  ▾")
        if self.selecionado is not None:
            self.manter_interior.set(self.selecionado["interior"])

    # ------------------------------------------------------------------ IA

    def _ligar_ia(self):
        """A IA roda em outro processo: pode trabalhar à vontade sem atrapalhar a tela."""
        threading.Thread(target=self._conversar_com_ia, daemon=True).start()

    def _conversar_com_ia(self):
        try:
            self.ia_conexao, ponta = multiprocessing.Pipe()
            self.ia_processo = multiprocessing.Process(
                target=ia_trabalhador.principal, args=(ponta, os.environ["U2NET_HOME"]), daemon=True,
            )
            self.ia_processo.start()
            ponta.close()
            # Já deixa pronto o que o Manter o interior usa, sem pesar a primeira colagem
            import scipy.ndimage  # noqa: F401

            while True:
                tipo, dado = self.ia_conexao.recv()
                if tipo == "feito":
                    identificador, modo, alfa, segundos = dado
                    trabalho = self.trabalhos.pop(identificador)
                    original = trabalho["original"]
                    recorte = original.copy()
                    mascara = Image.frombytes("L", original.size, alfa)
                    recorte.putalpha(mascara)
                    refinar = modo == "rapido" and precisa_refinar(np.array(mascara), original.size)
                    # Em desenho, o traço e a cor resolvem melhor que as duas IAs; o traço vem antes porque
                    # o fundo liso aceitaria um recorte antigo, de borda transparente, com o fundo ainda em volta
                    liso = None
                    # Só em desenho: numa foto o "contorno" achava as partes escuras (o corpo do tucano) e jogava o resto fora
                    if modo == "rapido" and selecao_cor.parece_desenho(original):
                        liso = selecao_cor.tirar_fundo_pelo_contorno(original, np.array(mascara)) or selecao_cor.tirar_fundo_liso(original)
                    if liso is not None:
                        recorte, refinar = liso, False
                    elif modo == "rapido":
                        # A IA às vezes só vê a parte colorida de um objeto escuro, como o capuz de um moletom
                        pontos = selecao_cor.pontos_para_completar(original, np.array(mascara))
                        if pontos:
                            refinar = True
                            trabalho["completar"] = (pontos, alfa)
                    self.fila.put(("feito", (trabalho, modo, recorte, preencher_interior(recorte), segundos, refinar)))
                elif tipo == "falhou":
                    identificador, modo, mensagem = dado
                    self.trabalhos.pop(identificador, None)
                    logging.error("IA %s: %s", modo, mensagem)
                    self.fila.put(("falhou", (modo, mensagem)))
                else:
                    self.fila.put((tipo, dado))
        except (EOFError, OSError) as erro:
            if self.saindo:
                return
            logging.exception("A IA parou")
            self.fila.put(("erro", f"A IA parou de funcionar. Feche e abra o app de novo. ({erro})"))

    def _ler_fila(self):
        try:
            while True:
                tipo, dado = self.fila.get_nowait()
                if tipo == "pronto":
                    self.ia_pronta = True
                    if self.pendente is not None:
                        imagem, self.pendente = self.pendente, None
                        self._iniciar(imagem)
                    else:
                        self.avisar("Pronto. Copie uma imagem e cole aqui: botão direito ou Ctrl+V.")
                elif tipo == "feito":
                    self._concluir(*dado)
                elif tipo == "analisado":
                    self._iso_analisado(dado)
                elif tipo == "mascara":
                    self._iso_mascara(*dado)
                elif tipo == "mascara_cor":
                    self._iso_mascara_cor(*dado)
                elif tipo == "falhou":
                    if dado[0] == "rapido":
                        self.ocupado = False
                        self.desenhar()
                    self.avisar(f"Não consegui remover o fundo: {dado[1]}", VERMELHO)
                elif tipo == "aviso":
                    self.avisar(*dado)
                elif tipo == "hd":
                    self._hd_pronto(*dado)
                elif tipo == "recorte":
                    self.abrir_recorte()
                elif tipo == "apagar_proximo":
                    self._apagar_proximo()
                elif tipo == "restaurada":
                    self._restaurada_pronta(*dado)
                else:
                    self.ocupado = False
                    self.avisar(dado, VERMELHO)
                    self.desenhar()
        except queue.Empty:
            pass
        self.raiz.after(50, self._ler_fila)

    def _pedir_recorte(self, original, modo, pagina=None):
        self.proximo_trabalho += 1
        self.trabalhos[self.proximo_trabalho] = {"original": original, "pagina": pagina}
        self.ia_conexao.send((modo, (self.proximo_trabalho, original.size, original.tobytes())))

    def _pedir_completar(self, original, pontos, alfa):
        self.proximo_trabalho += 1
        self.trabalhos[self.proximo_trabalho] = {"original": original, "pagina": None}
        rgb = original.convert("RGB")
        self.ia_conexao.send(("completar", (self.proximo_trabalho, (original.size, rgb.tobytes(), pontos, alfa))))

    def _iniciar(self, imagem):
        self.ocupado = True
        self.avisar("Removendo o fundo…")
        self._pedir_recorte(imagem.convert("RGBA"), "rapido", self.pagina)

    def _concluir(self, trabalho, modo, recorte, cheio, segundos, refinar):
        if modo in ("preciso", "completo"):
            self._aplicar_refino(trabalho["original"], recorte, cheio)
            return
        self.ocupado = False
        logging.info("colar: imagem na tela %.2f s depois do colar (IA %.2f s)", time.perf_counter() - getattr(self, "inicio_colar", time.perf_counter()), segundos)
        pagina = trabalho["pagina"]
        # A página pode ter sumido num Desfazer enquanto a IA trabalhava
        if not any(p is pagina for p in self.paginas):
            pagina = self.pagina
        self._guardar()
        original = trabalho["original"]
        elemento = pg.novo_elemento(recorte, self.manter_interior.get(), self.largura_pagina, self.altura_pagina, preencher_interior, cheio, original)
        self._tamanho_de_tela(elemento, original)
        pagina["elementos"].append(elemento)
        pagina["mini"] = None
        if pagina is self.pagina:
            self.selecionado = elemento
        self._atualizar_controles()
        self.desenhar()
        self.desenhar_faixa()
        foto = dict(elemento)
        self.ultima_copia = original
        aviso = f"Copiado! Já pode colar. ({segundos:.1f} s)"
        if refinar:
            elemento["preciso"] = True
            if trabalho.get("completar"):
                self._pedir_completar(original, *trabalho["completar"])
            else:
                self._pedir_recorte(original, "preciso")
            aviso += " Refinando o recorte, pode continuar mexendo…"
        self._em_segundo_plano(
            lambda: copiar_imagem(pg.exportar_elemento(foto)), (aviso, VERDE),
            "Fundo removido, mas não consegui copiar. Clique em Copiar.",
        )

    def _aplicar_refino(self, original, recorte, cheio):
        """Troca o recorte em toda parte onde essa imagem está; posição, giro e cores continuam."""
        if self.janela_cores is not None or self.gesto is not None:
            self.raiz.after(250, lambda: self._aplicar_refino(original, recorte, cheio))
            return
        fotos = [f[0] for f in self.desfazer_lista + self.refazer_lista]
        afetou_pagina = False
        for paginas in [self.paginas] + fotos:
            for pagina in paginas:
                for elemento in pagina["elementos"]:
                    if elemento.get("origem") is original:
                        elemento["recorte"], elemento["cheio"], elemento["preciso"] = recorte, cheio, True
                        # Só o que entrou pelo Tirar o fundo mantém o interior ligado
                        pg.montar(elemento, preencher_interior)
                        pagina["mini"] = None
                        afetou_pagina = afetou_pagina or paginas is self.paginas
        if afetou_pagina:
            self.desenhar()
            self.desenhar_faixa()
            self.pedir_salvamento()
        escolhida = self.selecionado is not None and self.selecionado.get("origem") is original
        if escolhida and self.ultima_copia is original:
            self.copiar("Recorte refinado e copiado! Já pode colar.")
        else:
            self.avisar("Recorte refinado.", VERDE)

    def recorte_caprichado(self):
        el = self.selecionado
        if el is None or el.get("preciso") and el["recorte"] is not el.get("origem"):
            return
        if el.get("origem") is None:
            el["origem"] = el["recorte"]
        el["interior"] = True
        el["preciso"] = True
        self._pedir_recorte(el["origem"], "preciso")
        self.avisar("Fazendo o recorte caprichado, uns 10 segundos. Pode continuar mexendo…")

    def _em_segundo_plano(self, acao, aviso_ok, aviso_erro):
        """Copiar e salvar imagens grandes demoram; a tela não precisa esperar."""
        self.tarefas.put((acao, aviso_ok, aviso_erro))

    def _fazer_tarefas(self):
        while True:
            acao, aviso_ok, aviso_erro = self.tarefas.get()
            try:
                acao()
                if aviso_ok is not None:
                    self.fila.put(("aviso", aviso_ok))
            except Exception:
                logging.exception(aviso_erro)
                self.fila.put(("aviso", (aviso_erro, VERMELHO)))
            finally:
                self.tarefas.task_done()

    def _texto_da_area(self):
        try:
            return self.raiz.clipboard_get()
        except tk.TclError:
            return None

    def colar(self):
        if self.janela_cores is not None or self.isolar is not None:
            return
        if self.edicao_texto is not None:
            return
        copia = self.copia_texto
        if copia is not None and self._texto_da_area() == copia["texto"].get("texto", ""):
            self._guardar()
            nova = pg.copiar_elemento(copia)
            nova["x"] = min(nova["x"] + 30, self.largura_pagina)
            nova["y"] = min(nova["y"] + 30, self.altura_pagina)
            copia["x"], copia["y"] = nova["x"], nova["y"]   # colar de novo continua a escadinha
            self.pagina["elementos"].append(nova)
            self.selecionado = nova
            self._mudou_imagem()
            self.avisar("Texto colado. Ctrl+Z desfaz.", VERDE)
            return
        pagina_foto = bool(self.pagina.get("foto"))
        if self.ocupado and self.tirar_fundo.get() and not pagina_foto:
            self.avisar("Espere terminar de remover o fundo da imagem anterior.", AMARELO)
            return
        self.inicio_colar = time.perf_counter()
        try:
            imagem = ler_area_de_transferencia()
        except Exception:
            logging.exception("Falha ao ler a área de transferência")
            imagem = None
        # Tempos de cada colagem no log, para achar o que demora no PC de quem usa
        logging.info("colar: área de transferência lida em %.2f s, imagem %s, IA pronta %s, ocupado %s",
                     time.perf_counter() - self.inicio_colar, None if imagem is None else imagem.size, self.ia_pronta, self.ocupado)
        if imagem is None:
            texto_copiado = self._texto_da_area()
            if texto_copiado and texto_copiado.strip():
                # Texto copiado de outro lugar vira uma caixa de texto, como no Canva
                elemento = self._novo_texto({"texto": texto_copiado.replace("\r\n", "\n"), "tamanho": 40, "largura": 900})
                self._terminar_edicao_texto()
                self.selecionado = elemento
                self.desenhar()
                return
            self.avisar("Não tem imagem copiada. Copie uma e cole de novo.", AMARELO)
            return
        if max(imagem.size) > LADO_MAXIMO_COLAR:
            # Foto de celular ou de site, enorme: tirar o fundo dela levava uns 8 s; reduzida, uns 3 s,
            # e continua maior que a página (1920)
            escala = LADO_MAXIMO_COLAR / max(imagem.size)
            imagem = imagem.resize((round(imagem.width * escala), round(imagem.height * escala)), Image.Resampling.LANCZOS)
        if pagina_foto or not self.tirar_fundo.get():
            self.colar_sem_ia(imagem)
            return
        if not self.ia_pronta:
            self.pendente = imagem
            self.avisar("Imagem recebida. Terminando de preparar a IA…")
            return
        self._iniciar(imagem)

    def _tamanho_de_tela(self, elemento, original):
        """Recorte de tela (Print Screen) colado: fica do mesmo tamanho que estava na tela, não no da página."""
        if original is None or getattr(self, "recorte_copiado", None) != original.size:
            return
        self.recorte_copiado = None
        elemento["escala"] = min(1 / max(self.fator, 1e-6), 0.95 * self.largura_pagina / original.width, 0.95 * self.altura_pagina / original.height)
        elemento["_cache"] = None

    def colar_sem_ia(self, imagem):
        self._guardar()
        convertida = imagem.convert("RGBA")
        elemento = pg.novo_elemento(convertida, False, self.largura_pagina, self.altura_pagina, preencher_interior, None, convertida)
        self._tamanho_de_tela(elemento, convertida)
        elemento["foto"] = bool(self.pagina.get("foto"))   # na página foto: libera as opções de foto
        self.pagina["elementos"].append(elemento)
        self.pagina["mini"] = None
        self.selecionado = elemento
        self._atualizar_controles()
        self.desenhar()
        self.desenhar_faixa()
        self.avisar(f"Imagem colada na página {self.atual + 1}.", VERDE)

    # ------------------------------------------------------------------ Desfazer

    def _foto(self):
        indice = None
        if self.selecionado is not None:
            indice = next((i for i, e in enumerate(self.pagina["elementos"]) if e is self.selecionado), None)
        return pg.foto_do_documento(self.paginas), self.atual, indice, self.largura_pagina, self.altura_pagina

    def _guardar(self):
        self._momento_guardar = time.time()
        self.desfazer_lista.append(self._foto())
        del self.desfazer_lista[:-LIMITE_DESFAZER]
        self.refazer_lista.clear()
        self.alterado = True
        self.pedir_salvamento()

    # ------------------------------------------------------------------ Projetos

    def _pasta_projeto(self, identificador=None):
        return PASTA_PROJETOS / (identificador or self.projeto_id)

    def _mostrar_nome(self):
        self.raiz.title(f"{self.projeto_nome} - Photoshop")

    def _comecar_vazio(self):
        self.projeto_id, self.projeto_nome, self.nomes_imagem = pj.novo_id(), pj.proximo_nome(PASTA_PROJETOS), {}
        self.paginas, self.atual, self.selecionado = [pg.nova_pagina()], 0, None
        self.largura_pagina, self.altura_pagina = 1920, 1080
        self.tela_inteira = False
        self._mostrar_nome()

    def _abrir_ao_iniciar(self):
        """Volta para o último projeto; se ele não abrir, segue para o próximo em vez de travar."""
        lista = pj.listar(PASTA_PROJETOS)
        ultimo = pj.ler_ultimo(PASTA_PROJETOS)
        lista.sort(key=lambda p: p["id"] != ultimo)
        for projeto in lista:
            try:
                self._carregar_projeto(projeto["id"])
                self.avisar(f"Voltei em {self.projeto_nome}, do jeito que você deixou. Preparando a IA…")
                return
            except Exception:
                logging.exception("Não consegui abrir o projeto %s", projeto["id"])
        self._comecar_vazio()

    def _carregar_projeto(self, identificador):
        dados, paginas, nomes = pj.carregar(self._pasta_projeto(identificador))
        novas = []
        fundos = dados.get("fundos", [])
        de_foto = dados.get("paginas_foto", [])
        for n, elementos in enumerate(paginas):
            for el in elementos:
                pg.montar(el, preencher_interior)
            novas.append({"elementos": elementos, "mini": None, "fundo": fundos[n] if n < len(fundos) else None,
                          "foto": n < len(de_foto) and de_foto[n]})
        self.paginas = novas or [pg.nova_pagina()]
        self.atual = min(dados.get("atual", 0), len(self.paginas) - 1)
        self.largura_pagina, self.altura_pagina = dados.get("largura", 1920), dados.get("altura", 1080)
        self.tela_inteira = dados.get("tela_inteira", False)
        self.projeto_id, self.projeto_nome, self.nomes_imagem = identificador, dados.get("nome", identificador), nomes
        self.selecionado = None
        self.desfazer_lista, self.refazer_lista = [], []
        pj.marcar_ultimo(PASTA_PROJETOS, identificador)
        self._mostrar_nome()

    def pedir_salvamento(self):
        if self.espera_salvar is not None:
            self.raiz.after_cancel(self.espera_salvar)
        self.espera_salvar = self.raiz.after(ESPERA_SALVAR, self.salvar_projeto)

    def salvar_projeto(self):
        self.espera_salvar = None
        # Salvamento automático pode acontecer no meio da digitação: os parâmetros já são atuais,
        # então gravamos sem fechar a caixa (trocar de projeto/sair continua terminando a edição antes).
        if self.gesto is not None or self.janela_cores is not None or self.isolar is not None or (self.borracha and self.borracha["traco"]):
            self.pedir_salvamento()
            return
        self._gravar_agora()

    def _gravar_agora(self):
        """Projeto novo e vazio não vira pasta; o resto vai para o disco sem segurar a tela."""
        if self.espera_salvar is not None:
            self.raiz.after_cancel(self.espera_salvar)
            self.espera_salvar = None
        pasta = self._pasta_projeto()
        if not pasta.exists() and not any(p["elementos"] for p in self.paginas):
            return
        estado = pj.foto(self.projeto_nome, self.paginas, self.atual, self.largura_pagina, self.altura_pagina, self.tela_inteira)
        identificador, nomes = self.projeto_id, self.nomes_imagem
        capa = self._capa_atual()
        if hasattr(self, "secao_projetos"):
            self.secao_projetos.desatualizar()

        def gravar():
            pj.gravar(pasta, estado, nomes)
            if capa is not None:
                pj.gravar_capa(pasta, capa)
            pj.marcar_ultimo(PASTA_PROJETOS, identificador)

        self.tarefas.put((gravar, None, "Não consegui salvar o projeto. Confira o espaço no disco."))

    def _pode_trocar_projeto(self):
        self.sair_borracha()
        if self.edicao_texto is not None:
            self._terminar_edicao_texto()
        if self.janela_cores is not None or self.isolar is not None:
            self.avisar("Termine o que está fazendo antes de trocar de projeto.", AMARELO)
            return False
        if self.ocupado or self.trabalhos:
            self.avisar("Espere terminar de remover o fundo antes de trocar de projeto.", AMARELO)
            return False
        return True

    def _depois_de_trocar(self):
        self.camadas = None
        self.desfazer_lista, self.refazer_lista = [], []
        self._atualizar_controles()
        self.desenhar()
        self.desenhar_faixa()
        self.secao_projetos.desatualizar()
        self.secao_projetos.ver_se_aparece()

    def novo_projeto(self):
        if not self._pode_trocar_projeto():
            return
        self._gravar_agora()
        self._comecar_vazio()
        self._depois_de_trocar()
        self.avisar(f"{self.projeto_nome} criado. O anterior continua guardado em Projetos.", VERDE)

    def abrir_projeto(self, identificador):
        if identificador == self.projeto_id or not self._pode_trocar_projeto():
            return
        self._gravar_agora()
        self.tarefas.join()
        try:
            self._carregar_projeto(identificador)
        except Exception:
            logging.exception("Não consegui abrir o projeto %s", identificador)
            self.avisar("Não consegui abrir esse projeto.", VERMELHO)
            return
        self._depois_de_trocar()
        self.avisar(f"{self.projeto_nome} aberto.", VERDE)

    def renomear_projeto(self):
        nome = simpledialog.askstring("Renomear projeto", "Novo nome:", initialvalue=self.projeto_nome, parent=self.raiz)
        if nome and nome.strip():
            self.projeto_nome = nome.strip()
            self._mostrar_nome()
            self._gravar_agora()

    def apagar_projeto(self, identificador, nome):
        if not self._pode_trocar_projeto():
            return
        if not messagebox.askyesno("Apagar projeto", f"Apagar \"{nome}\" para sempre? Isso não pode ser desfeito.", parent=self.raiz, icon="warning"):
            return
        atual = identificador == self.projeto_id
        if atual and self.espera_salvar is not None:
            self.raiz.after_cancel(self.espera_salvar)
            self.espera_salvar = None
        self.tarefas.join()
        pj.apagar(self._pasta_projeto(identificador))
        if atual:
            restantes = pj.listar(PASTA_PROJETOS)
            if restantes:
                self._carregar_projeto(restantes[0]["id"])
            else:
                self._comecar_vazio()
            self._depois_de_trocar()
        self.avisar(f"{nome} apagado.")

    def _capa_atual(self):
        """A 1ª página do projeto aberto, pequena, para o card do Continue criando."""
        try:
            fator = pj.LADO_CAPA / max(self.largura_pagina, self.altura_pagina)
            return pg.desenhar_pagina(self.paginas[0], self.largura_pagina, self.altura_pagina, fator)
        except Exception:
            logging.exception("Não consegui fazer a capa do projeto")
            return None

    def capa_de_projeto(self, identificador):
        """Capa de um projeto guardado que ainda não tem (de antes do Continue criando): abre e desenha a 1ª página."""
        pasta = self._pasta_projeto(identificador)
        dados, paginas, _nomes = pj.carregar(pasta)
        elementos = paginas[0] if paginas else []
        for el in elementos:
            pg.montar(el, preencher_interior)
        fundos = dados.get("fundos") or [None]
        pagina = {"elementos": elementos, "mini": None, "fundo": fundos[0]}
        largura, altura = dados.get("largura", 1920), dados.get("altura", 1080)
        imagem = pg.desenhar_pagina(pagina, largura, altura, pj.LADO_CAPA / max(largura, altura))
        pj.gravar_capa(pasta, imagem)
        return pasta / pj.CAPA

    def renomear_projeto_id(self, identificador, nome_atual):
        """Renomear qualquer projeto (o aberto ou um guardado). Devolve o nome novo, ou None."""
        nome = simpledialog.askstring("Renomear projeto", "Novo nome:", initialvalue=nome_atual, parent=self.raiz)
        return self.renomear_projeto_para(identificador, nome_atual, nome)

    def renomear_projeto_para(self, identificador, nome_atual, nome):
        """Troca o nome de um projeto (o aberto ou um guardado). Devolve o nome novo, ou None se nada mudou."""
        if not nome or not nome.strip() or nome.strip() == nome_atual:
            return None
        nome = nome.strip()
        if identificador == self.projeto_id:
            self.projeto_nome = nome
            self._mostrar_nome()
            if self._pasta_projeto().exists():
                self._gravar_agora()
                self.tarefas.join()
        else:
            pj.renomear(self._pasta_projeto(identificador), nome)
        self.avisar(f"Projeto renomeado para {nome}.", VERDE)
        return nome

    def apagar_projeto_x(self, identificador, nome):
        """X do card: sem perguntar, vai para a lixeira; Ctrl+Z (ou Desfazer) traz de volta."""
        if not self._pode_trocar_projeto():
            return
        atual = identificador == self.projeto_id
        if atual:
            if self.espera_salvar is not None:
                self.raiz.after_cancel(self.espera_salvar)
                self.espera_salvar = None
            if self._pasta_projeto().exists() and any(p["elementos"] for p in self.paginas):
                self._gravar_agora()   # vai para a lixeira do jeito que estava na tela
        self.tarefas.join()
        if self._pasta_projeto(identificador).exists():
            try:
                pj.mandar_para_lixeira(PASTA_PROJETOS, identificador)
            except OSError:
                logging.exception("Não consegui apagar o projeto %s", identificador)
                self.avisar("Não consegui apagar esse projeto (algum arquivo dele está aberto?).", VERMELHO)
                return
            self.projetos_apagados.append((identificador, nome, time.time(), atual))
        # (projeto novo, vazio e nunca gravado: não tem o que guardar, só some)
        if atual:
            restantes = pj.listar(PASTA_PROJETOS)
            if restantes:
                self._carregar_projeto(restantes[0]["id"])
            else:
                self._comecar_vazio()
            self._depois_de_trocar()
        self.secao_projetos.desatualizar()
        self.secao_projetos.recarregar()
        self.avisar(f"\"{nome}\" apagado. Ctrl+Z traz de volta.", AMARELO)

    def desfazer_apagar_projeto(self):
        identificador, nome, _quando, era_o_aberto = self.projetos_apagados.pop()
        if not pj.tirar_da_lixeira(PASTA_PROJETOS, identificador):
            self.avisar(f"Não achei \"{nome}\" na lixeira.", VERMELHO)
            return
        if era_o_aberto and self._pode_trocar_projeto():
            self._gravar_agora()
            self.tarefas.join()
            self._carregar_projeto(identificador)
            self._depois_de_trocar()
        self.secao_projetos.desatualizar()
        self.secao_projetos.recarregar()
        self.avisar(f"\"{nome}\" voltou!", VERDE)

    def abrir_continue_criando(self):
        self.ir_para_projetos()

    def menu_projetos(self):
        self._gravar_agora()
        self.tarefas.join()
        cores = tema.estilo_menu()
        menu = tk.Menu(self.raiz, **cores)
        menu.add_command(label="+  Novo projeto", command=self.novo_projeto)
        menu.add_command(label="Renomear este projeto…", command=self.renomear_projeto)
        lista = pj.listar(PASTA_PROJETOS)
        if lista:
            menu.add_separator()
        for projeto in lista:
            sub = tk.Menu(menu, **cores)
            sub.add_command(label="Abrir", command=lambda i=projeto["id"]: self.abrir_projeto(i))
            sub.add_command(label="Apagar…", command=lambda i=projeto["id"], n=projeto["nome"]: self.apagar_projeto(i, n))
            marca = "●  " if projeto["id"] == self.projeto_id else "    "
            menu.add_cascade(label=marca + projeto["nome"], menu=sub)
        b = self.botao_projetos
        menu.tk_popup(b.winfo_rootx(), b.winfo_rooty() - 30 - 26 * min(len(lista) + 3, 14))

    def _restaurar(self, foto):
        self.paginas, self.atual, indice, self.largura_pagina, self.altura_pagina = foto
        self.pedir_salvamento()
        self.selecionado = self.pagina["elementos"][indice] if indice is not None else None
        self._atualizar_controles()
        self.desenhar()
        self.desenhar_faixa()

    def desfazer(self):
        if self.isolar is not None:
            self._iso_desfazer()
            return
        if self.janela_cores is not None:
            self.janela_cores.desfazer()
            return
        # Projeto apagado no X do card: se foi a última coisa feita, o Ctrl+Z traz ele de volta
        if self.projetos_apagados and (not self.desfazer_lista or self.projetos_apagados[-1][2] >= getattr(self, "_momento_guardar", 0)):
            self.desfazer_apagar_projeto()
            return
        if self.desfazer_lista:
            self.refazer_lista.append(self._foto())
            self._restaurar(self.desfazer_lista.pop())
            self.avisar("Desfeito.")

    def refazer(self):
        if self.isolar is not None:
            return
        if self.janela_cores is not None:
            self.janela_cores.refazer()
            return
        if self.refazer_lista:
            self.desfazer_lista.append(self._foto())
            self._restaurar(self.refazer_lista.pop())
            self.avisar("Refeito.")

    # ------------------------------------------------------------------ Páginas

    def adicionar_pagina(self):
        if self.janela_cores is not None or self.isolar is not None:
            return
        self._guardar()
        # Saindo de uma página foto (fundo preto), a página normal volta ao fundo branco
        fundo = None if self.pagina.get("foto") else self.pagina.get("fundo")
        self.paginas.insert(self.atual + 1, pg.nova_pagina(fundo))
        self.ir_para(self.atual + 1)
        self.avisar(f"Página {self.atual + 1} adicionada.", VERDE)

    def adicionar_pagina_foto(self):
        """Página foto: igual à normal, mas o Ctrl+V cola a foto inteira (não tira o fundo)."""
        if self.janela_cores is not None or self.isolar is not None:
            return
        self._guardar()
        self.paginas.insert(self.atual + 1, pg.nova_pagina("#000000", foto=True))   # fundo preto: para diferenciar das páginas normais
        self.ir_para(self.atual + 1)
        self.avisar(f"Página foto {self.atual + 1} adicionada. Cole com Ctrl+V: a foto entra inteira.", VERDE)

    def ir_para(self, indice):
        if self.janela_cores is not None or self.isolar is not None or not 0 <= indice < len(self.paginas):
            return
        if self.edicao_texto is not None:
            self._terminar_edicao_texto()
        self.atual = indice
        self.selecionado = None
        self.pedir_salvamento()
        self._atualizar_controles()
        self.desenhar()
        self.desenhar_faixa()
        self.raiz.after_idle(self._mostrar_atual)

    def _mostrar_atual(self):
        caixa = self.faixa.bbox(f"pagina{self.atual}")
        total = self.faixa.bbox("all")
        if not caixa or not total:
            return
        largura = self.faixa.winfo_width()
        if total[2] > largura:
            self.faixa.xview_moveto(max(caixa[0] - 20, 0) / total[2])

    def duplicar_pagina(self, indice):
        self._guardar()
        copia = {"elementos": pg.copiar_elementos(self.paginas[indice]), "mini": None, "fundo": self.paginas[indice].get("fundo"),
                 "foto": self.paginas[indice].get("foto", False)}
        self.paginas.insert(indice + 1, copia)
        self.ir_para(indice + 1)
        self.avisar(f"Página {indice + 1} duplicada.", VERDE)

    def excluir_pagina(self, indice):
        self._guardar()
        del self.paginas[indice]
        if not self.paginas:
            self.paginas.append(pg.nova_pagina())
        self.atual = min(indice, len(self.paginas) - 1)
        self.ir_para(self.atual)
        self.avisar("Página excluída. Ctrl+Z desfaz.")

    def mover_pagina(self, indice, destino):
        if not 0 <= destino < len(self.paginas):
            return
        self._guardar()
        self.paginas.insert(destino, self.paginas.pop(indice))
        self.ir_para(destino)

    def escolher_tamanho(self, largura, altura):
        self.tela_inteira = False
        self.mudar_tamanho(largura, altura)
        self._atualizar_controles()
        self.desenhar()
        self.pedir_salvamento()

    def usar_tela_inteira(self):
        self.tela_inteira = True
        self.mudar_tamanho(max(self.tela.winfo_width(), 40), max(self.tela.winfo_height(), 40))
        self._atualizar_controles()
        self.desenhar()
        self.desenhar_faixa()
        self.pedir_salvamento()

    def _seguir_a_janela(self, largura, altura):
        """A página vira o tamanho da área: nada muda de escala, e tudo continua centralizado."""
        if (largura, altura) == (self.largura_pagina, self.altura_pagina):
            return
        if self.gesto is not None or self.janela_cores is not None or self.isolar is not None or self.borracha is not None:
            return
        dx, dy = (largura - self.largura_pagina) / 2, (altura - self.altura_pagina) / 2
        for pagina in self.paginas:
            pagina["mini"] = None
            for elemento in pagina["elementos"]:
                elemento["x"] += dx
                elemento["y"] += dy
        self.largura_pagina, self.altura_pagina = largura, altura
        if self.espera_faixa is None:
            self.espera_faixa = self.raiz.after(200, self._faixa_depois_de_mudar)
        self.pedir_salvamento()

    def _faixa_depois_de_mudar(self):
        self.espera_faixa = None
        self.desenhar_faixa()

    def mudar_tamanho(self, largura, altura):
        if (largura, altura) == (self.largura_pagina, self.altura_pagina):
            return
        self._guardar()
        # Mantém cada imagem na mesma posição relativa, com a escala da menor mudança
        fx, fy = largura / self.largura_pagina, altura / self.altura_pagina
        fator = min(fx, fy)
        for pagina in self.paginas:
            pagina["mini"] = None
            for elemento in pagina["elementos"]:
                elemento["x"] *= fx
                elemento["y"] *= fy
                elemento["escala"] *= fator
                elemento["_cache"] = None
        self.largura_pagina, self.altura_pagina = largura, altura
        self._atualizar_controles()
        self.desenhar()
        self.desenhar_faixa()

    def _menu_pagina(self, evento, indice):
        menu = tk.Menu(self.raiz, **tema.estilo_menu())
        menu.add_command(label="Duplicar página", command=lambda: self.duplicar_pagina(indice))
        menu.add_command(label="Mover para a esquerda", command=lambda: self.mover_pagina(indice, indice - 1), state="normal" if indice else "disabled")
        menu.add_command(
            label="Mover para a direita", command=lambda: self.mover_pagina(indice, indice + 1),
            state="normal" if indice < len(self.paginas) - 1 else "disabled",
        )
        menu.add_separator()
        menu.add_command(label="Excluir página", command=lambda: self.excluir_pagina(indice))
        menu.tk_popup(evento.x_root, evento.y_root)

    def _mexeu_faixa(self, primeiro, ultimo):
        self._rolagem = (float(primeiro), float(ultimo))
        self._pintar_barra()

    def _mostrar_barra(self, _e=None):
        self._barra_visivel = True
        self._pintar_barra()

    def _talvez_esconder_barra(self, _e=None):
        def checar():
            x, y = self.raiz.winfo_pointerxy()
            dentro = self.raiz.winfo_containing(x, y)
            if dentro not in (self.faixa, self.barra_faixa):
                self._barra_visivel = False
                self._pintar_barra()
        self.raiz.after(120, checar)

    def _pintar_barra(self):
        b = self.barra_faixa
        b.delete("all")
        primeiro, ultimo = self._rolagem
        if not self._barra_visivel or ultimo - primeiro >= 0.999:
            return
        largura = b.winfo_width()
        x0, x1 = 2 + primeiro * (largura - 4), 2 + ultimo * (largura - 4)
        b.create_line(x0 + 3, 4, max(x1 - 3, x0 + 3), 4, width=6, capstyle="round", fill=tema.APAGADO)

    def _arrastar_barra(self, evento):
        primeiro, ultimo = self._rolagem
        tamanho = ultimo - primeiro
        largura = max(self.barra_faixa.winfo_width() - 4, 1)
        self.faixa.xview_moveto(min(max((evento.x - 2) / largura - tamanho / 2, 0), 1 - tamanho))

    @staticmethod
    def _arredondar(imagem, raio, fundo):
        imagem = imagem.convert("RGBA")
        g = 3
        mascara = Image.new("L", (imagem.width * g, imagem.height * g), 0)
        ImageDraw.Draw(mascara).rounded_rectangle((0, 0, imagem.width * g - 1, imagem.height * g - 1), raio * g, fill=255)
        mascara = mascara.resize(imagem.size, Image.Resampling.LANCZOS)
        base = Image.new("RGBA", imagem.size, fundo)
        base.paste(imagem, mask=mascara)
        return base

    def _retangulo_redondo(self, c, x0, y0, x1, y1, r, **opcoes):
        pontos = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
        return c.create_polygon(pontos, smooth=True, **opcoes)

    def desenhar_faixa(self):
        f = self.faixa
        f.delete("all")
        self.fotos_mini = []
        largura = max(round(ALTURA_MINI * self.largura_pagina / self.altura_pagina), 30)
        fator = ALTURA_MINI / self.altura_pagina
        x = 2
        for i, pagina in enumerate(self.paginas):
            if pagina.get("mini") is None:
                pagina["mini"] = pg.desenhar_pagina(pagina, self.largura_pagina, self.altura_pagina, fator)
            foto = ImageTk.PhotoImage(pagina["mini"])
            self.fotos_mini.append(foto)
            marca, grupo, fechar = f"pagina{i}", f"grupo{i}", f"fechar{i}"
            escolhida = i == self.atual
            # Como no Canva: miniatura arredondada, número no canto de baixo e, passando o mouse, um X no canto de cima
            foto = ImageTk.PhotoImage(self._arredondar(pagina["mini"], 8, FUNDO))
            self.fotos_mini[-1] = foto
            w, h = foto.width(), foto.height()
            f.create_image(x, 2, image=foto, anchor="nw", tags=(marca, grupo))
            self._retangulo_redondo(f, x - 1, 1, x + w, 2 + h, 9, fill="", outline=DESTAQUE if escolhida else tema.BORDA,
                                    width=3 if escolhida else 1, tags=(marca, grupo, f"moldura{i}"))
            rotulo = str(i + 1)
            f.create_text(x + 9, h - 3, text=rotulo, anchor="sw", fill="#000000", font=("Segoe UI Semibold", 12), tags=(marca, grupo))
            f.create_text(x + 8, h - 4, text=rotulo, anchor="sw", fill="#ffffff", font=("Segoe UI Semibold", 12), tags=(marca, grupo))
            f.create_oval(x + w - 24, 6, x + w - 6, 24, fill="#202024", outline="", state="hidden", tags=(fechar, grupo))
            f.create_text(x + w - 15, 15, text="✕", fill="#ffffff", font=("Segoe UI", 8), state="hidden", tags=(fechar, grupo))
            f.tag_bind(marca, "<Button-1>", lambda _e, n=i: (self.ir_para(n), f.focus_set()))
            f.tag_bind(marca, "<Button-3>", lambda e, n=i: self._menu_pagina(e, n))
            f.tag_bind(fechar, "<Button-1>", lambda _e, n=i: self.excluir_pagina(n))
            f.tag_bind(fechar, "<Enter>", lambda _e: f.configure(cursor="hand2"))
            f.tag_bind(fechar, "<Leave>", lambda _e: f.configure(cursor=""))

            def entrar(_e, n=i, t=fechar):
                f.itemconfigure(t, state="normal")
                if n != self.atual:
                    f.itemconfigure(f"moldura{n}", outline=tema.PASSANDO)

            def sair(_e, n=i, t=fechar):
                f.itemconfigure(t, state="hidden")
                if n != self.atual:
                    f.itemconfigure(f"moldura{n}", outline=tema.BORDA)

            f.tag_bind(grupo, "<Enter>", entrar)
            f.tag_bind(grupo, "<Leave>", sair)
            x += largura + 12
        meio = 2 + ALTURA_MINI / 2
        botoes = (
            ("adicionar", 2, meio - 2, "+  Adicionar página", self.adicionar_pagina),
            ("adicionar_foto", meio + 2, 2 + ALTURA_MINI, "+  Adicionar página foto", self.adicionar_pagina_foto),
        )
        for marca, topo, base, texto, acao in botoes:
            f.create_rectangle(x, topo, x + 170, base, fill=tema.CARD, outline=tema.BORDA, dash=(3, 3), tags=(marca,))
            f.create_text(x + 85, (topo + base) / 2, text=texto, fill=TEXTO, font=("Segoe UI Semibold", 9), tags=(marca,))
            f.tag_bind(marca, "<Button-1>", lambda _e, a=acao: a())
            f.tag_bind(marca, "<Enter>", lambda _e: (f.configure(cursor="hand2"),))
            f.tag_bind(marca, "<Leave>", lambda _e: f.configure(cursor=""))
        f.configure(scrollregion=(0, 0, x + 174, ALTURA_MINI + 24))

    # ------------------------------------------------------------------ Imagem selecionada

    def tirar_selecao(self):
        if self.barra_texto.popup is not None:
            self.barra_texto.fechar_popup()
            return
        if self.edicao_texto is not None:
            self._terminar_edicao_texto()
            return
        if self.modo_texto is not None:
            self.modo_texto = None
            self.tela.configure(cursor="")
            self.cursor_atual = ""
            self.avisar("")
            return
        if self.apagando is not None:
            self.sair_apagar()
            return
        if self.pegando_cor:
            self.pegando_cor = False
            if self.cor_para_fundo:
                self.cor_para_fundo = False
                self.desenhar_bolinhas()
            self.tela.configure(cursor="")
            self.cursor_atual = ""
            self.avisar("")
            return
        if self.escolhendo_parte is not None:
            devolver, self.escolhendo_parte = self.escolhendo_parte, None
            self.avisar("")
            devolver(None)
            return
        if self.borracha is not None:
            self.sair_borracha()
            return
        if self.balde is not None:
            self.sair_balde()
            return
        if self.isolar is not None:
            self.sair_isolar()
            return
        if self.janela_cores is None and self.selecionado is not None:
            self.selecionado = None
            self._atualizar_controles()
            self.desenhar()

    def _mudou_imagem(self):
        self.pagina["mini"] = None
        self._atualizar_controles()
        self.desenhar()
        self.desenhar_faixa()

    def excluir(self):
        if self.edicao_texto is not None:
            return
        if self.janela_cores is None and self.isolar is None and self.selecionado is not None:
            self._guardar()
            texto = bool(self.selecionado.get("texto"))
            self.pagina["elementos"] = [e for e in self.pagina["elementos"] if e is not self.selecionado]
            self.selecionado = None
            self._mudou_imagem()
            self.avisar(("Texto" if texto else "Imagem") + " excluído. Ctrl+Z desfaz.")

    def duplicar(self):
        self._terminar_edicao_texto()
        if self.janela_cores is None and self.isolar is None and self.selecionado is not None:
            self._guardar()
            copia = pg.copiar_elemento(self.selecionado)
            copia["x"] += 30
            copia["y"] += 30
            self.pagina["elementos"].append(copia)
            self.selecionado = copia
            self._mudou_imagem()

    def empurrar(self, dx, dy):
        if self.janela_cores is None and self.isolar is None and self.selecionado is not None:
            self._guardar()
            self.selecionado["x"] += dx
            self.selecionado["y"] += dy
            self._mudou_imagem()

    def mudar_ordem(self, frente):
        lista = self.pagina["elementos"]
        if self.selecionado is None or len(lista) < 2:
            return
        self._guardar()
        lista[:] = [e for e in lista if e is not self.selecionado]
        lista.insert(len(lista) if frente else 0, self.selecionado)
        self._mudou_imagem()

    def girar(self, graus):
        if self.selecionado is not None:
            self._guardar()
            self.selecionado["angulo"] = self._normalizar(self.selecionado["angulo"] + graus)
            self._mudou_imagem()

    def espelhar(self):
        el = self.selecionado
        if el is None or self.janela_cores is not None or self.isolar is not None:
            return
        self._guardar()
        for chave in ("recorte", "cheio"):
            if el.get(chave) is not None:
                el[chave] = ImageOps.mirror(el[chave])
        # Sem origem, um refino que ainda esteja a caminho não desfaz o espelho
        el["origem"], el["preciso"] = None, True
        el["angulo"] = self._normalizar(-el["angulo"])
        pg.montar(el, preencher_interior)
        self._mudou_imagem()
        self.copiar("Espelhada e copiada! Já pode colar.")

    def deixar_em_hd(self):
        """A IA de desenhos aumenta e limpa a imagem selecionada; na página ela fica do mesmo tamanho."""
        import hd

        self._efeito_ia("Deixando em HD", hd.melhorar, "Pronto, em HD!")

    def adicionar_contorno(self):
        """Contorno preto liso na silhueta inteira, no padrão do puffle preto de boné; também cobre contorno falhado."""
        import contorno

        el = self.selecionado
        if el is None:
            return
        nova, fator = contorno.contornar(el["imagem"])
        self._guardar()
        # A imagem cresce igual dos dois lados: o centro não muda, então ela continua no mesmo lugar.
        # Se ganhou resolução (fator), a escala diminui na mesma medida e o tamanho na página não muda.
        el.update(recorte=nova, cheio=None, origem=None, preciso=True, interior=False, ajustes=[], imagem=nova, _cache=None)
        el["escala"] = el["escala"] / fator
        self._mudou_imagem()
        self.avisar("Contorno adicionado! Ctrl+Z desfaz.", VERDE)

    def abrir_recorte(self):
        """Recorte de tela em retângulo, como o do Lightshot. Funciona por cima de tudo, inclusive com a
        janela de Matiz/saturação, o Isolar ou outra ferramenta abertos (o recorte só copia, não mexe nelas)."""
        if any(isinstance(w, recorte_tela.RecorteTela) for w in self.raiz.winfo_children()):
            return

        def copiar(img):
            self.recorte_copiado = img.size   # ao colar, mantém o tamanho da tela
            self._em_segundo_plano(lambda: copiar_imagem(img), ("Recorte copiado! Já pode colar.", VERDE), "Não consegui copiar o recorte.")

        recorte_tela.RecorteTela(self.raiz, self.colar_sem_ia, copiar, self.avisar)

    def abrir_restauracao(self):
        """Janela com modos, intensidade, rostos, resolução, antes/depois e zoom 100%; Aplicar troca a imagem (Ctrl+Z volta)."""
        import janela_restauracao

        el = self.selecionado
        if el is None:
            return

        def aplicar(nova, relatorio):
            antes = el["imagem"]
            self._hd_pronto(el, antes, nova, nova.width / antes.width, "Foto restaurada!")

        janela_restauracao.JanelaRestauracao(self.raiz, el["imagem"], aplicar)

    def etapa_restauracao(self, nome, rotulo):
        from restauracao import pipeline

        def rodar(imagem, progresso):
            nova, texto = pipeline.etapa(imagem, nome, 1.0, progresso)
            self.fila.put(("aviso", (texto, VERDE)))
            return nova, nova.width / imagem.width

        self._efeito_ia(rotulo, rodar, f"{rotulo}: pronto!")

    def hd_para_foto(self):
        import fotos

        self._efeito_ia("Deixando a foto em HD", fotos.hd_foto, "Pronto, foto em HD!")

    def melhorar_rostos(self):
        import fotos

        def rostos(imagem, progresso):
            nova, quantos = fotos.melhorar_rostos(imagem, progresso=progresso)
            return (nova, 1.0) if nova is not None else (None, "Não achei rosto nessa imagem.")

        self._efeito_ia("Melhorando os rostos", rostos, "Pronto, rostos melhorados!")

    # Apagar objeto: pinta por cima com o mouse e, ao soltar, o LaMa completa o fundo
    PINCEL_APAGAR = 26

    def abrir_texto(self, editar=None):
        """Botão T: clique/arraste na página para criar; com um elemento, entra direto na edição."""
        if self.edicao_texto is not None:
            if editar is None or editar is self.edicao_texto.elemento:
                self._terminar_edicao_texto()
                return
            self._terminar_edicao_texto()
        if editar is not None:
            if any(e is editar for p in self.paginas for e in p["elementos"]):
                self.selecionado = editar
                self._comecar_edicao_texto(editar)
            return
        if self.modo_texto is not None or self.barra_texto.painel_inserir is not None:
            self.barra_texto.fechar_inserir()
            self.modo_texto = None
            self.tela.configure(cursor="")
            self.cursor_atual = ""
            self.avisar("")
            return
        if self.janela_cores is not None or self.isolar is not None or self.borracha is not None:
            return
        self.sair_balde()
        # Painel do Canva: Título / Subtítulo / Corpo; clicar na página também cria uma caixa ali
        self.modo_texto = {"inicio": None}
        self.tela.configure(cursor="xterm")
        self.cursor_atual = "xterm"
        self.barra_texto.abrir_inserir(self.botao_texto)
        self.avisar("Escolha título, subtítulo ou corpo — ou clique/arraste na página. Esc desiste.", VERDE)

    def _novo_texto(self, params, px=None, py=None, canto=False):
        """Cria a caixa já selecionada e em edição, com o texto todo marcado: é só digitar."""
        import texto

        self._terminar_edicao_texto()
        self.barra_texto.fechar_inserir(sair_do_modo=True)
        self._guardar()
        base = {"texto": "Seu texto", "familia": "Inter", "tamanho": 72, "cor": "#111111",
                "negrito": False, "italico": False, "alinhamento": "esquerda" if canto else "centro", "largura": 520}
        if self.pagina.get("foto"):
            base["cor"] = "#ffffff"   # na página foto o texto vai por cima da foto: branco por padrão
        base.update(self._ultimo_estilo_texto())   # a última fonte/cor/tamanho usados
        base.update(params)   # título/subtítulo do painel mantêm o tamanho deles
        cx = self.largura_pagina / 2 if px is None else px
        cy = self.altura_pagina / 2 if py is None else py
        elemento = texto.criar_elemento(base, cx, cy, self.largura_pagina, self.altura_pagina)
        if canto:
            # O clique marca o canto de cima; o elemento guarda o centro, como as imagens
            elemento["x"] = min(max(cx + elemento["imagem"].width / 2, 0), self.largura_pagina)
            elemento["y"] = min(max(cy + elemento["imagem"].height / 2, 0), self.altura_pagina)
        # Texto comprido (colado): o topo da caixa nunca passa do alto da página, senão some atrás do
        # cabeçalho e não dá para pegar a caixa para arrastar. O resto desce para baixo.
        altura = elemento["imagem"].height * elemento.get("escala", 1)
        if altura > self.altura_pagina * 0.8:
            # Mais alto que 80% da página: diminui para caber com folga (dá para aumentar depois pelas alças)
            elemento["escala"] = elemento.get("escala", 1) * self.altura_pagina * 0.8 / altura
            elemento["_cache"] = None
            altura = self.altura_pagina * 0.8
        elemento["y"] = min(max(elemento["y"], altura / 2 + 20), self.altura_pagina - altura / 2)
        self.pagina["elementos"].append(elemento)
        self.selecionado = elemento
        self.pagina["mini"] = None
        self.modo_texto = None
        self.tela.configure(cursor="")
        self.cursor_atual = ""
        self._atualizar_controles()
        self._comecar_edicao_texto(elemento, criando=True)
        self.edicao_texto.selecionar_tudo()
        self.desenhar_faixa()
        return elemento

    @staticmethod
    def _ultimo_estilo_texto():
        import json

        try:
            dados = json.loads(ARQ_ULTIMO_TEXTO.read_text(encoding="utf-8"))
            return {k: dados[k] for k in CHAVES_ULTIMO_TEXTO if k in dados}
        except Exception:
            return {}

    @staticmethod
    def lembrar_estilo_texto(params):
        """Guarda fonte/cor/tamanho do texto mexido por último (vale também depois de fechar o app)."""
        import json

        try:
            dados = {k: params[k] for k in CHAVES_ULTIMO_TEXTO if params.get(k) is not None}
            ARQ_ULTIMO_TEXTO.write_text(json.dumps(dados, ensure_ascii=False), encoding="utf-8")
        except Exception:
            logging.exception("não deu para guardar o último estilo de texto")

    def inserir_texto_estilo(self, params):
        """Botões do painel Inserir texto: a caixa surge no meio da página, pronta para digitar."""
        return self._novo_texto(params)

    def _criar_texto(self, px, py, largura):
        # Só clicou (sem arrastar): a caixa nasce com a última largura usada
        return self._novo_texto({"largura": largura} if largura else {}, px, py, canto=True)

    def _comecar_edicao_texto(self, elemento, criando=False):
        from editor_texto import EditorTexto

        if self.edicao_texto is not None:
            self._terminar_edicao_texto()
        self.modo_texto = None
        self.tela.configure(cursor="")
        self.cursor_atual = ""
        if not criando:
            self._guardar()
        elemento["texto"] = dict(elemento.get("texto") or {})
        self.edicao_texto = EditorTexto(self, elemento, criando=criando)
        self.edicao_texto.iniciar()
        self.avisar("Editando texto: Enter quebra linha; arraste para selecionar; clique fora ou Esc termina.", DESTAQUE)

    def _terminar_edicao_texto(self):
        editor = self.edicao_texto
        self.edicao_texto = None
        if editor is not None:
            editor.terminar()

    def _duplo_clique(self, evento):
        if self.janela_cores is not None or self.isolar is not None:
            return
        if self.edicao_texto is not None:
            # Editando: duplo clique marca a palavra
            if self.edicao_texto.clicou(evento.x, evento.y):
                self.edicao_texto.duplo(evento.x, evento.y)
                self.gesto = {"tipo": "selecionar_texto"}
            return
        px, py = self._para_pagina(evento.x, evento.y)
        achado = self._achar(px, py)
        if achado is not None and achado.get("texto"):
            self.gesto = None
            self.selecionado = achado
            self._atualizar_controles()
            self._comecar_edicao_texto(achado)
            self.edicao_texto.duplo(evento.x, evento.y)

    def _triplo_clique(self, evento):
        if self.edicao_texto is not None and self.edicao_texto.clicou(evento.x, evento.y):
            self.edicao_texto.triplo(evento.x, evento.y)
            self.gesto = None

    def mascara_de_recorte(self):
        """Máscara de recorte (como no Photoshop): a imagem selecionada só aparece dentro do formato da imagem
        logo abaixo dela. Ex.: uma foto por cima de um puffle vira "foto dentro do puffle". Ctrl+Z desfaz."""
        el = self.selecionado
        lista = self.pagina["elementos"]
        if el is None or not any(e is el for e in lista):
            return
        i = next(k for k, e in enumerate(lista) if e is el)
        if i == 0:
            self.avisar("Não tem imagem embaixo desta. Ponha a foto por cima do formato (Trazer para a frente).", AMARELO)
            return
        base = lista[i - 1]
        img = el["imagem"]
        w, h = img.size
        # Cada pixel da imagem de cima -> ponto da página -> pixel da imagem de baixo
        u, v = np.meshgrid(np.arange(w, dtype=np.float32) - w / 2 + 0.5, np.arange(h, dtype=np.float32) - h / 2 + 0.5)
        a = math.radians(el["angulo"])
        c, s, e = math.cos(a), math.sin(a), el["escala"]
        px = el["x"] + e * (u * c - v * s)
        py = el["y"] + e * (u * s + v * c)
        b = math.radians(base["angulo"])
        cb, sb, eb = math.cos(b), math.sin(b), base["escala"]
        dx, dy = px - base["x"], py - base["y"]
        bu = ((dx * cb + dy * sb) / eb + base["imagem"].width / 2).astype(np.float32)
        bv = ((-dx * sb + dy * cb) / eb + base["imagem"].height / 2).astype(np.float32)
        alfa_base = np.array(base["imagem"].getchannel("A"))
        import cv2

        dentro = cv2.remap(alfa_base, bu, bv, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        if dentro.max() == 0:
            self.avisar("A imagem de cima não está por cima da de baixo. Arraste uma sobre a outra primeiro.", AMARELO)
            return
        nova = img.copy()
        nova.putalpha(Image.fromarray((np.array(img.getchannel("A"), np.uint16) * dentro // 255).astype(np.uint8)))
        self._guardar()
        el.update(recorte=nova, cheio=None, origem=None, preciso=True, interior=False, ajustes=[], imagem=nova, _cache=None)
        self._mudou_imagem()
        self.avisar("Pronto: a imagem ficou só dentro do formato da de baixo. Ctrl+Z desfaz.", VERDE)

    def _remover_do_topo(self):
        """Botão de cima: a Ferramenta Remover na imagem selecionada (ou na única da página)."""
        _t0 = time.time()
        self.raiz.after_idle(lambda: logging.info("remover: tela respondeu %.2f s depois do clique", time.time() - _t0))
        if self.selecionado is None and len(self.pagina["elementos"]) == 1:
            self.selecionado = self.pagina["elementos"][0]
            self._atualizar_controles()
            self.desenhar()
        if self.selecionado is None:
            self.avisar("Clique primeiro na foto, depois na Ferramenta Remover.", AMARELO)
            return
        self.entrar_apagar()

    def entrar_apagar(self):
        el = self.selecionado
        if el is None or self.janela_cores is not None or self.isolar is not None:
            return
        self.sair_borracha()
        self.sair_balde()
        self.apagando = {"el": el, "traco": None}
        # Carrega a IA enquanto a pessoa ainda está pintando: a primeira vez demora uns 20 s
        import fotos

        fotos.aquecer_em_processo()
        self.tela.delete("selecao")
        self.tela.configure(cursor="none")
        self.cursor_atual = "none"
        self.avisar("Ferramenta Remover: pinte por cima do que quer sumir; ao soltar, a IA completa o fundo. "
                    "Rodinha do mouse muda o tamanho. Esc termina.", VERDE)

    def sair_apagar(self):
        if self.apagando is None:
            return
        self.apagando = None
        self.tela.delete("apagar")
        self.tela.delete("anel_remover")
        self.tela.configure(cursor="")
        self.cursor_atual = ""
        self.desenhar()
        self.avisar("")

    def _apagar_traco(self, evento, fim=False):
        ap = self.apagando
        if ap["traco"] is None:
            ap["traco"] = [(evento.x, evento.y)]
            self.tela.delete("apagar")
        else:
            # Só o pedacinho novo (antes redesenhava o traço inteiro, com hachura, a cada movimento: travava)
            x0, y0 = ap["traco"][-1]
            ap["traco"].append((evento.x, evento.y))
            self.tela.create_line(x0, y0, evento.x, evento.y, fill="#ff3ea5", width=self.PINCEL_APAGAR,
                                  capstyle="round", tags=("apagar",))
        # O anel do pincel fica por cima do rosa, seguindo o mouse, para ver onde está passando
        self._anel_remover(evento.x, evento.y)
        if not fim:
            return
        traco, ap["traco"] = ap["traco"], None
        # A imagem é a que está embaixo do traço, na página que está aberta agora (trocar de página não perde
        # a ferramenta nem o que já está sendo apagado na outra)
        el = self._achar(*self._para_pagina(*traco[0])) or (ap["el"] if any(e is ap["el"] for e in self.pagina["elementos"]) else None)
        if el is None:
            self.tela.delete("apagar")
            self.avisar("Pinte por cima de uma imagem desta página.", AMARELO)
            return
        if el is not ap["el"]:
            ap["el"], ap["pendente"] = el, None
        import fotos

        # O traço da tela vira uma máscara na imagem, com a mesma grossura do pincel
        mascara = Image.new("L", el["imagem"].size, 0)
        pontos = [pg.para_local(el, *self._para_pagina(x, y)) for x, y in traco]
        grossura = max(self.PINCEL_APAGAR / max(el["escala"] * self.fator, 1e-6), 2)
        d = ImageDraw.Draw(mascara)
        d.line(pontos, fill=255, width=round(grossura), joint="curve")
        for x, y in pontos:
            d.ellipse((x - grossura / 2, y - grossura / 2, x + grossura / 2, y + grossura / 2), fill=255)

        if el.get("_fazendo_hd"):
            # Ainda apagando o traço anterior: este entra na fila (antes era ignorado e o rosa ficava na tela)
            pend = ap.get("pendente")
            ap["pendente"] = mascara if pend is None or pend.size != mascara.size else ImageChops.lighter(pend, mascara)
            self.tela.itemconfigure("apagar", tags=("apagar_fila",))
            self.avisar("Apagando… o próximo traço já está na fila.", DESTAQUE)
            return
        self._apagar_mascara(el, mascara)

    def _apagar_mascara(self, el, mascara):
        import fotos

        def sumir(imagem, progresso):
            nova = fotos.apagar_em_processo(imagem, mascara, progresso)
            return (nova, 1.0) if nova is not None else (None, "Pinte por cima da imagem para apagar.")

        self._efeito_ia("Apagando", sumir, "Apagado!", el)

    def _apagar_proximo(self):
        """Terminou um apagar: some o rosa do traço e roda o que ficou na fila."""
        ap = self.apagando
        self.tela.delete("apagar")
        if ap is None or ap.get("pendente") is None:
            self.tela.delete("apagar_fila")
            return
        mascara, ap["pendente"] = ap["pendente"], None
        el = ap["el"]
        if mascara.size != el["imagem"].size:
            self.tela.delete("apagar_fila")
            return
        self.tela.delete("apagar")
        self.tela.itemconfigure("apagar_fila", tags=("apagar",))
        self._apagar_mascara(el, mascara)

    def completar_imagem(self):
        """Depois de tirar um objeto com o Laço: o LaMa preenche o buraco transparente com o que tem em volta."""
        import fotos

        def completar(imagem, progresso):
            mascara = imagem.getchannel("A").point(lambda v: 255 if v < 128 else 0)
            cheia = imagem.copy()
            cheia.putalpha(255)
            nova = fotos.apagar_em_processo(cheia, mascara, progresso)
            return (nova, 1.0) if nova is not None else (None, "Não tem buraco para completar: tire algo com o Laço antes.")

        self._efeito_ia("Completando a imagem", completar, "Imagem completada! Ctrl+Z desfaz.")

    def _foto_debaixo(self, el=None):
        """Índice da foto de apoio, somente quando as caixas do recorte e da foto se cruzam."""
        el = el or self.selecionado
        if el is None or el.get("foto") or not any(e is el for e in self.pagina["elementos"]):
            return None
        lista = self.pagina["elementos"]
        i = next(n for n, e in enumerate(lista) if e is el)
        cantos = pg.cantos(el)
        ex0, ey0 = min(p[0] for p in cantos), min(p[1] for p in cantos)
        ex1, ey1 = max(p[0] for p in cantos), max(p[1] for p in cantos)
        for n in range(i - 1, -1, -1):
            base = lista[n]
            if not base.get("foto"):
                continue
            bc = pg.cantos(base)
            bx0, by0 = min(p[0] for p in bc), min(p[1] for p in bc)
            bx1, by1 = max(p[0] for p in bc), max(p[1] for p in bc)
            if min(ex1, bx1) > max(ex0, bx0) and min(ey1, by1) > max(ey0, by0):
                return n
        return None

    def _pode_encaixar(self):
        el = self.selecionado
        if el is None or self._foto_debaixo(el) is None or el.get("_fazendo_hd"):
            return False
        extremos = el["imagem"].getchannel("A").getextrema()
        return extremos[0] < 250 and extremos[1] > 20

    def encaixar_na_foto(self, pes_atras=False):
        """Harmoniza no tamanho atual; a sombra entra como camada separada e tudo volta num só Ctrl+Z."""
        el = self.selecionado
        i = self._foto_debaixo(el)
        if i is None or el.get("_fazendo_hd"):
            self.avisar("Selecione um recorte com transparência por cima de uma foto.", AMARELO)
            return
        import encaixe

        pagina = self.pagina
        # `i` é a própria foto de apoio: ela tem que entrar (antes ficava de fora e media a página vazia)
        debaixo = list(pagina["elementos"][:i + 1])
        fundo_pagina = pagina.get("fundo")
        largura, altura = self.largura_pagina, self.altura_pagina
        x, y, escala, angulo = el["x"], el["y"], el["escala"], el["angulo"]
        resultado = {}

        def rodar(imagem, progresso):
            foto = pg.exportar_pagina({"elementos": debaixo, "fundo": fundo_pagina}, largura, altura).convert("RGB")
            transformada = pg.transformada(imagem, escala, angulo, final=True)
            camada = Image.new("RGBA", (largura, altura), (0, 0, 0, 0))
            camada.paste(transformada, (round(x - transformada.width / 2), round(y - transformada.height / 2)), transformada)
            nova, sombra, info = encaixe.encaixar_na_foto(camada, foto, pes_atras=pes_atras, progresso=progresso)
            resultado.update(sombra=sombra, info=info)
            logging.info("Encaixar na foto: %s", " | ".join(info["relatorio"]))
            return nova, 1.0

        def depois(editado):
            info = resultado["info"]
            x0, y0, x1, y1 = info["caixa"]
            editado.update(x=(x0 + x1) / 2, y=(y0 + y1) / 2, escala=1.0, angulo=0.0, _cache=None)
            if resultado["sombra"] is not None:
                sombra = pg.novo_elemento(resultado["sombra"], False, largura, altura, preencher_interior)
                sx0, sy0, sx1, sy1 = info["caixa_sombra"]
                sombra.update(x=(sx0 + sx1) / 2, y=(sy0 + sy1) / 2, escala=1.0, angulo=0.0, _cache=None)
                foto_aqui = next(p for p in self.paginas if any(e is editado for e in p["elementos"]))
                lista = foto_aqui["elementos"]
                lista.insert(next(n for n, e in enumerate(lista) if e is editado), sombra)
                foto_aqui["mini"] = None
            self.selecionado = editado
            if pes_atras and not info["oclusao"]:
                return "Encaixado, mas não reconheci o apoio com confiança; os pés não foram cortados. Ctrl+Z desfaz.", AMARELO
            return None

        titulo = "Encaixando na foto e escondendo os pés no apoio" if pes_atras else "Encaixando na foto"
        self._efeito_ia(titulo, rodar, "Encaixado! Tamanho mantido.", el, depois)

    def _efeito_ia(self, fazendo, funcao, pronto, el=None, depois=None):
        """Roda em segundo plano; `depois` opcional ajusta a camada ou adiciona uma sombra ao concluir."""
        el = el or self.selecionado
        if el is None or el.get("_fazendo_hd"):
            return
        el["_fazendo_hd"] = True
        imagem = el["imagem"]
        self.avisar(f"{fazendo}… 0%  (pode continuar mexendo)", APAGADO, 0)

        def trabalhar():
            try:
                ultimo = [0]

                def progresso(fracao):
                    p = min(int(fracao * 100) // 5 * 5, 100)
                    if p > ultimo[0]:
                        ultimo[0] = p
                        self.fila.put(("aviso", (f"{fazendo}… {p}%  (pode continuar mexendo)", APAGADO, p)))

                nova, fator = funcao(imagem, progresso)
                if nova is None:
                    el.pop("_fazendo_hd", None)
                    self.fila.put(("aviso", (fator, AMARELO)))
                    self.fila.put(("apagar_proximo", None))
                    return
                self.fila.put(("hd", (el, imagem, nova, fator, pronto, depois)))
            except Exception:
                logging.exception("%s falhou", fazendo)
                el.pop("_fazendo_hd", None)
                self.fila.put(("aviso", (f"Não deu certo ({fazendo.lower()}).", VERMELHO)))
                self.fila.put(("apagar_proximo", None))

        threading.Thread(target=trabalhar, daemon=True).start()

    def _hd_pronto(self, el, antes, nova, fator, pronto="Pronto!", depois=None):
        el.pop("_fazendo_hd", None)
        # A imagem pode ter sido apagada ou mudada enquanto a IA trabalhava
        if not any(e is el for p in self.paginas for e in p["elementos"]) or el["imagem"] is not antes:
            self.avisar("A imagem mudou enquanto a IA trabalhava; faça de novo.", AMARELO)
            self._apagar_proximo()
            return
        self._guardar()
        el.update(recorte=nova, cheio=None, origem=None, preciso=True, interior=False, ajustes=[], imagem=nova, _cache=None)
        el["escala"] = el["escala"] / fator
        for p in self.paginas:
            if any(e is el for e in p["elementos"]):
                p["mini"] = None
        aviso_extra = depois(el) if depois is not None else None
        self.camadas = None
        self.desenhar()
        self.desenhar_faixa()
        if aviso_extra is not None:
            self.avisar(*aviso_extra)
        else:
            self.avisar(f"{pronto} Agora tem {nova.width} × {nova.height}. Ctrl+Z desfaz.", VERDE)
        self._apagar_proximo()

    def restaurar_foto(self):
        """Restaura foto antiga sem inventar nada (restaurar.py), em segundo plano; mesmo tamanho."""
        el = self.selecionado
        if el is None or el.get("_fazendo_hd"):
            return
        el["_fazendo_hd"] = True
        imagem = el["imagem"]
        self.avisar("Restaurando a foto… 0%  (pode continuar mexendo)")

        def trabalhar():
            import restaurar

            try:
                ultimo = [0]

                def progresso(fracao):
                    p = int(fracao * 100)
                    if p >= ultimo[0] + 5:
                        ultimo[0] = p
                        self.fila.put(("aviso", (f"Restaurando a foto… {p}%  (pode continuar mexendo)",)))

                nova = restaurar.restaurar(imagem, progresso)
                self.fila.put(("restaurada", (el, imagem, nova)))
            except Exception:
                logging.exception("Restaurar falhou")
                el.pop("_fazendo_hd", None)
                self.fila.put(("aviso", ("Não consegui restaurar a foto.", VERMELHO)))

        threading.Thread(target=trabalhar, daemon=True).start()

    def _restaurada_pronta(self, el, antes, nova):
        el.pop("_fazendo_hd", None)
        if not any(e is el for p in self.paginas for e in p["elementos"]) or el["imagem"] is not antes:
            self.avisar("A imagem mudou enquanto restaurava; faça de novo.", AMARELO)
            return
        self._guardar()
        fator = nova.width / antes.width
        el.update(recorte=nova, cheio=None, origem=None, preciso=True, interior=False, ajustes=[], imagem=nova, _cache=None)
        el["escala"] = el["escala"] / fator  # na página continua do mesmo tamanho, só com mais detalhe
        for p in self.paginas:
            if any(e is el for e in p["elementos"]):
                p["mini"] = None
        self.camadas = None
        self.desenhar()
        self.desenhar_faixa()
        self.avisar(f"Pronto, foto restaurada! Agora tem {nova.width} × {nova.height}. Ctrl+Z desfaz.", VERDE)

    def virar_cristal(self, px, py, na_cor_dela):
        el = self.selecionado
        if el is None:
            return
        import cristal

        u, v = pg.para_local(el, px, py)
        self.avisar("Fazendo o cristal…")
        self.raiz.update_idletasks()
        nova = cristal.cristalizar_imagem(el["imagem"], semente=int(time.time()) % 1000, ponto=(u, v), na_cor_dele=na_cor_dela, pela_parte=True)
        if nova is None:
            self.avisar("Não achei a parte aí. Clique com o botão direito no meio dela, fora do contorno.", AMARELO)
            return
        self._guardar()
        el.update(recorte=nova, cheio=None, origem=None, preciso=True, interior=False, ajustes=[], imagem=nova, _cache=None)
        self._mudou_imagem()
        self.avisar("Virou cristal! Não gostou dos brilhos? Ctrl+Z e faça de novo: cada vez sai um pouco diferente.", VERDE)

    def virar_textura(self, px, py, nome):
        el = self.selecionado
        if el is None:
            return
        import texturas

        u, v = pg.para_local(el, px, py)
        semente = int(time.time()) % 1000

        def rodar(imagem, progresso):
            # Imagem pequena: primeiro a IA de HD (desenho nítido, contorno liso), depois a textura em cima
            if max(imagem.size) < 900:
                import hd

                maior, _ = hd.melhorar(imagem, progresso)
                if maior is not None:
                    imagem_hd = maior
                else:
                    imagem_hd = imagem
            else:
                imagem_hd = imagem
            r = imagem_hd.width / imagem.width
            nova = texturas.aplicar(imagem_hd, (u * r, v * r), nome, semente)
            if nova is None:
                return None, "Não achei a parte aí. Clique com o botão direito no meio dela, fora do contorno."
            return nova, r

        self._efeito_ia(f"Fazendo {texturas.NOMES[nome].lower()} em HD", rodar, f"Virou {texturas.NOMES[nome].lower()}! Ctrl+Z desfaz.")

    # ------------------------------------------------------------------ Conta-gotas

    def _conta_gotas(self, px, py, avisar=True):
        """Pega a cor (ou a textura) da parte clicada com o botão direito; "Colar…" no menu usa ela.
        Devolve a cor (r, g, b) da parte (a média, se for textura), ou None se não pegou nada."""
        el = self._achar(px, py)
        if el is None:
            return None
        u, v = pg.para_local(el, px, py)
        parte = textura.regiao(el["imagem"], u, v, juntar_parecidos=False)
        if parte is None or parte.sum() < 4:
            return None
        pixels = np.array(el["imagem"].convert("RGB"))[parte].astype(np.float32)
        # Parte de uma cor só (mesmo com sombra e brilho) vira tinta de balde; cristal ou estampa vira textura
        cor = textura.cor_principal(pixels)
        if cor is None:
            # Contorno aberto (a parte vazou para o resto) ou parte de várias cores: pega a cor do que foi clicado
            igual = textura.mesma_cor(el["imagem"], u, v)
            if igual is not None and igual.sum() >= 50:
                cor = textura.cor_principal(np.array(el["imagem"].convert("RGB"))[igual])
        lisa = cor is not None
        cor = cor or tuple(int(c) for c in np.median(pixels, axis=0))
        self.conta_gotas = {"cor": cor if lisa else None, "textura": None if lisa else textura.copiar(el["imagem"], u, v)}
        o_que = f"a cor #{cor[0]:02x}{cor[1]:02x}{cor[2]:02x}" if lisa else "a textura"
        if avisar:
            self.avisar(f"Conta-gotas pegou {o_que}. Botão direito em outra parte > Colar cor/textura aqui.", VERDE)
        return tuple(int(c) for c in cor)

    def entrar_conta_gotas_fundo(self):
        """Bolinha de conta-gotas do Fundo: o próximo clique pega a cor e o fundo da página fica dela."""
        if self.janela_cores is not None or self.isolar is not None:
            return
        if self.pegando_cor and self.cor_para_fundo:
            # Clicou de novo na bolinha: desiste
            self.pegando_cor = self.cor_para_fundo = False
            self.tela.configure(cursor="")
            self.cursor_atual = ""
            self.avisar("")
            self.desenhar_bolinhas()
            return
        self.sair_borracha()
        self.sair_balde()
        self.pegando_cor = True
        self.cor_para_fundo = True
        self.tela.configure(cursor="tcross")
        self.cursor_atual = "tcross"
        self.desenhar_bolinhas()
        self.avisar("Conta-gotas do fundo: clique na cor que você quer no fundo (Esc desiste).", DESTAQUE)

    def _cor_do_fundo_em(self, px, py):
        """Cor do fundo da página no ponto (quando o fundo é uma imagem), ou None."""
        fundo = self.pagina.get("fundo")
        if not isinstance(fundo, Image.Image):
            return None
        tamanho = (self.largura_pagina, self.altura_pagina)
        x, y = int(px), int(py)
        if not (0 <= x < tamanho[0] and 0 <= y < tamanho[1]):
            return None
        return tuple(pg.fundo_da_pagina(self.pagina, tamanho, False).getpixel((x, y))[:3])

    def _clique_conta_gotas_fundo(self, evento):
        self.pegando_cor = self.cor_para_fundo = False
        self.tela.configure(cursor="")
        self.cursor_atual = ""
        px, py = self._para_pagina(evento.x, evento.y)
        cor = self._conta_gotas(px, py, avisar=False)
        if cor is None:
            cor = self._cor_do_fundo_em(px, py)
        if cor is None:
            self.desenhar_bolinhas()
            self.avisar("Aí não tem cor para pegar. Clique na bolinha de novo e depois numa parte da imagem.", AMARELO)
            return
        hexa = "#%02x%02x%02x" % cor
        if self.pagina.get("fundo") == hexa:
            self.avisar("O fundo já está dessa cor.", AMARELO)
        else:
            self.trocar_fundo(hexa)
        self.desenhar_bolinhas()

    def entrar_conta_gotas(self):
        """Botão Conta-gotas: o próximo clique pega a cor (ou textura) e o balde já fica com ela."""
        if self.janela_cores is not None or self.isolar is not None or not self.pagina["elementos"]:
            return
        self.sair_borracha()
        self.sair_balde()
        self.pegando_cor = True
        self.cor_para_fundo = False
        self.tela.configure(cursor="tcross")
        self.cursor_atual = "tcross"
        self.avisar("Conta-gotas: clique na parte que tem a cor que você quer (Esc desiste).", DESTAQUE)

    def _clique_conta_gotas(self, evento):
        self.pegando_cor = False
        self.tela.configure(cursor="")
        self.cursor_atual = ""
        px, py = self._para_pagina(evento.x, evento.y)
        self._conta_gotas(px, py)
        cg = self.conta_gotas
        if cg is None:
            return
        # Já entra no balde com o que pegou: cada clique numa parte pinta com ela
        self.entrar_balde(cg["cor"] if cg["cor"] is not None else ("textura", cg["textura"]))
        self.avisar("Pegou! Agora clique nas partes que vão receber essa cor. Terminar ou Esc para sair.", VERDE)

    def _colar_conta_gotas(self, px, py):
        """Cola o que o conta-gotas pegou na parte clicada, como o balde."""
        el = self._achar(px, py)
        cg = self.conta_gotas
        if el is None:
            if cg["cor"] is not None:
                self.trocar_fundo("#%02x%02x%02x" % cg["cor"])
            return
        u, v = pg.para_local(el, px, py)
        nova = textura.pintar(el["imagem"], u, v, cg["cor"]) if cg["cor"] is not None else textura.colar(el["imagem"], u, v, cg["textura"])
        if nova is None:
            self.avisar("Aí é contorno. Clique com o botão direito no meio da parte.", AMARELO)
            return
        self._guardar()
        el.update(recorte=nova, cheio=None, origem=None, preciso=True, interior=False, ajustes=[], imagem=nova, _cache=None)
        self._mudou_imagem()
        self.avisar("Colado! Ctrl+Z desfaz.", VERDE)

    def _menu_imagem(self, evento):
        if self.borracha is not None:
            return
        if self.isolar is not None:
            self._iso_clique(evento.x, evento.y, False)
            return
        if self.janela_cores is not None:
            return
        px, py = self._para_pagina(evento.x, evento.y)
        achado = self._achar(px, py)
        if achado is not None:
            self.selecionado = achado
            self._atualizar_controles()
            self.desenhar()
        elif self.selecionado is not None and not pg.dentro(self.selecionado, px, py, so_caixa=True):
            self.selecionado = None
            self._atualizar_controles()
            self.desenhar()
        estilo = tema.estilo_menu()
        menu = tk.Menu(self.raiz, **estilo)
        if self.selecionado is None:
            menu.add_command(label="Colar", accelerator="Ctrl+V", command=self.colar)
            self._menu_fundo(menu, estilo)
            if any(p["elementos"] or p.get("fundo") for p in self.paginas):
                self._menu_salvar(menu, estilo)
            menu.tk_popup(evento.x_root, evento.y_root)
            return
        if self.selecionado.get("foto"):
            self._menu_opcoes_de_foto(menu, estilo)
            menu.add_separator()
        # Modo normal (recorte): só as opções de edição, sem as de foto
        self._menu_edicao(menu, px, py)
        menu.tk_popup(evento.x_root, evento.y_root)

    def _menu_opcoes_de_foto(self, menu, estilo):
        """Só nas fotos da página foto: fundo, reparar, HD, restauração, contorno e salvar."""
        ocupada = "disabled" if self.selecionado.get("_fazendo_hd") else "normal"
        self._menu_fundo(menu, estilo)
        menu.add_command(label="Ferramenta Remover (pinte por cima do objeto)", command=self.entrar_apagar, state=ocupada)
        menu.add_command(label="Completar imagem (preenche o buraco do Laço)", command=self.completar_imagem, state=ocupada)
        menu.add_command(label="Deixar em HD", command=self.deixar_em_hd, state=ocupada)
        avancado = tk.Menu(menu, **estilo)
        restaurar = tk.Menu(avancado, **estilo)
        for rotulo, nome in (("Remover Manchas", "manchas"), ("Remover Mofo", "mofo"), ("Remover Riscos", "riscos"),
                             ("Melhorar Qualidade", "qualidade"), ("Aumentar Resolução 2x", "ampliar2"),
                             ("Aumentar Resolução 4x", "ampliar4"), ("Restaurar Rostos", "rostos")):
            restaurar.add_command(label=rotulo, command=lambda n=nome, r=rotulo: self.etapa_restauracao(n, r), state=ocupada)
        foto = tk.Menu(avancado, **estilo)
        foto.add_command(label="HD para fotos (IA de fotos, ~10 s)", command=self.hd_para_foto, state=ocupada)
        foto.add_command(label="Melhorar rostos (rosto borrado fica nítido)", command=self.melhorar_rostos, state=ocupada)
        foto.add_command(label="Apagar objeto (pinte por cima dele)…", command=self.entrar_apagar, state=ocupada)
        avancado.add_cascade(label="Melhorar foto", menu=foto)
        menu.add_cascade(label="Restauração avançada", menu=avancado)
        menu.add_command(label="Contorno preto (adicionar/corrigir)", command=self.adicionar_contorno, state=ocupada)
        self._menu_salvar(menu, estilo)

    def _menu_edicao(self, menu, px, py):
        estilo = tema.estilo_menu()
        if self.selecionado is not None and self.selecionado.get("texto"):
            el = self.selecionado
            menu.add_command(label="Editar texto direto na página", command=lambda: self._comecar_edicao_texto(el))
        if self._pode_encaixar():
            menu.add_command(label="Encaixar na foto", command=self.encaixar_na_foto)
            menu.add_command(label="Encaixar na foto + deixar os pés atrás do apoio", command=lambda: self.encaixar_na_foto(True))
            menu.add_separator()
        menu.add_command(label="Copiar", accelerator="Ctrl+C", command=self.copiar)
        menu.add_command(label="Duplicar", accelerator="Ctrl+D", command=self.duplicar)
        menu.add_command(label="Cores (Matiz/saturação)…", accelerator="Ctrl+U", command=self.abrir_cores)
        # Conta-gotas: pega da parte em que o botão direito foi clicado e cola em outra
        menu.add_command(label="Pegar cor/textura desta parte (conta-gotas)", command=lambda: self._conta_gotas(px, py))
        menu.add_command(
            label="Colar cor/textura aqui", command=lambda: self._colar_conta_gotas(px, py),
            state="normal" if self.conta_gotas is not None else "disabled",
        )
        sub = tk.Menu(menu, **estilo)
        sub.add_command(label="Cristal azul e roxo", command=lambda: self.virar_cristal(px, py, False))
        sub.add_command(label="Cristal na cor desta parte", command=lambda: self.virar_cristal(px, py, True))
        import texturas
        sub.add_separator()
        for chave, rotulo in texturas.NOMES.items():
            sub.add_command(label=rotulo, command=lambda c=chave: self.virar_textura(px, py, c))
        menu.add_cascade(label="Virar textura (esta parte)", menu=sub)
        menu.add_command(label="Isolar um item…", accelerator="Ctrl+I", command=self.entrar_isolar)
        menu.add_command(label="Girar 90°", command=lambda: self.girar(90))
        menu.add_command(label="Espelhar", accelerator="Ctrl+E", command=self.espelhar)
        menu.add_command(label="Borracha", accelerator="Ctrl+B", command=self.entrar_borracha)
        menu.add_command(label="Recorte caprichado (uns 10 s)", command=self.recorte_caprichado, state="disabled" if self.selecionado.get("preciso") else "normal")
        menu.add_command(label="Colocar dentro da imagem de baixo (máscara de recorte)", command=self.mascara_de_recorte)
        menu.add_command(label="Trazer para a frente", command=lambda: self.mudar_ordem(True))
        menu.add_command(label="Enviar para trás", command=lambda: self.mudar_ordem(False))
        menu.add_separator()
        menu.add_command(label="Excluir", accelerator="Del", command=self.excluir)

    def trocar_interior(self):
        if self.selecionado is None:
            return
        self._guardar()
        self.selecionado["interior"] = self.manter_interior.get()
        pg.montar(self.selecionado, preencher_interior)
        self._mudou_imagem()
        self.copiar()

    # ------------------------------------------------------------------ Mouse

    def _para_pagina(self, x, y):
        return (x - self.ox) / self.fator, (y - self.oy) / self.fator

    def _para_tela(self, x, y):
        return x * self.fator + self.ox, y * self.fator + self.oy

    def _achar(self, x, y):
        for elemento in reversed(self.pagina["elementos"]):
            if pg.dentro(elemento, x, y):
                return elemento
        return None

    def _pontos_de_controle(self):
        """Cantos e alça de giro, na tela."""
        el = self.selecionado
        cantos = [self._para_tela(*c) for c in pg.cantos(el)]
        baixo = ((cantos[2][0] + cantos[3][0]) / 2, (cantos[2][1] + cantos[3][1]) / 2)
        a = math.radians(el["angulo"])
        giro = (baixo[0] - 30 * math.sin(a), baixo[1] + 30 * math.cos(a))
        return cantos, baixo, giro

    def _controle_em(self, x, y):
        if self.selecionado is None:
            return None
        cantos, _, giro = self._pontos_de_controle()
        if math.dist((x, y), giro) <= 13:
            return "girar"
        for i, c in enumerate(cantos):
            if math.dist((x, y), c) <= 11:
                return i
        for i in range(4):
            a, b = cantos[i], cantos[(i + 1) % 4]
            if math.dist((x, y), ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)) <= 11:
                return f"lado{i}"
        return None

    def _mover(self, evento):
        if self.borracha is not None:
            self._desenhar_pincel(evento.x, evento.y)
            return
        if self.apagando is not None:
            self._anel_remover(evento.x, evento.y)
            return
        if self.edicao_texto is not None:
            # Editando: I-beam dentro do texto, setas nas alças (que continuam redimensionando)
            controle = self._controle_em(evento.x, evento.y)
            if controle is not None:
                cursor = "exchange" if controle == "girar" else "sizing"
            else:
                px, py = self._para_pagina(evento.x, evento.y)
                cursor = "xterm" if pg.dentro(self.edicao_texto.elemento, px, py, so_caixa=True) else ""
            if cursor != self.cursor_atual:
                self.cursor_atual = cursor
                self.tela.configure(cursor=cursor)
            return
        if self.modo_texto is not None:
            return
        if self.balde is not None or self.janela_cores is not None or self.pegando_cor or self.apagando is not None:
            return
        if self.isolar is not None:
            if self.cursor_atual != "crosshair":
                self.cursor_atual = "crosshair"
                self.tela.configure(cursor="crosshair")
            return
        controle = self._controle_em(evento.x, evento.y)
        if controle == "girar":
            cursor = "exchange"
        elif isinstance(controle, str):
            # Topo e base esticam na vertical; os lados, na horizontal (girada, vale o eixo mais próximo)
            vertical = (int(controle[4]) % 2 == 0) != (45 < abs(self.selecionado["angulo"]) < 135)
            cursor = "sb_v_double_arrow" if vertical else "sb_h_double_arrow"
        elif controle is not None:
            cursor = "size_nw_se" if controle % 2 == 0 else "size_ne_sw"
        else:
            px, py = self._para_pagina(evento.x, evento.y)
            sobre = self._achar(px, py) or (self.selecionado and pg.dentro(self.selecionado, px, py, so_caixa=True))
            cursor = "fleur" if sobre else ""
        if cursor != self.cursor_atual:
            self.cursor_atual = cursor
            self.tela.configure(cursor=cursor)

    def _apertar(self, evento):
        if self.borracha is not None:
            self._borracha_apertar(evento)
            return
        if self.balde is not None:
            self._balde_clique(evento)
            return
        if self.pegando_cor:
            if self.cor_para_fundo:
                self._clique_conta_gotas_fundo(evento)
            else:
                self._clique_conta_gotas(evento)
            return
        if self.apagando is not None:
            if self._achar(*self._para_pagina(evento.x, evento.y)) is not None:
                self._apagar_traco(evento)
                return
            # Clique fora da foto: sai da Ferramenta Remover (o anel some e o mouse volta ao normal)
            self.sair_apagar()
        if self.isolar is not None:
            self.isolar["laco"] = [(evento.x, evento.y)]
            return
        if self.escolhendo_parte is not None:
            self._clique_parte(evento)
            return
        if self.janela_cores is not None:
            self._clique_parte_janela(evento)
            return
        self.barra_texto.fechar_popup()
        if self.edicao_texto is not None:
            # Alça da caixa: sai da edição e redimensiona; dentro: cursor/seleção; fora: termina
            if self._controle_em(evento.x, evento.y) is None:
                if self.edicao_texto.clicou(evento.x, evento.y, estender=bool(evento.state & 1)):
                    self.gesto = {"tipo": "selecionar_texto"}
                    return
            self._terminar_edicao_texto()
        if self.modo_texto is not None:
            px, py = self._para_pagina(evento.x, evento.y)
            if 0 <= px <= self.largura_pagina and 0 <= py <= self.altura_pagina:
                self.tela.delete("criar_texto")
                self.gesto = {"tipo": "criar_texto", "guardado": False, "inicio": (px, py)}
                self.tela.create_rectangle(evento.x, evento.y, evento.x, evento.y, outline=DESTAQUE, dash=(5, 3),
                                           width=1, tags=("criar_texto",))
                return
            self.modo_texto = None
            self.tela.configure(cursor="")
            self.cursor_atual = ""
            return
        self.tela.focus_set()
        controle = self._controle_em(evento.x, evento.y)
        px, py = self._para_pagina(evento.x, evento.y)
        el = self.selecionado
        self.gesto = None
        if controle == "girar":
            self.gesto = {"tipo": "girar", "guardado": False}
        elif isinstance(controle, str):
            lado = int(controle[4])
            cantos = pg.cantos(el)
            meio = lambda i: ((cantos[i][0] + cantos[(i + 1) % 4][0]) / 2, (cantos[i][1] + cantos[(i + 1) % 4][1]) / 2)
            self.gesto = {
                "tipo": "esticar", "guardado": False, "ancora": meio((lado + 2) % 4), "ponto": meio(lado),
                "horizontal": lado % 2 == 1, "base": el["imagem"], "fator": 1.0,
                "tamanho": el.get("texto", {}).get("tamanho", 72),
            }
        elif controle is not None:
            cantos = pg.cantos(el)
            self.gesto = {
                "tipo": "tamanho", "guardado": False, "ancora": cantos[(controle + 2) % 4], "canto": cantos[controle], "escala": el["escala"],
            }
        else:
            achado = self._achar(px, py)
            if achado is None and el is not None and pg.dentro(el, px, py, so_caixa=True):
                achado = el
            if achado is None:
                if self.selecionado is None and not self.pagina["elementos"] and 0 <= px <= self.largura_pagina and 0 <= py <= self.altura_pagina:
                    self.colar()
                self.selecionado = None
                self._atualizar_controles()
                self.desenhar()
                return
            ja_selecionado = achado is self.selecionado
            self.selecionado = achado
            self.gesto = {"tipo": "mover", "guardado": False, "dx": px - achado["x"], "dy": py - achado["y"],
                          "inicio_tela": (evento.x, evento.y), "ja_selecionado": ja_selecionado}
            self._atualizar_controles()
            if not ja_selecionado:
                self.desenhar()

    @staticmethod
    def _normalizar(angulo):
        return (angulo + 180.0) % 360.0 - 180.0

    def _arrastar(self, evento):
        if self.borracha is not None:
            self._borracha_arrastar(evento)
            return
        if self.apagando is not None:
            if self.apagando["traco"] is not None:
                self._apagar_traco(evento)
            return
        if self.isolar is not None:
            laco = self.isolar.get("laco")
            if laco is not None and self.isolar.get("laco_retangulo"):
                # Retângulo do primeiro ponto até o mouse
                del laco[1:]
                laco.append((evento.x, evento.y))
                self.tela.delete("laco")
                (x0, y0), (x1, y1) = laco
                self.tela.create_rectangle(x0, y0, x1, y1, outline="#ff3ea5", width=2, dash=(6, 3), tags=("laco",))
            elif laco is not None:
                laco.append((evento.x, evento.y))
                self.tela.delete("laco")
                if len(laco) > 1:
                    self.tela.create_line(*[v for q in laco for v in q], fill="#ff3ea5", width=2, tags=("laco",))
            return
        if self.gesto and self.gesto.get("tipo") == "criar_texto":
            x0, y0 = self.gesto["inicio"]
            px, py = self._para_pagina(evento.x, evento.y)
            self.tela.delete("criar_texto")
            ax, ay = self._para_tela(x0, y0)
            self.tela.create_rectangle(ax, ay, evento.x, evento.y, outline=DESTAQUE, dash=(5, 3), width=1,
                                       tags=("criar_texto",))
            self.gesto["fim"] = (px, py)
            return
        if self.gesto and self.gesto.get("tipo") == "selecionar_texto":
            if self.edicao_texto is not None:
                self.edicao_texto.arrastou(evento.x, evento.y)
            return
        g, el = self.gesto, self.selecionado
        if not g or el is None:
            return
        if g["tipo"] == "mover" and not g["guardado"] and "inicio_tela" in g:
            # Um tremidinho do clique não conta como arrastar (senão clicar de novo no texto não edita)
            if math.dist(g["inicio_tela"], (evento.x, evento.y)) < 4:
                return
        if not g["guardado"]:
            self.barra_texto.esconder()
            self._guardar()
            g["guardado"] = True
            # A foto do Desfazer guarda cópias; o selecionado segue valendo nesta página
            self._entrar_camadas()
        px, py = self._para_pagina(evento.x, evento.y)
        if g["tipo"] == "esticar":
            if el.get("texto"):
                self._esticar_texto(g, el, px, py)
            else:
                self._esticar(g, el, px, py)
            return
        if g["tipo"] == "mover":
            el["x"], el["y"] = px - g["dx"], py - g["dy"]
            self._guias(g, el)
            self._mostrar_selecionado(self.camadas["nitida"])
            self._desenhar_selecao()
            return
        elif g["tipo"] == "tamanho":
            ax, ay = g["ancora"]
            cx, cy = g["canto"]
            vx, vy = cx - ax, cy - ay
            razao = ((px - ax) * vx + (py - ay) * vy) / max(vx * vx + vy * vy, 1e-6)
            minimo = pg.MENOR_LADO / max(min(el["imagem"].size) * g["escala"], 1e-6)
            razao = max(razao, minimo)
            el["escala"] = g["escala"] * razao
            el["x"], el["y"] = ax + vx * razao / 2, ay + vy * razao / 2
            lado = el["imagem"].size
            self.avisar(f"{round(lado[0] * el['escala'])} × {round(lado[1] * el['escala'])}")
        else:
            cx, cy = self._para_tela(el["x"], el["y"])
            angulo = math.degrees(math.atan2(evento.y - cy, evento.x - cx)) - 90.0
            if evento.state & 1:
                angulo = round(angulo / 15.0) * 15.0
            else:
                perto = round(angulo / 45.0) * 45.0
                if abs(angulo - perto) < 3.0:
                    angulo = perto
            el["angulo"] = self._normalizar(angulo)
            self.avisar(f"Girando: {el['angulo']:.0f}°")
        prova, escala_prova = self._prova()
        self._mostrar_selecionado(pg.rapida(prova, el["escala"] * self.fator / escala_prova, el["angulo"]))
        self._desenhar_selecao()

    def _guias(self, g, el):
        """Guias inteligentes do Canva: ímã e linha rosa quando a caixa alinha com a página ou com outra peça."""
        t = self.tela
        t.delete("guias")
        largura, altura = self.largura_pagina, self.altura_pagina
        if "alvos" not in g:
            xs, ys = [0, largura / 2, largura], [0, altura / 2, altura]
            for outro in self.pagina["elementos"]:
                if outro is el:
                    continue
                cs = pg.cantos(outro)
                x0, x1 = min(c[0] for c in cs), max(c[0] for c in cs)
                y0, y1 = min(c[1] for c in cs), max(c[1] for c in cs)
                xs += [x0, (x0 + x1) / 2, x1]
                ys += [y0, (y0 + y1) / 2, y1]
            g["alvos"] = (xs, ys)
        xs, ys = g["alvos"]
        cs = pg.cantos(el)
        meus_x = [min(c[0] for c in cs), el["x"], max(c[0] for c in cs)]
        meus_y = [min(c[1] for c in cs), el["y"], max(c[1] for c in cs)]
        limite = 7 / max(self.fator, 1e-6)
        rosa = "#ff3ea5"
        dx, alvo_x = min(((a - m, a) for a in xs for m in meus_x), key=lambda d: abs(d[0]))
        if abs(dx) <= limite:
            el["x"] += dx
            x, y0 = self._para_tela(alvo_x, 0)
            _, y1 = self._para_tela(alvo_x, altura)
            t.create_line(x, y0, x, y1, fill=rosa, width=1, dash=(4, 3) if alvo_x not in (largura / 2,) else None, tags=("guias",))
        dy, alvo_y = min(((a - m, a) for a in ys for m in meus_y), key=lambda d: abs(d[0]))
        if abs(dy) <= limite:
            el["y"] += dy
            x0, y = self._para_tela(0, alvo_y)
            x1, _ = self._para_tela(largura, alvo_y)
            t.create_line(x0, y, x1, y, fill=rosa, width=1, dash=(4, 3) if alvo_y not in (altura / 2,) else None, tags=("guias",))

    def _esticar_texto(self, g, el, px, py):
        """Lados da caixa: esquerda/direita mudam a largura e requebram o texto; cima/baixo mudam a altura
        da caixa (nunca menor que o texto), como no Canva. Os cantos mudam tudo junto (no gesto "tamanho")."""
        ax, ay = g["ancora"]
        vx, vy = g["ponto"][0] - ax, g["ponto"][1] - ay
        comprimento = math.hypot(vx, vy)
        if comprimento < 1e-6:
            return
        ux, uy = vx / comprimento, vy / comprimento
        projecao = max((px - ax) * ux + (py - ay) * uy, 8 * el["escala"])
        escala = max(el["escala"], 1e-6)
        margem = 2 * (3 + int(el["texto"].get("contorno", 0)))
        if g["horizontal"]:
            largura = min(max(projecao / escala - margem, 24), MAIOR_LADO)
            el["texto"]["largura"] = largura
            g["largura"] = largura
            self.avisar(f"Largura da caixa: {round(largura)} px")
        else:
            el["texto"]["altura"] = min(max(projecao / escala, 0), MAIOR_LADO)
            g["altura_nova"] = el["texto"]["altura"]
        pg.montar_texto(el)
        real = (el["imagem"].width if g["horizontal"] else el["imagem"].height) * escala
        if not g["horizontal"]:
            self.avisar(f"Altura da caixa: {round(real)} px")
        el["x"], el["y"] = ax + ux * real / 2, ay + uy * real / 2
        self.pagina["mini"] = None
        self._mostrar_selecionado(pg._desenhada(el, self.fator))
        self._desenhar_selecao()

    def _esticar(self, g, el, px, py):
        ax, ay = g["ancora"]
        vx, vy = g["ponto"][0] - ax, g["ponto"][1] - ay
        razao = ((px - ax) * vx + (py - ay) * vy) / max(vx * vx + vy * vy, 1e-6)
        base = g["base"]
        lado = base.width if g["horizontal"] else base.height
        # Nem some, nem pede uma imagem maior do que a memória aguenta
        razao = min(max(razao, pg.MENOR_LADO / max(lado * el["escala"], 1e-6)), MAIOR_LADO / max(lado, 1))
        g["fator"] = razao
        tamanho = (max(round(base.width * razao), 1), base.height) if g["horizontal"] else (base.width, max(round(base.height * razao), 1))
        el["imagem"], el["_cache"] = base.resize(tamanho, Image.Resampling.BILINEAR), None
        el["x"], el["y"] = ax + vx * razao / 2, ay + vy * razao / 2
        self.avisar(f"{round(tamanho[0] * el['escala'])} × {round(tamanho[1] * el['escala'])}")
        self._mostrar_selecionado(pg.rapida(el["imagem"], el["escala"] * self.fator, el["angulo"]))
        self._desenhar_selecao()

    def _fixar_esticada(self, g, el):
        """Ao soltar, recorte e cheio mudam de verdade: a imagem é sempre refeita a partir deles, com qualidade."""
        if el.get("texto"):
            # Texto não é esticado como bitmap: os parâmetros mudam e a imagem é redesenhada nítida.
            if g.get("horizontal"):
                el["texto"]["largura"] = g.get("largura", el["texto"]["largura"])
            elif g.get("altura_nova") is not None:
                el["texto"]["altura"] = g["altura_nova"]
            pg.montar_texto(el)
            self.pagina["mini"] = None
            return
        for chave in ("recorte", "cheio"):
            if el.get(chave) is not None:
                w, h = el[chave].size
                novo = (max(round(w * g["fator"]), 1), h) if g["horizontal"] else (w, max(round(h * g["fator"]), 1))
                el[chave] = el[chave].resize(novo, Image.Resampling.LANCZOS)
        # Sem origem, um refino que ainda esteja a caminho não volta com a forma antiga
        el["origem"], el["preciso"] = None, True
        pg.montar(el, preencher_interior)

    @staticmethod
    def _fixar_escala_texto(el):
        """Canto puxado num texto: a escala vira tamanho de fonte de verdade, e o texto é redesenhado nítido."""
        fator = el["escala"]
        if abs(fator - 1.0) < 1e-6:
            return
        p = dict(el["texto"])
        p["tamanho"] = max(round(p.get("tamanho", 72) * fator), 4)
        p["largura"] = max(p.get("largura", 520) * fator, 24)
        p["contorno"] = round(p.get("contorno", 0) * fator)
        p["altura"] = (p.get("altura", 0) or 0) * fator
        el["texto"] = p
        el["escala"] = 1.0
        pg.montar_texto(el)

    def _atualizar_barra_texto(self):
        barra = getattr(self, "barra_texto", None)
        if barra is None:
            return
        el = self.selecionado
        if el is not None and el.get("texto") and self.isolar is None and self.janela_cores is None:
            barra.mostrar(el)
        else:
            barra.esconder()

    def _soltar(self, evento):
        if self.borracha is not None:
            self._borracha_soltar()
            return
        if self.apagando is not None:
            if self.apagando["traco"] is not None:
                self._apagar_traco(evento, fim=True)
            return
        if self.isolar is not None:
            self._iso_soltar(evento)
            return
        if self.gesto and self.gesto.get("tipo") == "criar_texto":
            x0, y0 = self.gesto["inicio"]
            fim = self.gesto.get("fim") or self._para_pagina(evento.x, evento.y)
            x1, y1 = fim
            self.tela.delete("criar_texto")
            self.gesto = None
            self.modo_texto = None
            self.tela.configure(cursor="")
            self.cursor_atual = ""
            arrastou = math.dist((x0, y0), (x1, y1)) * self.fator > 8
            largura = max(abs(x1 - x0), 120) if arrastou else None
            topo_x, topo_y = min(x0, x1) if arrastou else x0, min(y0, y1) if arrastou else y0
            self._criar_texto(topo_x, topo_y, largura)
            return
        self.tela.delete("guias")
        if self.gesto and self.gesto.get("tipo") == "selecionar_texto":
            self.gesto = None
            return
        g, el = self.gesto, self.selecionado
        if g and g["tipo"] == "mover" and not g["guardado"] and g.get("ja_selecionado") and el is not None and el.get("texto"):
            # Clicar de novo num texto já selecionado entra na edição, com o cursor onde clicou (Canva)
            self.gesto = None
            self._comecar_edicao_texto(el)
            self.edicao_texto.clicou(evento.x, evento.y)
            return
        if self.gesto and self.gesto["guardado"]:
            if self.gesto["tipo"] == "esticar":
                self._fixar_esticada(self.gesto, self.selecionado)
                if self.selecionado.get("texto"):
                    self.lembrar_estilo_texto(self.selecionado["texto"])   # largura da caixa
            elif self.gesto["tipo"] == "tamanho" and self.selecionado.get("texto"):
                self._fixar_escala_texto(self.selecionado)
                self.lembrar_estilo_texto(self.selecionado["texto"])
            self.pagina["mini"] = None
            self.camadas = None
            # A versão leve dá lugar à final, com qualidade
            self.desenhar()
            self.desenhar_faixa()
        self.gesto = None

    # ------------------------------------------------------------------ Balde de tinta

    def entrar_balde(self, tinta=None):
        """`tinta`: uma cor (r, g, b) ou um dos cristais; o botão Cristal abre o balde já com o cristal."""
        if self.balde is not None:
            if tinta is None or tinta == self.balde["cor"]:
                self.sair_balde()
            else:
                self._balde_tinta(tinta)
            return
        if self.janela_cores is not None or self.isolar is not None:
            return
        self.sair_borracha()
        self.tela.delete("selecao")
        self.balde = {"cor": tinta or (229, 57, 53)}
        painel = tk.Frame(self.tela, bg=tema.CARD, padx=10, pady=6, highlightthickness=1, highlightbackground=tema.BORDA)
        tk.Label(painel, text="Clique para pintar", bg=tema.CARD, fg=TEXTO, font=("Segoe UI", 9)).pack(side="left", padx=(0, 8))
        bolinhas = tk.Canvas(painel, height=30, width=len(pg.CORES_FUNDO) * 22 + 2 * 24 + 44, bg=tema.CARD, highlightthickness=0, cursor="hand2")
        # O quadradinho de trás lembra a tinta da última vez que o balde foi usado
        anterior = getattr(self, "ultima_tinta", None)
        if anterior is not None and anterior is not self.balde["cor"]:
            self.balde["anterior"] = anterior
        bolinhas.pack(side="left", padx=(0, 8))
        self.balde["bolinhas"] = bolinhas
        self._botao(painel, "Outra cor…", self._balde_outra_cor, PAINEL).pack(side="left", padx=(0, 8))
        self._botao(painel, "↶ Desfazer", self.desfazer, PAINEL).pack(side="left", padx=(0, 8))
        self._botao(painel, "Terminar", self.sair_balde, DESTAQUE).pack(side="left")
        # Embaixo da página, perto dos botões: em cima ele tapava a imagem
        painel.place(relx=0.5, rely=1.0, y=-6, anchor="s")
        self.painel_balde = painel
        self._balde_bolinhas()
        self.tela.configure(cursor="spraycan")
        self.cursor_atual = "spraycan"
        self.avisar("Balde ligado: clique numa parte da imagem para pintar, ou fora dela para pintar o fundo.", VERDE)

    def _balde_bolinhas(self):
        """Uma bolinha por cor e dois diamantes de cristal; a escolhida ganha anel, o quadrado mostra a cor atual."""
        t = self.balde["bolinhas"]
        t.delete("all")
        tinta = self.balde["cor"]
        atual = "#%02x%02x%02x" % tinta if isinstance(tinta, tuple) and len(tinta) == 3 else None
        for i, (_, cor) in enumerate(pg.CORES_FUNDO):
            x = 12 + i * 22
            if cor == atual:
                t.create_oval(x - 11, 2, x + 11, 24, outline=DESTAQUE, width=2)
            t.create_oval(x - 8, 5, x + 8, 21, fill=cor, outline="#5a5a64", tags=(f"c{i}",))
            t.tag_bind(f"c{i}", "<Button-1>", lambda _e, c=cor: self._balde_cor(c))
        # Diamantes: cristal azul e roxo, e cristal na cor da parte (metades de várias cores)
        x = 12 + len(pg.CORES_FUNDO) * 22 + 4
        for nome, cores in ((CRISTAL_AZUL, ("#7fb8ff", "#2a5ee8", "#8a4cf0", "#4b2bb8")), (CRISTAL_NA_COR, ("#ffd23f", "#ff4f6d", "#3ecf6a", "#3a8bff"))):
            if tinta == nome:
                t.create_oval(x - 11, 2, x + 11, 24, outline=DESTAQUE, width=2)
            topo, esq, dir_, baixo = (x, 4), (x - 8, 11), (x + 8, 11), (x, 22)
            meio = (x, 11)
            for (a, b, c), cor in zip(((topo, esq, meio), (topo, meio, dir_), (esq, meio, baixo), (meio, dir_, baixo)), cores):
                t.create_polygon(*a, *b, *c, fill=cor, outline="", tags=(nome.replace(" ", "_"),))
            t.tag_bind(nome.replace(" ", "_"), "<Button-1>", lambda _e, n=nome: self._balde_tinta(n))
            x += 24
        # Os dois quadradinhos do Paint: na frente a tinta de agora, atrás a anterior (clicar nele troca as duas)
        self._quadradinho(t, x + 3, 1, self.balde.get("anterior"), "anterior", 18)
        self._quadradinho(t, x - 6, 10, tinta, "atual", 18)
        t.tag_bind("anterior", "<Button-1>", lambda _e: self._balde_trocar())

    def _quadradinho(self, t, x, y, tinta, marca, lado=15):
        """Um quadradinho mostrando a tinta: cor, textura do conta-gotas ou cristal."""
        t.create_rectangle(x, y, x + lado, y + lado, fill="#25252c", outline=TEXTO, tags=(marca,))
        if tinta is None:
            return
        if isinstance(tinta, tuple) and len(tinta) == 3:
            t.create_rectangle(x + 1, y + 1, x + lado - 1, y + lado - 1, fill="#%02x%02x%02x" % tinta, outline="", tags=(marca,))
        elif isinstance(tinta, tuple) and tinta[0] == "textura":
            foto = ImageTk.PhotoImage(tinta[1].convert("RGB").resize((lado - 2, lado - 2), Image.Resampling.BILINEAR))
            self.balde[f"foto_{marca}"] = foto
            t.create_image(x + 1, y + 1, image=foto, anchor="nw", tags=(marca,))
        else:
            # Cristal: o diamantezinho dentro do quadrado
            cores = ("#7fb8ff", "#2a5ee8", "#8a4cf0", "#4b2bb8") if tinta == CRISTAL_AZUL else ("#ffd23f", "#ff4f6d", "#3ecf6a", "#3a8bff")
            cx, topo, meio, baixo = x + lado / 2, y + 2, y + lado * 0.42, y + lado - 2
            esq, dir_ = x + 2, x + lado - 2
            for pontos, cor in zip((((cx, topo), (esq, meio), (cx, meio)), ((cx, topo), (cx, meio), (dir_, meio)),
                                    ((esq, meio), (cx, meio), (cx, baixo)), ((cx, meio), (dir_, meio), (cx, baixo))), cores):
                t.create_polygon(*[v for p in pontos for v in p], fill=cor, outline="", tags=(marca,))

    def _balde_trocar(self):
        anterior = self.balde.get("anterior")
        if anterior is not None:
            self._balde_tinta(anterior)

    def _balde_tinta(self, tinta):
        if tinta is not self.balde["cor"] and tinta != self.balde["cor"]:
            # A de antes vai para o quadradinho de trás
            self.balde["anterior"] = self.balde["cor"]
        self.balde["cor"] = tinta
        self._balde_bolinhas()
        if tinta in (CRISTAL_AZUL, CRISTAL_NA_COR):
            self.avisar("Cristal no balde: clique nas partes que vão virar cristal.", VERDE)

    def _balde_cor(self, cor_hex):
        self._balde_tinta(tuple(int(cor_hex[i:i + 2], 16) for i in (1, 3, 5)))

    def _balde_outra_cor(self):
        tinta = self.balde["cor"]
        rgb, cor_hex = colorchooser.askcolor(color="#%02x%02x%02x" % tinta if isinstance(tinta, tuple) and len(tinta) == 3 else "#e53935", parent=self.raiz, title="Cor do balde")
        if rgb is not None and self.balde is not None:
            self._balde_cor(cor_hex)

    def sair_balde(self):
        if self.balde is None:
            return
        self.ultima_tinta = self.balde["cor"]
        self.balde = None
        if self.painel_balde is not None:
            self.painel_balde.destroy()
            self.painel_balde = None
        self.tela.configure(cursor="")
        self.cursor_atual = ""
        self._atualizar_controles()
        self.desenhar()
        self.avisar("Balde desligado.")

    def _balde_clique(self, evento):
        px, py = self._para_pagina(evento.x, evento.y)
        el = self._achar(px, py)
        cor = self.balde["cor"]
        if cor in (CRISTAL_AZUL, CRISTAL_NA_COR):
            if el is None:
                self.avisar("O cristal pinta partes das imagens; o fundo da página é com as cores.", AMARELO)
                return
            self.selecionado = el
            self.virar_cristal(px, py, cor == CRISTAL_NA_COR)
            self.selecionado = None
            self.desenhar()
            return
        eh_textura = isinstance(cor, tuple) and cor[0] == "textura"
        if el is None:
            # Fora das imagens: pinta o fundo da página, como no Paint
            if not eh_textura:
                self.trocar_fundo("#%02x%02x%02x" % cor)
            return
        u, v = pg.para_local(el, px, py)
        nova = textura.colar(el["imagem"], u, v, cor[1]) if eh_textura else textura.pintar(el["imagem"], u, v, cor)
        if nova is None:
            self.avisar("Aí é contorno. Clique no meio da parte que quer pintar.", AMARELO)
            return
        self._guardar()
        el.update(recorte=nova, cheio=None, origem=None, preciso=True, interior=False, ajustes=[], imagem=nova, _cache=None)
        self.selecionado = None
        self._mudou_imagem()
        self.avisar("Pintado! Ctrl+Z desfaz.", VERDE)

    # ------------------------------------------------------------------ Borracha

    def entrar_borracha(self):
        if self.borracha is not None:
            self.sair_borracha()
            return
        self.sair_balde()
        if not self.pagina["elementos"] or self.janela_cores is not None or self.isolar is not None:
            return
        self.tela.delete("selecao")
        self.borracha = {"tamanho": tk.IntVar(value=TAMANHO_BORRACHA), "traco": None, "cor": None, "cor_hex": None}
        painel = tk.Frame(self.tela, bg=tema.CARD, padx=10, pady=6, highlightthickness=1, highlightbackground=tema.BORDA)
        dica = tk.Label(painel, text="Arraste para apagar   •   Rodinha ou barra: tamanho   •   Ctrl+Z: volta", bg=tema.CARD, fg=TEXTO, font=("Segoe UI", 9))
        dica.pack(side="left", padx=(0, 10))
        tk.Scale(
            painel, from_=1, to=200, orient="horizontal", variable=self.borracha["tamanho"], length=140, showvalue=False,
            bg=tema.CARD, fg=TEXTO, troughcolor=tema.BORDA, activebackground=DESTAQUE, highlightthickness=0, bd=0,
        ).pack(side="left", padx=(0, 10))
        botao_cor = self._botao(painel, "Cor: transparente", self._borracha_escolher_cor, PAINEL)
        botao_cor.pack(side="left", padx=(0, 8))
        self._botao(painel, "Conta-gotas", self._borracha_conta_gotas, PAINEL).pack(side="left", padx=(0, 8))
        botao_sem_cor =self._botao(painel, "Sem cor", self._borracha_sem_cor, PAINEL)
        self.borracha.update(dica=dica, botao_cor=botao_cor, botao_sem_cor=botao_sem_cor)
        self._botao(painel, "Terminar", self.sair_borracha, DESTAQUE).pack(side="left")
        painel.place(relx=0.5, y=6, anchor="n")
        self.painel_borracha = painel
        self.tela.configure(cursor="circle")
        self.cursor_atual = "circle"
        self.avisar("Borracha ligada: passe em qualquer imagem da página.", VERDE)

    def sair_borracha(self):
        if self.borracha is None:
            return
        self._borracha_soltar()
        self.borracha = None
        if self.painel_borracha is not None:
            self.painel_borracha.destroy()
            self.painel_borracha = None
        self.tela.delete("pincel")
        self.tela.configure(cursor="")
        self.cursor_atual = ""
        self._atualizar_controles()
        self.desenhar()
        self.avisar("Borracha desligada.")

    def _borracha_escolher_cor(self):
        rgb, cor_hex = colorchooser.askcolor(color=self.borracha["cor_hex"], parent=self.raiz, title="Cor da borracha")
        if rgb is None or self.borracha is None:
            return
        self.borracha.update(cor=tuple(round(c) for c in rgb), cor_hex=cor_hex)
        self._borracha_mostrar_cor()

    def _borracha_sem_cor(self):
        self.borracha.update(cor=None, cor_hex=None)
        self._borracha_mostrar_cor()

    def _borracha_mostrar_cor(self):
        b = self.borracha
        if b["cor"] is None:
            b["botao_cor"].configure(text="Cor: transparente", bg=PAINEL, fg=TEXTO, activebackground=PAINEL, activeforeground=TEXTO)
            b["botao_sem_cor"].pack_forget()
            b["dica"].configure(text="Arraste para apagar   •   Rodinha ou barra: tamanho   •   Ctrl+Z: volta")
            return
        r, g, bl = b["cor"]
        letra = "#111111" if 0.299 * r + 0.587 * g + 0.114 * bl > 150 else "#ffffff"
        b["botao_cor"].configure(text=f"Cor: {b['cor_hex']}", bg=b["cor_hex"], fg=letra, activebackground=b["cor_hex"], activeforeground=letra)
        b["botao_sem_cor"].pack(side="left", padx=(0, 8), after=b["botao_cor"])
        b["dica"].configure(text="Arraste para pintar   •   Rodinha ou barra: tamanho   •   Ctrl+Z: volta")

    def _borracha_aplicar(self, imagem):
        """Sem cor o traço apaga; com cor, ele pinta por cima e deixa opaco."""
        b = self.borracha
        nova = imagem.copy()
        if b["cor"] is None:
            nova.putalpha(ImageChops.darker(nova.getchannel("A"), b["traco"]))
        else:
            nova.paste((*b["cor"], 255), mask=ImageOps.invert(b["traco"]))
        return nova

    def _anel_remover(self, x, y):
        """Ferramenta Remover: círculo do tamanho do pincel seguindo o mouse (como no Photoshop)."""
        r = self.PINCEL_APAGAR / 2
        self.tela.delete("anel_remover")
        self.tela.create_oval(x - r, y - r, x + r, y + r, outline="#0b2a33", width=4, tags=("anel_remover",))
        self.tela.create_oval(x - r, y - r, x + r, y + r, outline="#7fe9ff", width=2, tags=("anel_remover",))

    def _roda_borracha(self, evento):
        if self.apagando is not None:
            # Rodinha muda o tamanho do pincel da Ferramenta Remover
            self.PINCEL_APAGAR = min(max(self.PINCEL_APAGAR + (4 if evento.delta > 0 else -4), 6), 300)
            self._anel_remover(evento.x, evento.y)
            return "break"
        if self.borracha is None:
            return None   # sem pincel: a rodinha rola a página (Continue criando embaixo)
        tamanho = self.borracha["tamanho"]
        # Passo menor quando o pincel é pequeno: desce até 1 px para detalhe fino
        atual = tamanho.get()
        passo = 1 if atual <= 10 else (3 if atual <= 30 else 6)
        tamanho.set(min(max(atual + (passo if evento.delta > 0 else -passo), 1), 200))
        self._desenhar_pincel(evento.x, evento.y)
        return "break"

    # ------------------------------------------------------------------ Página que rola (Continue criando)

    def _tamanho_rolagem(self, evento):
        self.rolagem.itemconfigure(self._janela_conteudo, width=evento.width)
        if int(self.editor.cget("height")) != evento.height:
            self.editor.configure(height=evento.height)
        self.raiz.after_idle(self._pintar_rolagem)

    def _roda_pagina(self, evento):
        # Só a janela principal; as outras janelas (cores, texto...) cuidam da própria rodinha
        try:
            if evento.widget.winfo_toplevel() is not self.raiz:
                return
        except (KeyError, AttributeError, tk.TclError):
            return
        self._rolar_para(self.rolagem.yview()[0], -evento.delta * 0.9)

    def _rolar_para(self, inicio, pixels=0):
        alto = max(self.conteudo.winfo_height(), 1)
        self.rolagem.yview_moveto(min(max(inicio + pixels / alto, 0.0), 1.0))
        self.secao_projetos.ver_se_aparece()

    def ir_para_projetos(self):
        """Botão Projetos: desce até o Continue criando, devagarzinho como no Canva."""
        destino = self.secao_projetos.winfo_y() / max(self.conteudo.winfo_height(), 1)
        destino = min(destino, 1.0 - self.rolagem.yview()[1] + self.rolagem.yview()[0])
        self._deslizar(destino)

    def ir_para_editor(self):
        self._deslizar(0.0)

    def _deslizar(self, destino, passo=0):
        atual = self.rolagem.yview()[0]
        if passo >= 14 or abs(destino - atual) < 0.002:
            self.rolagem.yview_moveto(destino)
            self.secao_projetos.ver_se_aparece()
            return
        self.rolagem.yview_moveto(atual + (destino - atual) * 0.35)
        self.raiz.after(14, lambda: self._deslizar(destino, passo + 1))

    def _mexeu_rolagem(self, inicio, fim):
        self._rolagem_pos = (float(inicio), float(fim))
        self._pintar_rolagem()

    def _pintar_rolagem(self):
        """Barrinha fina e arredondada na direita, como a do Canva."""
        b = self.barra_rolagem
        b.delete("all")
        inicio, fim = getattr(self, "_rolagem_pos", (0.0, 1.0))
        if fim - inicio >= 0.999:
            return
        h = b.winfo_height()
        y0, y1 = 4 + inicio * (h - 8), 4 + fim * (h - 8)
        tema.arredondado(b, 2, y0, 8, max(y1, y0 + 30), 3, fill="#4a4a58", outline="")

    def _arrastar_rolagem(self, evento):
        inicio, fim = getattr(self, "_rolagem_pos", (0.0, 1.0))
        visivel = fim - inicio
        self._rolar_para(min(max(evento.y / max(self.barra_rolagem.winfo_height(), 1) - visivel / 2, 0.0), 1.0 - visivel))

    def _desenhar_pincel(self, x, y):
        raio = self.borracha["tamanho"].get() / 2
        self.tela.delete("pincel")
        self.tela.create_oval(x - raio, y - raio, x + raio, y + raio, outline=self.borracha["cor_hex"] or "white", width=2, tags=("pincel",))
        self.tela.create_oval(x - raio - 1, y - raio - 1, x + raio + 1, y + raio + 1, outline="#17171c", tags=("pincel",))

    def _achar_caixa(self, x, y, menos=None):
        """A imagem de cima cuja caixa tem o ponto, mesmo na parte transparente: a borracha com cor pinta ali."""
        for elemento in reversed(self.pagina["elementos"]):
            if elemento is not menos and pg.dentro(elemento, x, y, so_caixa=True):
                return elemento
        return None

    def _borracha_conta_gotas(self):
        """Próximo clique na imagem pega a cor daquele ponto para a borracha pintar."""
        self.borracha["pegando"] = True
        self.tela.configure(cursor="crosshair")
        self.avisar("Conta-gotas: clique na cor que quer usar.", DESTAQUE)

    def _borracha_apertar(self, evento):
        px, py = self._para_pagina(evento.x, evento.y)
        if self.borracha.pop("pegando", False):
            self.tela.configure(cursor="circle")
            el = self._achar(px, py)
            if el is None:
                self.avisar("Esse clique caiu fora das imagens. Clique no conta-gotas de novo.", AMARELO)
                return
            u, v = pg.para_local(el, px, py)
            img = el["imagem"]
            r, g, b, a = img.getpixel((min(max(int(u), 0), img.width - 1), min(max(int(v), 0), img.height - 1)))
            self.borracha.update(cor=(r, g, b), cor_hex=f"#{r:02x}{g:02x}{b:02x}")
            self._borracha_mostrar_cor()
            self.avisar(f"Cor pega: #{r:02x}{g:02x}{b:02x}. Agora é só pintar.", VERDE)
            return
        el = self.selecionado
        achado = self._achar(px, py)
        if achado is None and (el is None or not pg.dentro(el, px, py, so_caixa=True)):
            achado = self._achar_caixa(px, py)
        if achado is not None and (el is None or not pg.dentro(el, px, py)):
            self.selecionado = el = achado
            self._atualizar_controles()
        if el is None or not pg.dentro(el, px, py, so_caixa=True):
            return
        self._guardar()
        self._entrar_camadas()
        self.tela.delete("selecao")
        self.borracha.update(
            traco=Image.new("L", el["imagem"].size, 255), base=el["imagem"], ponto=pg.para_local(el, px, py), quadro=0.0,
            largura=max(self.borracha["tamanho"].get() / max(el["escala"] * self.fator, 1e-6), 1.0),
        )
        self._borracha_riscar(pg.para_local(el, px, py))

    def _borracha_arrastar(self, evento):
        self._desenhar_pincel(evento.x, evento.y)
        px, py = self._para_pagina(evento.x, evento.y)
        # Livre: o traço que começou fora entra numa imagem, ou passa de uma imagem para outra
        if self.borracha["traco"] is None:
            if self._achar_caixa(px, py) is not None:
                self._borracha_apertar(evento)
            return
        el = self.selecionado
        if not pg.dentro(el, px, py, so_caixa=True):
            outra = self._achar(px, py) or self._achar_caixa(px, py, menos=el)
            if outra is not None:
                self._borracha_soltar()
                self._borracha_apertar(evento)
                return
        self._borracha_riscar(pg.para_local(el, px, py))

    def _borracha_riscar(self, ponto):
        b = self.borracha
        largura = b["largura"]
        d = ImageDraw.Draw(b["traco"])
        d.line((*b["ponto"], *ponto), fill=0, width=round(largura))
        for x, y in (b["ponto"], ponto):
            d.ellipse((x - largura / 2, y - largura / 2, x + largura / 2, y + largura / 2), fill=0)
        b["ponto"] = ponto
        # Em imagem grande, o mouse corre mais que a tela: o traço não se perde, só o quadro espera
        agora = time.perf_counter()
        if agora - b["quadro"] >= 0.03:
            b["quadro"] = agora
            self._borracha_mostrar()

    def _borracha_mostrar(self):
        b, el = self.borracha, self.selecionado
        el["imagem"], el["_cache"] = self._borracha_aplicar(b["base"]), None
        self._mostrar_selecionado(pg._desenhada(el, self.fator))

    def _borracha_soltar(self):
        b, el = self.borracha, self.selecionado
        if b is None or b["traco"] is None:
            return
        self._borracha_mostrar()
        # Recorte e cheio apagam junto: é deles que a imagem é refeita ao mudar cor ou interior
        for chave in ("recorte", "cheio"):
            if el.get(chave) is not None:
                el[chave] = self._borracha_aplicar(el[chave])
        # Sem origem, um refino que ainda esteja a caminho não traz de volta o que foi apagado
        el["origem"], el["preciso"] = None, True
        b["traco"] = None
        self.pagina["mini"] = None
        self.camadas = None
        self.desenhar()
        self.tela.delete("selecao")
        self.desenhar_faixa()
        self.pedir_salvamento()

    # ------------------------------------------------------------------ Isolar

    def entrar_isolar(self, so_laco=False):
        """`so_laco`: o botão Laço, que só usa o contorno à mão e não precisa da IA."""
        self.sair_borracha()
        self.sair_balde()
        el = self.selecionado
        if el is None or self.janela_cores is not None or self.isolar is not None:
            return
        if not self.ia_pronta and not so_laco:
            self.avisar("A IA ainda está carregando. Tente de novo em instantes.", AMARELO)
            return
        self.proximo_trabalho += 1
        self.isolar = iso = {
            "id": self.proximo_trabalho, "elemento": el, "pronto": False, "acoes": [], "mascara_ia": None,
            "tamanho": el["imagem"].size, "laco": None, "pecas": 0, "pedido": 0, "analise_pedida": False,
            "por_cor": selecao_cor.parece_desenho(el["imagem"]), "laco_direto": so_laco,
        }
        self._criar_painel_isolar()
        if so_laco:
            self.avisar("Laço: contorne com o mouse o que quer separar; ao soltar, vira uma peça solta. Esc cancela.", VERDE)
        elif iso["por_cor"]:
            self.avisar("Clique no item uma vez: pego toda a parte dessa cor, com o contorno dela.", VERDE)
        else:
            self._pedir_analise()
        self._atualizar_controles()
        self.desenhar()

    def entrar_laco(self, retangular=False):
        """Botão Laço: o Isolar só com a mão livre; cada contorno, ao soltar, já vira peça solta.
        `retangular`: arrasta um retângulo, como o recorte do Lightshot."""
        if self.isolar is not None:
            antes = self.isolar.get("laco_retangulo", False)
            self.sair_isolar()
            if antes == retangular:
                return
        if self.selecionado is None and self.pagina["elementos"]:
            # Não precisa marcar a imagem antes: começa na de cima e troca sozinho para a que for clicada/contornada
            self.selecionado = self.pagina["elementos"][-1]
        if self.selecionado is None:
            self.avisar("Cole uma imagem primeiro para usar o Laço.", AMARELO)
            return
        self.entrar_isolar(so_laco=True)
        if self.isolar is not None and retangular:
            self.isolar["laco_retangulo"] = True
            self.avisar("Laço retangular: arraste um retângulo; ao soltar, vira uma peça solta. Esc cancela.", VERDE)

    def trocar_jeito_isolar(self):
        """Por cor serve para desenho; a IA de clique, para foto. Se um errar, o outro costuma acertar."""
        iso = self.isolar
        if iso is None:
            return
        iso["por_cor"] = not iso["por_cor"]
        iso["mascara_ia"] = None
        self.botao_jeito.configure(text="Marcar com a IA" if iso["por_cor"] else "Marcar pela cor")
        if iso["por_cor"]:
            self.avisar("Marcando pela cor: clique no item uma vez.", VERDE)
        elif not iso["analise_pedida"]:
            self._pedir_analise()
        else:
            self.avisar("Marcando com a IA: clique nas partes do item.", VERDE)
        self._iso_pedir_mascara()
        self._pintar_isolar()

    def _pedir_analise(self):
        iso = self.isolar
        el = iso["elemento"]
        branco = Image.new("RGB", el["imagem"].size, "white")
        branco.paste(el["imagem"], mask=el["imagem"].getchannel("A"))
        iso["pronto"] = False
        iso["analise_pedida"] = True
        self.avisar("A IA está analisando a imagem, uns 6 segundos… Dá para já usar o laço.")
        self.ia_conexao.send(("analisar", (iso["id"], (branco.size, branco.tobytes()))))

    def _iso_analisado(self, identificador):
        iso = self.isolar
        if iso is None or iso["id"] != identificador:
            return
        iso["pronto"] = True
        if iso["por_cor"]:
            return
        if any(a[0] in "pn" for a in iso["acoes"]):
            self._iso_pedir_mascara()
        self.avisar("Pronto! Clique nas partes do item. Quanto mais partes, melhor.", VERDE)

    def _iso_pedir_mascara(self):
        iso = self.isolar
        positivos = [a[1] for a in iso["acoes"] if a[0] == "p"]
        negativos = [a[1] for a in iso["acoes"] if a[0] == "n"]
        iso["pedido"] += 1
        if not positivos:
            iso["mascara_ia"] = None
            self._pintar_isolar()
            return
        if iso["por_cor"]:
            threading.Thread(
                target=self._calcular_por_cor, args=(iso["id"], iso["pedido"], iso["elemento"]["imagem"], positivos, negativos), daemon=True,
            ).start()
        elif iso.get("pronto"):
            self.ia_conexao.send(("pontos", (iso["id"], (positivos, negativos))))

    def _calcular_por_cor(self, identificador, pedido, imagem, positivos, negativos):
        try:
            self.fila.put(("mascara_cor", (identificador, pedido, selecao_cor.mascara(imagem, positivos, negativos))))
        except Exception:
            logging.exception("Falha ao marcar pela cor")
            self.fila.put(("aviso", ("Não consegui marcar pela cor. Tente com a IA.", VERMELHO)))

    def _iso_mascara_cor(self, identificador, pedido, mascara):
        iso = self.isolar
        # Vale só a resposta do último clique
        if iso is None or iso["id"] != identificador or iso["pedido"] != pedido or not iso["por_cor"]:
            return
        iso["mascara_ia"] = mascara
        self._pintar_isolar()
        self._iso_soltar_sozinho()

    def _iso_mascara(self, identificador, pixels):
        iso = self.isolar
        if iso is None or iso["id"] != identificador or iso["por_cor"]:
            return
        iso["mascara_ia"] = Image.frombytes("L", iso["tamanho"], pixels)
        self._pintar_isolar()
        self._iso_soltar_sozinho()

    def _iso_soltar_sozinho(self):
        """Marcou o item: solta sozinho, sem precisar de botão. Se a marca estiver vazia, não faz nada."""
        iso = self.isolar
        # Antes recortava sozinho no 1º clique (pegava só uma parte e fechava). Agora marca várias partes,
        # vendo os pontos, e confirma com Enter ou no botão Recortar
        if iso is not None and iso["mascara_ia"] is not None and iso["mascara_ia"].getbbox() is not None:
            self.avisar("Marcado. Clique em mais partes (botão direito tira) e aperte Enter para recortar.", VERDE)

    def _iso_mascara_final(self):
        """O que a IA marcou, mais e menos os laços, só onde a imagem existe."""
        iso = self.isolar
        mascara = iso["mascara_ia"].copy() if iso["mascara_ia"] is not None else Image.new("L", iso["tamanho"], 0)
        for acao in iso["acoes"]:
            if acao[0] in ("l+", "l-"):
                ImageDraw.Draw(mascara).polygon(acao[1], fill=255 if acao[0] == "l+" else 0)
        return mascara

    def _iso_clique(self, x, y, adicionar):
        iso = self.isolar
        px, py = self._para_pagina(x, y)
        debaixo = self._achar(px, py)
        if debaixo is not None and debaixo is not iso["elemento"] and not iso["acoes"]:
            # Clicou em outra imagem: a marcação passa a ser nela
            iso.update(elemento=debaixo, tamanho=debaixo["imagem"].size, acoes=[], mascara_ia=None, ultima_peca=None,
                       analise_pedida=False, pronto=False)
            self.selecionado = debaixo
            self.camadas = None
        if not iso["por_cor"] and not iso["analise_pedida"]:
            self._pedir_analise()
        u, v = pg.para_local(iso["elemento"], px, py)
        w, h = iso["tamanho"]
        if not (0 <= u < w and 0 <= v < h):
            return
        iso["acoes"].append(("p" if adicionar else "n", (u, v)))
        self._iso_pedir_mascara()
        self._pintar_isolar()

    def _iso_soltar(self, evento):
        iso = self.isolar
        laco, iso["laco"] = iso.get("laco"), None
        self.tela.delete("laco")
        if not laco:
            return
        if iso.get("laco_retangulo") and len(laco) >= 2:
            (x0, y0), (x1, y1) = laco[0], laco[-1]
            laco = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        comprimento = sum(math.dist(a, b) for a, b in zip(laco, laco[1:]))
        if comprimento < 8:
            # Clique solto marca a parte (pela cor ou pela IA), também no Laço: antes era ignorado e
            # "Marcar pela cor/com a IA" não fazia nada. Depois de um clique, o laço não recorta mais sozinho.
            iso["laco_direto"] = False
            self._iso_clique(evento.x, evento.y, True)
            return
        if iso.get("laco_direto"):
            # O laço vale para a imagem onde ele foi desenhado (o meio do contorno), mesmo que outra estivesse selecionada
            mx, my = self._para_pagina(sum(p[0] for p in laco) / len(laco), sum(p[1] for p in laco) / len(laco))
            debaixo = self._achar(mx, my)
            if debaixo is not None and debaixo is not iso["elemento"]:
                iso.update(elemento=debaixo, tamanho=debaixo["imagem"].size, acoes=[], mascara_ia=None, ultima_peca=None)
                self.selecionado = debaixo
        pontos = [pg.para_local(iso["elemento"], *self._para_pagina(x, y)) for x, y in laco]
        if len(pontos) >= 3:
            iso["acoes"].append(("l-" if evento.state & 1 else "l+", pontos))
            self._pintar_isolar()
            if iso.get("laco_direto"):
                self.confirmar_isolar()

    def _iso_desfazer(self):
        iso = self.isolar
        if not iso["acoes"]:
            return
        ultima = iso["acoes"].pop()
        if ultima[0] in "pn":
            self._iso_pedir_mascara()
        self._pintar_isolar()

    def confirmar_isolar(self):
        iso = self.isolar
        if iso is None:
            return
        mascara = self._iso_mascara_final()
        el = iso["elemento"]
        alfa = np.array(el["imagem"].getchannel("A")) >= 8
        marcado = np.array(mascara) >= 128
        if not (alfa & marcado).any():
            self.avisar("Marque um item primeiro: clique nele ou contorne com o mouse.", AMARELO)
            return
        if (alfa & ~marcado).sum() < 20:
            self.avisar("Isso é a imagem inteira. Ela já está solta: é só arrastar.", AMARELO)
            return
        mascara = self._limpar_mascara_recorte(alfa, marcado)
        self._guardar()
        foto_aqui = next(p for p in self.paginas if any(e is el for e in p["elementos"]))
        peca = pg.separar(el, mascara, preencher_interior)
        lista = foto_aqui["elementos"]
        # Cada peça nova fica logo acima da anterior, sem pular outras imagens da página
        referencia = iso.get("ultima_peca")
        if not any(e is referencia for e in lista):
            referencia = el
        lista.insert(next(i for i, e in enumerate(lista) if e is referencia) + 1, peca)
        foto_aqui["mini"] = None
        iso["acoes"] = []
        iso["mascara_ia"] = None
        iso["pecas"] += 1
        iso["ultima_peca"] = peca
        # Recortou, terminou: sai do modo sozinho e a peça já fica selecionada para arrastar (errou? Ctrl+Z)
        self.sair_isolar()
        self.avisar("Recortado! A peça já está solta para arrastar. Errou? Ctrl+Z desfaz.", VERDE)

    @staticmethod
    def _limpar_mascara_recorte(alfa, marcado):
        """Tira as falhas do recorte: tapa buracos na peça, alarga 2 px a borda e traz junto os
        farelos que sobrariam grudados nela (pontas de dedo, fiapos de borda)."""
        from scipy.ndimage import binary_dilation, binary_fill_holes, label

        m = binary_fill_holes(marcado) & alfa
        perto = binary_dilation(m, iterations=2)
        m |= perto & alfa
        sobra = alfa & ~m
        partes, n = label(sobra)
        if n:
            tamanhos = np.bincount(partes.ravel())
            encostam = np.unique(partes[binary_dilation(m, iterations=3) & sobra])
            limite = max(m.sum() * 0.03, 60)
            for i in encostam:
                if i and tamanhos[i] <= limite:
                    m |= partes == i
        return Image.fromarray((m * 255).astype(np.uint8))

    def sair_isolar(self):
        iso = self.isolar
        self.isolar = None
        self.camadas = None
        if self.painel_isolar is not None:
            self.painel_isolar.destroy()
            self.painel_isolar = None
        self.cursor_atual = ""
        self.tela.configure(cursor="")
        self.selecionado = iso.get("ultima_peca") or iso["elemento"]
        self._atualizar_controles()
        self.desenhar()
        self.desenhar_faixa()
        self.avisar("Agora é só arrastar as peças." if iso["pecas"] else "")

    def _criar_painel_isolar(self):
        painel = tk.Frame(self.tela, bg=tema.CARD, padx=10, pady=8, highlightthickness=1, highlightbackground=tema.BORDA)
        tk.Label(
            painel, bg=tema.CARD, fg=TEXTO, font=("Segoe UI", 9), justify="left",
            text="Clique: marca   •   Botão direito: desmarca   •   Ctrl+Z: volta\nArrastar: contorna à mão   •   Shift + arrastar: apaga à mão   •   Enter: recorta   •   Esc: sai",
        ).pack(side="left", padx=(0, 14))
        self.botao_jeito = self._botao(painel, "Marcar com a IA" if self.isolar["por_cor"] else "Marcar pela cor", self.trocar_jeito_isolar, PAINEL)
        self.botao_jeito.pack(side="left", padx=(0, 6))
        self._botao(painel, "Recortar (Enter)", self.confirmar_isolar, DESTAQUE).pack(side="left", padx=(0, 6))
        # Sem botão de sair: Esc sai sem recortar
        # Sem "Soltar item": o item sai sozinho assim que fica marcado (errou? Ctrl+Z)
        painel.place(relx=0.5, y=6, anchor="n")
        self.painel_isolar = painel

    def _pintar_isolar(self):
        """Apaga o que não está marcado e contorna o que está, para ver o que vai sair."""
        iso = self.isolar
        if iso is None:
            return
        if self.camadas is None:
            self._entrar_camadas()
        el = iso["elemento"]
        prova, escala = self._prova()
        mascara = self._iso_mascara_final().resize(prova.size, Image.Resampling.BILINEAR)
        alfa = prova.getchannel("A")
        tem_marca = mascara.getbbox() is not None
        nivel = ImageChops.lighter(mascara, Image.new("L", prova.size, 95 if tem_marca else 255))
        previa = prova.copy()
        previa.putalpha(ImageChops.multiply(alfa, nivel))
        if tem_marca:
            contorno = mascara.point(lambda v: 255 if v >= 128 else 0).filter(ImageFilter.FIND_EDGES).filter(ImageFilter.MaxFilter(3))
            previa.paste((255, 62, 165, 255), mask=contorno)
        self._mostrar_selecionado(pg.rapida(previa, el["escala"] * self.fator / escala, el["angulo"]))
        t = self.tela
        t.delete("pontos")
        for acao in iso["acoes"]:
            if acao[0] in "pn":
                u, v = acao[1]
                x, y = self._para_tela(*pg.ponto_local(el, u - iso["tamanho"][0] / 2, v - iso["tamanho"][1] / 2))
                cor = "#35d07f" if acao[0] == "p" else "#ff4d5e"
                t.create_oval(x - 8, y - 8, x + 8, y + 8, fill=cor, outline="white", width=3, tags=("pontos",))

    # ------------------------------------------------------------------ Cores

    def abrir_cores(self):
        self.sair_borracha()
        self.sair_balde()
        if self.janela_cores is not None or self.isolar is not None:
            return
        if self.selecionado is None:
            self.avisar("Clique numa imagem da página para mudar as cores dela.", AMARELO)
            return
        # Prepara antes de abrir: assim o primeiro movimento dos controles já sai leve
        self._entrar_camadas()
        c = self.camadas
        c["reduzida"] = c["nitida"].reduce(2) if c["nitida"].width * c["nitida"].height > 60000 else c["nitida"]
        self.janela_cores = janela_cores.JanelaCores(
            self.raiz, self._previa_cores, self._confirmar_cores, self._cancelar_cores, self._escolher_parte_cores, self._pintar_parte_cores,
            self._voltar_pintura_cores,
        )
        # Com a janela aberta, cada clique na imagem escolhe a parte que muda
        self.tela.configure(cursor="crosshair")
        self.cursor_atual = "crosshair"
        self.avisar("Clique na parte da imagem que quer mudar (o boné, por exemplo).", DESTAQUE)

    def _clique_parte_janela(self, evento):
        el = self.selecionado
        if el is None:
            return
        u, v = pg.para_local(el, *self._para_pagina(evento.x, evento.y))
        w, h = el["imagem"].size
        if not (0 <= u < w and 0 <= v < h) or janela_cores.cores.mascara_da_parte(el["imagem"], (u / w, v / h)).max() == 0:
            self.avisar("Esse clique caiu fora da imagem ou no contorno. Clique no meio da parte.", AMARELO)
            return
        self.janela_cores.escolher_parte_clicada((u / w, v / h))
        self.avisar("Parte escolhida: mexa nas barras ou clique numa bolinha de cor.", VERDE)

    def _voltar_pintura_cores(self, desfazer):
        """Ctrl+Z (ou Ctrl+Y) na janela de cores sobre uma pintada das bolinhas: volta a imagem de antes."""
        de, para = (self.desfazer_lista, self.refazer_lista) if desfazer else (self.refazer_lista, self.desfazer_lista)
        if not de:
            return
        para.append(self._foto())
        self._restaurar(de.pop())
        # A imagem mudou por baixo da janela: a prévia volta a partir dela
        self.camadas = None
        self._previa_cores(self.previa)
        self.avisar("Desfeito." if desfazer else "Refeito.")

    def _pintar_parte_cores(self, ajuste, parte):
        """Bolinha da janela de cores + clique numa parte: muda na hora e a janela continua aberta para a próxima."""
        el = self.selecionado
        if el is None:
            return False
        if ajuste in janela_cores.EFEITOS:
            import cristal
            import efeitos

            w, h = el["imagem"].size
            ponto = (parte[0] * w, parte[1] * h)
            self.avisar("Aplicando o efeito…")
            self.raiz.update_idletasks()
            fator_hd = 1.0
            if ajuste == janela_cores.BRILHO:
                base = el["imagem"]
                if max(base.size) < 900:
                    # Imagem pequena: primeiro em HD (contorno liso), para o brilho sair com boa qualidade
                    import hd

                    self.avisar("Deixando em HD e aplicando o brilho…")
                    self.raiz.update_idletasks()
                    maior, _ = hd.melhorar(base, None)
                    if maior is not None:
                        fator_hd = maior.width / base.width
                        base = maior
                nova = efeitos.brilho(base, ponto[0] * fator_hd, ponto[1] * fator_hd)
            else:
                nova = cristal.cristalizar_imagem(
                    el["imagem"], semente=int(time.time()) % 1000, ponto=ponto, pela_parte=True, na_cor_dele=ajuste == janela_cores.CRISTAL_COR,
                )
            if nova is None:
                self.avisar("Não achei a parte aí. Clique no meio dela, fora do contorno.", AMARELO)
                return False
            self._guardar()
            el.update(recorte=nova, cheio=None, origem=None, preciso=True, interior=False, ajustes=[], imagem=nova, _cache=None)
            el["escala"] /= fator_hd   # maior em HD, mesmo tamanho na página
        else:
            self._guardar()
            el["ajustes"] = el["ajustes"] + [ajuste]
            pg.montar(el, preencher_interior)
        self.pagina["mini"] = None
        # As camadas da prévia eram da imagem de antes: refaz e mostra de novo com o que estiver na janela
        self.camadas = None
        self._previa_cores(self.previa)
        self.desenhar_faixa()
        self.avisar("Pintado! Escolha outra bolinha e clique em outra parte. Ctrl+Z desfaz.", VERDE)
        return True

    def _escolher_parte_cores(self, devolver):
        """A janela de cores espera um clique na imagem: a parte clicada (o boné, por exemplo) é a que muda."""
        self.escolhendo_parte = devolver
        self.cursor_atual = "crosshair"
        self.tela.configure(cursor="crosshair")
        self.raiz.focus_force()
        self.avisar("Clique na parte da imagem que você quer pintar (Esc desiste).", DESTAQUE)

    def _clique_parte(self, evento):
        devolver, self.escolhendo_parte = self.escolhendo_parte, None
        el = self.selecionado
        u, v = pg.para_local(el, *self._para_pagina(evento.x, evento.y))
        w, h = el["imagem"].size
        if not (0 <= u < w and 0 <= v < h) or janela_cores.cores.mascara_da_parte(el["imagem"], (u / w, v / h)).max() == 0:
            self.avisar("Esse clique caiu fora da imagem ou no contorno. Clique na bolinha de novo e depois no meio da parte.", AMARELO)
            devolver(None)
            return
        self.avisar("Pronto: só essa parte muda de cor.", VERDE)
        devolver((u / w, v / h))

    def _mascaras_da_parte(self, parte):
        """A parte na mesma escala e giro da imagem na tela, nítida e reduzida; guardada enquanto a parte for a mesma."""
        c, el = self.camadas, self.selecionado
        chave = (tuple(parte), id(el["imagem"]))
        if c.get("chave_parte") != chave:
            m = janela_cores.cores.mascara_da_parte(el["imagem"], parte)
            camada = Image.new("RGBA", el["imagem"].size, (255, 255, 255, 0))
            camada.putalpha(Image.fromarray((m * 255).astype(np.uint8)))
            nitida = pg.transformada(camada, el["escala"] * self.fator, el["angulo"]).getchannel("A")
            if nitida.size != c["nitida"].size:
                nitida = nitida.resize(c["nitida"].size, Image.Resampling.BILINEAR)
            reduzida = nitida.resize(c["reduzida"].size, Image.Resampling.BILINEAR) if c["reduzida"].size != nitida.size else nitida
            c["chave_parte"] = chave
            c["mascaras_parte"] = (np.array(nitida, np.float32) / 255.0, np.array(reduzida, np.float32) / 255.0)
        return c["mascaras_parte"]

    def _previa_cores(self, ajuste):
        """Enquanto arrasta, calcula numa versão menor; parou, mostra a nítida."""
        self.previa = ajuste
        if self.camadas is None:
            self._entrar_camadas()
            self.camadas["reduzida"] = self.camadas["nitida"].reduce(2) if self.camadas["nitida"].width * self.camadas["nitida"].height > 60000 else self.camadas["nitida"]
        c = self.camadas
        if self.espera_nitida is not None:
            self.raiz.after_cancel(self.espera_nitida)
            self.espera_nitida = None
        if ajuste is None:
            self._mostrar_selecionado(c["nitida"])
            return
        mascara = self._mascaras_da_parte(ajuste["parte"])[1] if ajuste.get("parte") else None
        leve = janela_cores.cores.aplicar_imagem(c["reduzida"], ajuste, mascara)
        if leve.size != c["nitida"].size:
            leve = leve.resize(c["nitida"].size, Image.Resampling.BILINEAR)
            self.espera_nitida = self.raiz.after(90, self._previa_nitida)
        self._mostrar_selecionado(leve)

    def _previa_nitida(self):
        self.espera_nitida = None
        if self.camadas is not None and self.previa is not None:
            mascara = self._mascaras_da_parte(self.previa["parte"])[0] if self.previa.get("parte") else None
            self._mostrar_selecionado(janela_cores.cores.aplicar_imagem(self.camadas["nitida"], self.previa, mascara))

    def _sair_da_previa(self):
        if self.espera_nitida is not None:
            self.raiz.after_cancel(self.espera_nitida)
            self.espera_nitida = None
        self.escolhendo_parte = None
        self.janela_cores = None
        self.tela.configure(cursor="")
        self.cursor_atual = ""
        self.previa = None
        self.camadas = None
        # Fechada a janela de cores, o teclado volta para o app e não para o programa de trás
        self.raiz.focus_force()
        self.tela.focus_set()

    def _confirmar_cores(self, ajuste):
        self._sair_da_previa()
        if not janela_cores.cores.ajuste_e_neutro(ajuste):
            self._guardar()
            self.selecionado["ajustes"] = self.selecionado["ajustes"] + [ajuste]
            pg.montar(self.selecionado, preencher_interior)
        self._mudou_imagem()
        self.copiar()

    def _cancelar_cores(self):
        self._sair_da_previa()
        self.desenhar()

    # ------------------------------------------------------------------ Copiar e salvar

    def copiar(self, aviso="Copiado! Já pode colar."):
        if self.janela_cores is not None:
            return
        if self.selecionado is None and not self.pagina["elementos"]:
            return
        erro = "Não consegui copiar. Tente de novo."
        if self.selecionado is not None and self.selecionado.get("texto"):
            # Caixa de texto: Ctrl+V cola outra caixa igual (e o texto puro vai junto para outros apps)
            self.copia_texto = pg.copiar_elemento(self.selecionado)
            self.raiz.clipboard_clear()
            self.raiz.clipboard_append(self.selecionado["texto"].get("texto", ""))
            self.avisar("Texto copiado! Ctrl+V cola outra caixa igual.", VERDE)
            return
        if self.selecionado is not None:
            foto = dict(self.selecionado)
            self.ultima_copia = foto.get("origem")
            self._em_segundo_plano(lambda: copiar_imagem(pg.exportar_elemento(foto)), (aviso, VERDE), erro)
        else:
            self.ultima_copia = None
            foto = pg.so_elementos(self.pagina)
            largura, altura = self.largura_pagina, self.altura_pagina
            self._em_segundo_plano(
                lambda: copiar_imagem(pg.exportar_pagina(foto, largura, altura)), (f"Página {self.atual + 1} copiada! Já pode colar.", VERDE), erro,
            )

    def salvar(self, tipo=None, so_imagem=None):
        """`tipo` "png"/"pdf" já abre no formato certo; `so_imagem` False salva a página mesmo com algo selecionado."""
        if self.janela_cores is not None or not any(p["elementos"] or p.get("fundo") for p in self.paginas):
            return
        png, pdf = ("Imagem PNG", "*.png"), ("PDF com todas as páginas" if len(self.paginas) > 1 else "PDF", "*.pdf")
        if tipo is None:
            tipo = "pdf" if len(self.paginas) > 1 else "png"
        caminho = filedialog.asksaveasfilename(
            parent=self.raiz, defaultextension="." + tipo, filetypes=[pdf, png] if tipo == "pdf" else [png, pdf], initialfile="minha-arte",
        )
        if caminho:
            self.salvar_em(caminho, so_imagem)

    def salvar_em(self, caminho, so_imagem=None):
        erro = "Não consegui salvar. Confira se o arquivo não está aberto em outro programa."
        largura, altura = self.largura_pagina, self.altura_pagina
        if so_imagem is None:
            so_imagem = self.selecionado is not None
        self.avisar("Salvando…")
        if caminho.lower().endswith(".pdf"):
            fotos = [pg.so_elementos(p) for p in self.paginas]

            def salvar_pdf():
                folhas = [pg.exportar_pagina(f, largura, altura, aceita_transparente=False) for f in fotos]
                folhas[0].save(caminho, "PDF", save_all=True, append_images=folhas[1:], resolution=150.0)

            self.alterado = False
            self._em_segundo_plano(salvar_pdf, (f"{len(fotos)} página(s) salvas em {caminho}", VERDE), erro)
        elif so_imagem and self.selecionado is not None:
            foto = dict(self.selecionado)
            self._em_segundo_plano(lambda: pg.exportar_elemento(foto).save(caminho, "PNG"), (f"Imagem salva, com fundo transparente, em {caminho}", VERDE), erro)
        else:
            foto = pg.so_elementos(self.pagina)
            if len(self.paginas) == 1:
                self.alterado = False
            jeito = ", com fundo transparente," if pg.transparente(self.pagina) else ""
            self._em_segundo_plano(lambda: pg.exportar_pagina(foto, largura, altura).save(caminho, "PNG"), (f"Página {self.atual + 1} salva{jeito} em {caminho}", VERDE), erro)

    # ------------------------------------------------------------------ Fundo da página

    def trocar_fundo(self, fundo, todas=False):
        if self.janela_cores is not None:
            return
        paginas = self.paginas if todas else [self.pagina]
        if all(p.get("fundo") is fundo or p.get("fundo") == fundo for p in paginas):
            return
        self._guardar()
        for pagina in paginas:
            pagina["fundo"] = fundo
            pagina["mini"] = None
        self.desenhar()
        self.desenhar_faixa()
        nome = "transparente" if fundo == pg.TRANSPARENTE else "trocado"
        self.avisar(f"Fundo {nome} {'em todas as páginas' if todas else f'na página {self.atual + 1}'}. Ctrl+Z desfaz.", VERDE)

    def escolher_cor_fundo(self):
        atual = self.pagina.get("fundo")
        inicial = atual if isinstance(atual, str) and atual.startswith("#") else "#ffffff"
        escolhida = colorchooser.askcolor(color=inicial, parent=self.raiz, title="Cor do fundo")[1]
        if escolhida:
            self.trocar_fundo(escolhida.lower())

    def imagem_de_fundo(self):
        caminho = filedialog.askopenfilename(
            parent=self.raiz, title="Imagem para o fundo", filetypes=[("Imagens", "*.png *.jpg *.jpeg *.webp *.bmp *.gif"), ("Todos os arquivos", "*.*")],
        )
        if not caminho:
            return
        try:
            with Image.open(caminho) as aberta:
                imagem = aberta.convert("RGB")
        except Exception:
            logging.exception("Não consegui abrir o fundo %s", caminho)
            self.avisar("Não consegui abrir essa imagem.", VERMELHO)
            return
        self.trocar_fundo(imagem)

    def selecionada_vira_fundo(self):
        """A imagem selecionada sai da página e passa a cobrir o fundo."""
        el = self.selecionado
        if el is None or self.janela_cores is not None:
            return
        fundo = Image.new("RGB", el["imagem"].size, "white")
        fundo.paste(el["imagem"], mask=el["imagem"].getchannel("A"))
        self.trocar_fundo(fundo)
        self.pagina["elementos"] = [e for e in self.pagina["elementos"] if e is not el]
        self.selecionado = None
        self._atualizar_controles()
        self.desenhar()
        self.desenhar_faixa()

    def desenhar_bolinhas(self):
        """Uma bolinha por cor, mais transparente e outra cor; a do fundo atual ganha um anel."""
        t = self.bolinhas
        t.delete("all")
        atual = self.pagina.get("fundo")
        t.create_text(0, 17, text="Fundo", anchor="w", fill=APAGADO, font=("Segoe UI", 10))
        x, raio = 62, 11
        self._imgs_bolinhas = []

        def bolinha_hd(cor, anel, tipo=None, mais_escuro=False):
            # Desenhada 4x maior e reduzida: borda lisa (o Tk desenha círculos serrilhados)
            k, lado = 4, 2 * raio + 10
            im = Image.new("RGBA", (lado * k, lado * k), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            c = lado * k / 2
            if anel:
                d.ellipse((c - (raio + 4) * k, c - (raio + 4) * k, c + (raio + 4) * k, c + (raio + 4) * k), outline=DESTAQUE, width=2 * k)
            caixa = (c - raio * k, c - raio * k, c + raio * k, c + raio * k)
            d.ellipse(caixa, fill=cor, outline="#5a5a64", width=k)
            if tipo == "xadrez":
                q = Image.new("RGBA", im.size, (0, 0, 0, 0))
                dq = ImageDraw.Draw(q)
                s = raio * 0.7 * k
                dq.rectangle((c - s, c - s, c, c), fill="#b4b4b4")
                dq.rectangle((c, c, c + s, c + s), fill="#b4b4b4")
                msk = Image.new("L", im.size, 0)
                ImageDraw.Draw(msk).ellipse((caixa[0] + k, caixa[1] + k, caixa[2] - k, caixa[3] - k), fill=255)
                im.paste(q, (0, 0), ImageChops.multiply(q.getchannel("A"), msk))
            elif tipo == "mais":
                w = 1.5 * k
                cor_m = "#111111" if mais_escuro else "#ffffff"
                d.rectangle((c - 5 * k, c - w, c + 5 * k, c + w), fill=cor_m)
                d.rectangle((c - w, c - 5 * k, c + w, c + 5 * k), fill=cor_m)
            elif tipo == "imagem":
                pts = [(-6, 5), (-1, -4), (2, 1), (4, -2), (7, 5)]
                d.polygon([(c + px * k, c + py * k) for px, py in pts], fill=APAGADO)
            elif tipo == "gotas":
                # O mesmo conta-gotas da barra de cima, pequeno, dentro da bolinha
                gota = icones.desenhar("gotas", round(13 * k), APAGADO)
                im.alpha_composite(gota, (round(c - gota.width / 2), round(c - gota.height / 2)))
            foto = ImageTk.PhotoImage(im.resize((lado, lado), Image.LANCZOS))
            self._imgs_bolinhas.append(foto)
            return foto

        opcoes = [(nome, None if cor == "#ffffff" else cor) for nome, cor in pg.CORES_FUNDO]
        opcoes += [("Transparente", pg.TRANSPARENTE), ("Outra cor…", "outra"), ("Imagem do computador…", "imagem"), ("Conta-gotas", "gotas")]
        personalizada = isinstance(atual, str) and atual != pg.TRANSPARENTE and atual not in dict(pg.CORES_FUNDO).values()
        for nome, valor in opcoes:
            marca = f"bolinha{x}"
            escolhida = (valor == atual and valor not in ("outra", "imagem", "gotas")) or (valor == "outra" and personalizada) or (valor == "imagem" and isinstance(atual, Image.Image))
            if valor == "gotas":
                foto = bolinha_hd(PAINEL, self.pegando_cor and self.cor_para_fundo, "gotas")
            elif valor == pg.TRANSPARENTE:
                foto = bolinha_hd("#ececec", escolhida, "xadrez")
            elif valor == "outra":
                foto = bolinha_hd(atual if personalizada else PAINEL, escolhida, "mais", personalizada)
            elif valor == "imagem":
                foto = bolinha_hd(PAINEL, escolhida, "imagem")
            else:
                foto = bolinha_hd(valor or "#ffffff", escolhida)
            t.create_image(x, 17, image=foto, tags=marca)
            acao = {"outra": self.escolher_cor_fundo, "imagem": self.imagem_de_fundo, "gotas": self.entrar_conta_gotas_fundo}.get(valor, lambda v=valor: self.trocar_fundo(v))
            t.tag_bind(marca, "<Button-1>", lambda _e, a=acao: a())
            t.tag_bind(marca, "<Enter>", lambda _e: t.configure(cursor="hand2"))
            t.tag_bind(marca, "<Leave>", lambda _e: t.configure(cursor=""))
            x += 2 * raio + 10

    def _menu_fundo(self, menu, estilo):
        sub = tk.Menu(menu, **estilo)
        atual = self.pagina.get("fundo")
        for nome, cor in pg.CORES_FUNDO:
            marca = "●  " if (atual or "#ffffff") == cor else "    "
            sub.add_command(label=marca + nome, command=lambda c=cor: self.trocar_fundo(None if c == "#ffffff" else c))
        sub.add_command(label="    Outra cor…", command=self.escolher_cor_fundo)
        sub.add_separator()
        sub.add_command(label=("●  " if atual == pg.TRANSPARENTE else "    ") + "Transparente (sem fundo)", command=lambda: self.trocar_fundo(pg.TRANSPARENTE))
        sub.add_command(label="    Imagem do computador…", command=self.imagem_de_fundo)
        sub.add_command(label="    Pegar a cor com o conta-gotas", command=self.entrar_conta_gotas_fundo)
        if self.selecionado is not None:
            sub.add_command(label="    Usar a imagem selecionada como fundo", command=self.selecionada_vira_fundo)
        if len(self.paginas) > 1:
            sub.add_separator()
            sub.add_command(label="    Usar este fundo em todas as páginas", command=lambda: self.trocar_fundo(self.pagina.get("fundo"), todas=True))
        menu.add_cascade(label="Fundo da página", menu=sub)

    def _menu_salvar(self, menu, estilo):
        sub = tk.Menu(menu, **estilo)
        if self.selecionado is not None:
            sub.add_command(label="Só esta imagem, em PNG sem fundo…", command=lambda: self.salvar("png", True))
        sub.add_command(label="A página em PNG…", command=lambda: self.salvar("png", False))
        sub.add_command(label="Todas as páginas em PDF…" if len(self.paginas) > 1 else "A página em PDF…", command=lambda: self.salvar("pdf", False))
        menu.add_cascade(label="Salvar como", menu=sub)

    def sair(self):
        if self.janela_cores is not None:
            return
        if self.isolar is not None:
            self.sair_isolar()
        self.sair_borracha()
        # Tudo fica guardado: da próxima vez, o app volta aqui
        self._gravar_agora()
        self.tarefas.join()
        self.saindo = True
        if self.ia_processo is not None:
            self.ia_processo.terminate()
        self.raiz.destroy()

    # ------------------------------------------------------------------ Tela

    def pedir_desenho(self):
        if self.espera_desenho is None:
            self.espera_desenho = self.raiz.after(10, self.desenhar)

    def desenhar(self):
        """Monta a página inteira, com a melhor qualidade."""
        if self.espera_desenho is not None:
            self.raiz.after_cancel(self.espera_desenho)
            self.espera_desenho = None
        self.camadas = None
        self.tela.delete("all")
        self.desenhar_bolinhas()
        largura, altura = self.tela.winfo_width(), self.tela.winfo_height()
        if largura < 40 or altura < 40:
            return
        if self.tela_inteira:
            self._seguir_a_janela(largura, altura)
        margem = 0 if self.tela_inteira else 48
        self.fator = min((largura - margem) / self.largura_pagina, (altura - margem) / self.altura_pagina)
        previa = (self.selecionado, self.previa) if self.previa is not None and self.selecionado is not None else None
        pagina = self.pagina
        if self.edicao_texto is not None:
            # O texto em edição aparece pela prévia ao vivo do editor, não duas vezes
            em_edicao = self.edicao_texto.elemento
            pagina = dict(pagina, elementos=[e for e in pagina["elementos"] if e is not em_edicao])
        imagem = pg.desenhar_pagina(pagina, self.largura_pagina, self.altura_pagina, self.fator, previa)
        self.ox, self.oy = round((largura - imagem.width) / 2), round((altura - imagem.height) / 2)
        self.foto = ImageTk.PhotoImage(imagem)
        self.tela.create_image(self.ox, self.oy, image=self.foto, anchor="nw")
        cx, cy = largura / 2, altura / 2
        # Página vazia fica limpa; só avisa enquanto o fundo de uma imagem colada está sendo removido
        if not self.pagina["elementos"] and self.ocupado:
            # Em fundo escuro o texto fica claro, para continuar legível
            r, g, b = imagem.getpixel((imagem.width // 2, imagem.height // 2))[:3]
            escuro = 0.299 * r + 0.587 * g + 0.114 * b < 128
            self.tela.create_text(cx, cy - 14, text="Removendo o fundo…", fill="#ececf0" if escuro else "#2a2a30", font=("Segoe UI Semibold", 24))
            self.tela.create_text(cx, cy + 24, text="pode continuar mexendo no app", fill="#a4a4ae" if escuro else "#6c6c76", font=("Segoe UI", 11))
        elif not self.pagina["elementos"] and self.pagina.get("fundo") is None:
            # Tela de boas-vindas: diz o que fazer sem atrapalhar
            r, g, b = imagem.getpixel((imagem.width // 2, imagem.height // 2))[:3]
            escuro = 0.299 * r + 0.587 * g + 0.114 * b < 128
            frente = "#ececf0" if escuro else "#3a3a44"
            fraco = "#a4a4ae" if escuro else "#8a8a95"
            self.tela.create_text(cx, cy - 44, text="✦", fill=DESTAQUE, font=("Segoe UI", 26))
            self.tela.create_text(cx, cy - 4, text="Copie uma imagem e cole aqui", fill=frente, font=("Segoe UI Semibold", 17))
            self.tela.create_text(cx, cy + 26, text="Ctrl+V  ·  botão direito → Colar  ·  Print Screen recorta a tela", fill=fraco, font=("Segoe UI", 10))
        if self.isolar is not None:
            self._pintar_isolar()
        elif self.selecionado is not None:
            self._desenhar_selecao()
        if self.edicao_texto is not None:
            self.edicao_texto.recriar_itens()
        self._atualizar_barra_texto()

    def _entrar_camadas(self):
        """Guarda o que fica embaixo e em cima: mexer numa imagem não remonta as outras."""
        el = self.selecionado
        lista = self.pagina["elementos"]
        i = next(n for n, e in enumerate(lista) if e is el)
        fundo = pg.desenhar_pagina(pg.so_elementos(self.pagina, lista[:i]), self.largura_pagina, self.altura_pagina, self.fator)
        cima = pg.desenhar_camada(lista[i + 1:], self.largura_pagina, self.altura_pagina, self.fator) if lista[i + 1:] else None
        nitida = pg._desenhada(el, self.fator)
        t = self.tela
        t.delete("all")
        # A imagem em movimento vira parte do quadro; o Tk só recebe pixels prontos, bem mais rápido
        self.camadas = {"fundo": fundo, "cima": cima, "nitida": nitida, "prova": None, "escala_prova": None, "reduzida": None}
        self.foto = ImageTk.PhotoImage(fundo)
        t.create_image(self.ox, self.oy, image=self.foto, anchor="nw")
        self._mostrar_selecionado(nitida)
        if self.isolar is None:
            self._desenhar_selecao()

    def _prova(self):
        """A imagem no tamanho da tela e sem giro, de onde saem os quadros leves."""
        c, el = self.camadas, self.selecionado
        if c["prova"] is None:
            c["escala_prova"] = el["escala"] * self.fator
            tamanho = (max(round(el["imagem"].width * c["escala_prova"]), 1), max(round(el["imagem"].height * c["escala_prova"]), 1))
            c["prova"] = el["imagem"] if tamanho == el["imagem"].size else el["imagem"].resize(tamanho, Image.Resampling.BILINEAR, reducing_gap=1.5)
        return c["prova"], c["escala_prova"]

    def _mostrar_selecionado(self, imagem):
        c, el = self.camadas, self.selecionado
        quadro = c["fundo"].copy()
        cx, cy = el["x"] * self.fator, el["y"] * self.fator
        quadro.paste(imagem, (round(cx - imagem.width / 2), round(cy - imagem.height / 2)), imagem)
        if c["cima"] is not None:
            quadro.paste(c["cima"], (0, 0), c["cima"])
        self.foto.paste(quadro)

    def _desenhar_selecao(self):
        t = self.tela
        t.delete("selecao")
        marca = ("selecao",)
        cantos, baixo, giro = self._pontos_de_controle()
        t.create_polygon(*[v for c in cantos for v in c], outline=DESTAQUE, fill="", width=2, tags=marca)
        t.create_line(*baixo, *giro, fill=DESTAQUE, width=1, tags=marca)
        for x, y in cantos:
            t.create_oval(x - 6, y - 6, x + 6, y + 6, fill="white", outline=DESTAQUE, width=2, tags=marca)
        for i in range(4):
            a, b = cantos[i], cantos[(i + 1) % 4]
            x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            t.create_rectangle(x - 5, y - 5, x + 5, y + 5, fill="white", outline=DESTAQUE, width=2, tags=marca)
        x, y = giro
        t.create_oval(x - 11, y - 11, x + 11, y + 11, fill="white", outline=DESTAQUE, width=2, tags=marca)
        t.create_arc(x - 5.5, y - 5.5, x + 5.5, y + 5.5, start=60, extent=280, style="arc", outline="#2a2a30", width=2, tags=marca)
        t.create_polygon(x + 2, y - 8, x + 7, y - 5, x + 2.5, y - 2, fill="#2a2a30", outline="", tags=marca)


def main():
    multiprocessing.freeze_support()
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    # Agrupa a janela com o atalho fixado na barra, em vez de aparecer como Python
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Kauan.RemoverFundoCores")
    # Um app só: dois abertos no mesmo projeto apagavam as imagens um do outro ao salvar.
    # Se já tem um aberto, traz ele para a frente e este nem abre.
    global _trava_unica
    _trava_unica = ctypes.windll.kernel32.CreateMutexW(None, False, "Kauan.RemoverFundoCores.UmSo")
    if ctypes.windll.kernel32.GetLastError() == 183:
        achadas = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def olhar(hwnd, _):
            titulo = ctypes.create_unicode_buffer(256)
            ctypes.windll.user32.GetWindowTextW(hwnd, titulo, 256)
            if titulo.value.endswith(("Photoshop", "Remover Fundo e Cores")) and ctypes.windll.user32.IsWindowVisible(hwnd):
                achadas.append(hwnd)
            return True

        ctypes.windll.user32.EnumWindows(olhar, None)
        for hwnd in achadas[:1]:
            ctypes.windll.user32.ShowWindow(ctypes.c_void_p(hwnd), 9)  # volta se estava minimizado
            ctypes.windll.user32.SetForegroundWindow(ctypes.c_void_p(hwnd))
        return 0
    raiz = tk.Tk()
    raiz.iconbitmap(default=str(PASTA / "icone.ico"))
    App(raiz)
    raiz.mainloop()


if __name__ == "__main__":
    sys.exit(main())
