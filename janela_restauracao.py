"""Janela "Restaurar Fotografia": modo, intensidade, rostos, resolução e tom; prévia antes/depois e zoom 100%.

A restauração roda em segundo plano; nada muda na imagem do app até apertar Aplicar (e Ctrl+Z desfaz).
"""
import queue
import threading
import tkinter as tk
from tkinter import filedialog

from PIL import Image, ImageTk

import tema

FUNDO, PAINEL, TEXTO, APAGADO, DESTAQUE = tema.FUNDO, tema.PAINEL, tema.TEXTO, tema.APAGADO, tema.DESTAQUE
LADO_PREVIA = 520


class JanelaRestauracao(tk.Toplevel):
    def __init__(self, raiz, imagem, ao_aplicar):
        super().__init__(raiz)
        self.title("Restaurar Fotografia")
        self.configure(bg=FUNDO)
        self.resizable(False, False)
        self.transient(raiz)
        self.original, self.ao_aplicar = imagem, ao_aplicar
        self.resultado = None
        self.relatorio = None
        self.mostrando = "depois"
        self.zoom100 = False
        self.trabalhando = False
        self.modo = tk.StringVar(value="fiel")
        self.intensidade = tk.DoubleVar(value=100)
        self.com_rostos = tk.BooleanVar(value=False)
        self.forca_rostos = tk.DoubleVar(value=60)
        self.ampliar = tk.StringVar(value="1")
        self.tom = tk.StringVar(value="sepia")
        estilo = dict(bg=FUNDO, fg=TEXTO, selectcolor=tema.CARD, activebackground=FUNDO, activeforeground=TEXTO,
                      font=("Segoe UI", 10), anchor="w", highlightthickness=0, bd=0, cursor="hand2")

        lado = tk.Frame(self, bg=FUNDO, padx=14, pady=12)
        lado.pack(side="left", fill="y")
        tk.Label(lado, text="Modo", bg=FUNDO, fg=APAGADO, font=("Segoe UI Semibold", 10)).pack(anchor="w")
        for valor, texto in (("fiel", "Fiel (preserva ao máximo)"), ("equilibrada", "Equilibrada (+ resolução 2x)"), ("intensa", "Intensa (mais forte)")):
            tk.Radiobutton(lado, text=texto, value=valor, variable=self.modo, command=self._mudou_modo, **estilo).pack(anchor="w", fill="x")
        tk.Label(lado, text="Intensidade", bg=FUNDO, fg=APAGADO, font=("Segoe UI Semibold", 10)).pack(anchor="w", pady=(10, 0))
        tk.Scale(lado, from_=30, to=150, orient="horizontal", variable=self.intensidade, length=220, bg=FUNDO, fg=TEXTO,
                 troughcolor=tema.BORDA, highlightthickness=0, bd=0, activebackground=DESTAQUE, sliderrelief="flat").pack(anchor="w")
        tk.Checkbutton(lado, text="Restaurar rostos (GFPGAN)", variable=self.com_rostos, **estilo).pack(anchor="w", fill="x", pady=(8, 0))
        tk.Scale(lado, from_=10, to=100, orient="horizontal", variable=self.forca_rostos, length=220, bg=FUNDO, fg=TEXTO,
                 troughcolor=tema.BORDA, highlightthickness=0, bd=0, activebackground=DESTAQUE, sliderrelief="flat", label="força nos rostos").pack(anchor="w")
        tk.Label(lado, text="Resolução", bg=FUNDO, fg=APAGADO, font=("Segoe UI Semibold", 10)).pack(anchor="w", pady=(8, 0))
        linha = tk.Frame(lado, bg=FUNDO)
        linha.pack(anchor="w")
        for valor, texto in (("1", "Original"), ("2", "2x"), ("4", "4x")):
            tk.Radiobutton(linha, text=texto, value=valor, variable=self.ampliar, **estilo).pack(side="left", padx=(0, 8))
        tk.Label(lado, text="Foto preto e branco", bg=FUNDO, fg=APAGADO, font=("Segoe UI Semibold", 10)).pack(anchor="w", pady=(8, 0))
        linha = tk.Frame(lado, bg=FUNDO)
        linha.pack(anchor="w")
        for valor, texto in (("sepia", "Sépia"), ("neutro", "P&B neutro"), ("original", "Tom original")):
            tk.Radiobutton(linha, text=texto, value=valor, variable=self.tom, **estilo).pack(side="left", padx=(0, 8))

        botoes = tk.Frame(lado, bg=FUNDO)
        botoes.pack(anchor="w", fill="x", pady=(14, 0))
        self.botao_previa = self._botao(botoes, "Restaurar (prévia)", self.previa, DESTAQUE)
        self.botao_previa.pack(fill="x")
        self.botao_aplicar = self._botao(botoes, "Aplicar na imagem", self.aplicar, PAINEL)
        self.botao_aplicar.pack(fill="x", pady=(6, 0))
        self.botao_salvar = self._botao(botoes, "Salvar cópia restaurada…", self.salvar, PAINEL)
        self.botao_salvar.pack(fill="x", pady=(6, 0))
        self.status = tk.Label(lado, text="Escolha o modo e clique em Restaurar.", bg=FUNDO, fg=APAGADO, font=("Segoe UI", 9),
                               wraplength=230, justify="left")
        self.status.pack(anchor="w", pady=(10, 0))

        direita = tk.Frame(self, bg=FUNDO, padx=10, pady=12)
        direita.pack(side="left")
        topo = tk.Frame(direita, bg=FUNDO)
        topo.pack(fill="x")
        self.botao_comparar = self._botao(topo, "Ver antes", self.trocar_antes_depois, PAINEL)
        self.botao_comparar.pack(side="left")
        self.botao_zoom = self._botao(topo, "Zoom 100%", self.trocar_zoom, PAINEL)
        self.botao_zoom.pack(side="left", padx=(6, 0))
        self.tela = tk.Canvas(direita, width=LADO_PREVIA, height=LADO_PREVIA, bg=PAINEL, highlightthickness=0, cursor="fleur")
        self.tela.pack(pady=(8, 0))
        self.tela.bind("<B1-Motion>", self._arrastar)
        self.tela.bind("<ButtonPress-1>", lambda e: setattr(self, "_pego", (e.x, e.y)))
        self.centro = (0.5, 0.35)
        self._atualizar_botoes()
        self.desenhar()

    def _botao(self, pai, texto, acao, cor):
        if cor == PAINEL:
            cor = tema.CARD
        return tema.botao(pai, texto, acao, cor)

    def _mudou_modo(self):
        # Os padrões de cada modo: rostos só no intenso, 2x no equilibrado e no intenso
        modo = self.modo.get()
        self.com_rostos.set(modo == "intensa")
        self.ampliar.set("1" if modo == "fiel" else "2")

    def _atualizar_botoes(self):
        pronto = self.resultado is not None and not self.trabalhando
        for b in (self.botao_aplicar, self.botao_salvar, self.botao_comparar):
            b.configure(state="normal" if pronto else "disabled")
        self.botao_previa.configure(state="disabled" if self.trabalhando else "normal")

    # ------------------------------------------------------------------ Restaurar em segundo plano

    def previa(self):
        from restauracao import pipeline

        self.trabalhando = True
        self._atualizar_botoes()
        self.status.configure(text="Restaurando… 0%")
        modo, intensidade = self.modo.get(), self.intensidade.get() / 100
        rostos = self.forca_rostos.get() / 100 if self.com_rostos.get() else 0.0
        ampliar, tom = int(self.ampliar.get()), self.tom.get()
        imagem = self.original

        # O Tk só pode ser mexido pela linha principal: a restauração conversa com a janela por uma fila
        fila = queue.Queue()

        def trabalhar():
            try:
                r, rel = pipeline.restaurar(imagem, modo, intensidade, rostos, ampliar, tom, lambda f: fila.put(("progresso", f)))
                fila.put(("pronto", (r, rel)))
            except Exception as erro:
                fila.put(("erro", erro))

        def ler():
            if not self.winfo_exists():
                return
            try:
                while True:
                    tipo, dado = fila.get_nowait()
                    if tipo == "progresso":
                        self.status.configure(text=f"Restaurando… {int(dado * 100)}%")
                    elif tipo == "pronto":
                        self._pronto(*dado)
                        return
                    else:
                        self._falhou(dado)
                        return
            except queue.Empty:
                pass
            self.after(100, ler)

        threading.Thread(target=trabalhar, daemon=True).start()
        self.after(100, ler)

    def _pronto(self, resultado, relatorio):
        if not self.winfo_exists():
            return
        self.trabalhando = False
        self.resultado, self.relatorio = resultado, relatorio
        self.mostrando = "depois"
        texto = "Feito: " + ", ".join(relatorio["feito"]) + "."
        if relatorio["avisos"]:
            texto += "\n⚠ " + "\n⚠ ".join(relatorio["avisos"])
        if any(r.get("tratado") for r in relatorio["rostos"]):
            texto += "\nRostos: o detalhe fino é estimado pela IA; formato, olhos e boca são os da foto."
        self.status.configure(text=texto)
        self._atualizar_botoes()
        self.desenhar()

    def _falhou(self, erro):
        self.trabalhando = False
        self.status.configure(text=f"Não deu certo: {erro}")
        self._atualizar_botoes()

    # ------------------------------------------------------------------ Prévia

    def trocar_antes_depois(self):
        self.mostrando = "antes" if self.mostrando == "depois" else "depois"
        self.botao_comparar.configure(text="Ver depois" if self.mostrando == "antes" else "Ver antes")
        self.desenhar()

    def trocar_zoom(self):
        self.zoom100 = not self.zoom100
        self.botao_zoom.configure(text="Ver inteira" if self.zoom100 else "Zoom 100%")
        self.desenhar()

    def _arrastar(self, e):
        if not self.zoom100:
            return
        x0, y0 = self._pego
        self._pego = (e.x, e.y)
        img = self._atual()
        cx, cy = self.centro
        self.centro = (min(max(cx - (e.x - x0) / img.width, 0), 1), min(max(cy - (e.y - y0) / img.height, 0), 1))
        self.desenhar()

    def _atual(self):
        if self.mostrando == "depois" and self.resultado is not None:
            return self.resultado
        # O "antes" no mesmo tamanho do depois, para comparar no mesmo ponto
        if self.resultado is not None and self.resultado.size != self.original.size:
            return self.original.resize(self.resultado.size, Image.Resampling.LANCZOS)
        return self.original

    def desenhar(self):
        img = self._atual().convert("RGB")
        if self.zoom100:
            cx, cy = self.centro
            x = int(cx * img.width - LADO_PREVIA / 2)
            y = int(cy * img.height - LADO_PREVIA / 2)
            x, y = max(0, min(x, img.width - LADO_PREVIA)), max(0, min(y, img.height - LADO_PREVIA))
            vista = img.crop((x, y, x + LADO_PREVIA, y + LADO_PREVIA))
        else:
            vista = img.copy()
            vista.thumbnail((LADO_PREVIA, LADO_PREVIA), Image.Resampling.LANCZOS)
        self.foto = ImageTk.PhotoImage(vista)
        self.tela.delete("all")
        self.tela.create_image(LADO_PREVIA // 2, LADO_PREVIA // 2, image=self.foto)
        rotulo = "ANTES" if self.mostrando == "antes" or self.resultado is None else "DEPOIS"
        self.tela.create_text(10, 10, text=rotulo, anchor="nw", fill="#ffffff", font=("Segoe UI Semibold", 11))

    # ------------------------------------------------------------------ Aplicar e salvar

    def aplicar(self):
        if self.resultado is not None:
            self.ao_aplicar(self.resultado, self.relatorio)
            self.destroy()

    def salvar(self):
        if self.resultado is None:
            return
        # Nunca por cima do original: sugere um nome novo
        caminho = filedialog.asksaveasfilename(parent=self, defaultextension=".png", initialfile="foto-restaurada",
                                               filetypes=[("Imagem PNG", "*.png"), ("JPEG", "*.jpg")])
        if caminho:
            img = self.resultado if caminho.lower().endswith(".png") else self.resultado.convert("RGB")
            img.save(caminho, quality=95) if caminho.lower().endswith(".jpg") else img.save(caminho)
            self.status.configure(text=f"Salvo em {caminho}")
