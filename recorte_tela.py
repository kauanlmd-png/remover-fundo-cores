"""Recorte de tela igual ao do Lightshot: a tela congela escurecida, arrasta um retângulo, e o pedaço vai para o app.

- Arrastar: marca o retângulo (mostra o tamanho). Arrastar de novo refaz.
- Enter ou ✓: cola no Remover Fundo. Ctrl+C: copia. Ctrl+S: salva. Esc: cancela.

O Print Screen chega aqui por um gancho de teclado que só age com o Remover Fundo em primeiro plano;
com outro programa na frente, a tecla segue para quem a usaria (o Lightshot, por exemplo).
"""
import ctypes
import ctypes.wintypes as wt
import os
import threading
import tkinter as tk
from tkinter import filedialog

from PIL import Image, ImageEnhance, ImageGrab, ImageTk

DESTAQUE = "#7c5cff"
_u32 = ctypes.windll.user32


# ------------------------------------------------------------------ Gancho do Print Screen

class _KBD(ctypes.Structure):
    _fields_ = [("vkCode", wt.DWORD), ("scanCode", wt.DWORD), ("flags", wt.DWORD), ("time", wt.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


_GANCHO = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wt.WPARAM, wt.LPARAM)
_u32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, wt.WPARAM, wt.LPARAM]
_u32.CallNextHookEx.restype = ctypes.c_ssize_t
_u32.SetWindowsHookExW.argtypes = [ctypes.c_int, _GANCHO, ctypes.c_void_p, wt.DWORD]
_u32.SetWindowsHookExW.restype = ctypes.c_void_p
_u32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]


def _app_na_frente():
    pid = wt.DWORD()
    _u32.GetWindowThreadProcessId(_u32.GetForegroundWindow(), ctypes.byref(pid))
    return pid.value == os.getpid()


def escutar_print_screen(ao_apertar):
    """Chama `ao_apertar()` (de outra linha!) quando o Print Screen é apertado com o app na frente; a tecla não passa adiante."""

    @_GANCHO
    def gancho(codigo, msg, dados):
        if codigo == 0:
            tecla = ctypes.cast(dados, ctypes.POINTER(_KBD)).contents
            if tecla.vkCode == 0x2C and _app_na_frente():   # VK_SNAPSHOT
                if msg in (0x100, 0x104):                     # só ao descer a tecla
                    ao_apertar()
                return 1
        return _u32.CallNextHookEx(None, codigo, msg, dados)

    def rodar():
        _u32.SetWindowsHookExW(13, gancho, None, 0)          # WH_KEYBOARD_LL
        msg = wt.MSG()
        while _u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass

    escutar_print_screen._gancho = gancho                     # não pode ser recolhido pelo coletor de lixo
    threading.Thread(target=rodar, daemon=True).start()


# ------------------------------------------------------------------ A tela de recorte

class RecorteTela(tk.Toplevel):
    def __init__(self, raiz, ao_colar, ao_copiar, avisar=None):
        # Tela virtual inteira (todos os monitores), em pixels reais
        x0, y0 = _u32.GetSystemMetrics(76), _u32.GetSystemMetrics(77)
        largura, altura = _u32.GetSystemMetrics(78), _u32.GetSystemMetrics(79)
        self.foto_tela = ImageGrab.grab(bbox=(x0, y0, x0 + largura, y0 + altura), all_screens=True).convert("RGB")
        super().__init__(raiz)
        self.ao_colar, self.ao_copiar, self.avisar = ao_colar, ao_copiar, avisar
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.geometry(f"{largura}x{altura}+{x0}+{y0}")
        self.escura = ImageTk.PhotoImage(ImageEnhance.Brightness(self.foto_tela).enhance(0.45))
        self.clara = ImageTk.PhotoImage(self.foto_tela)
        self.tela = tk.Canvas(self, width=largura, height=altura, highlightthickness=0, cursor="crosshair", bg="black")
        self.tela.pack()
        self.tela.create_image(0, 0, image=self.escura, anchor="nw")
        self.inicio = None
        self.caixa = None
        self.tela.bind("<ButtonPress-1>", self._apertar)
        self.tela.bind("<B1-Motion>", self._arrastar)
        self.tela.bind("<ButtonRelease-1>", self._soltar)
        self.tela.bind("<Button-3>", lambda e: self.fechar())
        for tecla, acao in (("<Escape>", self.fechar), ("<Return>", self.colar), ("<Control-c>", self.copiar),
                            ("<Control-C>", self.copiar), ("<Control-s>", self.salvar), ("<Control-S>", self.salvar)):
            self.bind(tecla, lambda _e, a=acao: a())
        self.tela.create_text(largura // 2, 40, text="Arraste para recortar   •   Enter cola no app   •   Ctrl+C copia   •   Esc cancela",
                              fill="#ffffff", font=("Segoe UI Semibold", 12), tags=("dica",))
        # Janela que prende o mouse (Matiz/saturação): o recorte pega o mouse e devolve ao fechar
        self.grab_anterior = self.grab_current()
        self.grab_set()
        self.lift()
        self.focus_force()
        self.after(50, self.focus_force)

    # Seleção
    def _apertar(self, e):
        self.inicio = (e.x, e.y)
        self.tela.delete("dica", "barra")

    def _arrastar(self, e):
        if self.inicio is None:
            return
        x0, y0 = self.inicio
        self.caixa = (min(x0, e.x), min(y0, e.y), max(x0, e.x), max(y0, e.y))
        self._mostrar_caixa()

    def _soltar(self, e):
        self._arrastar(e)
        self.inicio = None
        if self.caixa and self.caixa[2] - self.caixa[0] > 3 and self.caixa[3] - self.caixa[1] > 3:
            # Sem barra de botões: ao soltar, o recorte já fica copiado para colar com Ctrl+V
            self.copiar()

    def _mostrar_caixa(self):
        t = self.tela
        t.delete("sel")
        x0, y0, x1, y1 = self.caixa
        # Dentro do retângulo a tela aparece clara, como no Lightshot
        self.recorte_claro = ImageTk.PhotoImage(self.foto_tela.crop(self.caixa))
        t.create_image(x0, y0, image=self.recorte_claro, anchor="nw", tags=("sel",))
        t.create_rectangle(x0, y0, x1, y1, outline=DESTAQUE, width=2, dash=(6, 3), tags=("sel",))
        t.create_text(x0, y0 - 6, text=f"{x1 - x0} × {y1 - y0}", anchor="sw", fill="#ffffff", font=("Segoe UI Semibold", 10), tags=("sel",))

    def _barra(self):
        """Botões ao lado do recorte: colar no app, copiar, salvar, cancelar."""
        t = self.tela
        t.delete("barra")
        x0, y0, x1, y1 = self.caixa
        bx = x1 + 8 if x1 + 160 < self.winfo_width() else x0 - 152
        by = max(y1 - 136, 4)
        for i, (texto, acao) in enumerate((("✓ Colar no app", self.colar), ("Copiar", self.copiar), ("Salvar…", self.salvar), ("✕ Cancelar", self.fechar))):
            b = tk.Button(t, text=texto, command=acao, bg="#25252c" if i else DESTAQUE, fg="#f2f2f5", activebackground=DESTAQUE,
                          activeforeground="#f2f2f5", relief="flat", bd=0, padx=10, pady=5, font=("Segoe UI Semibold", 9), cursor="hand2")
            t.create_window(bx, by + i * 34, window=b, anchor="nw", width=144, tags=("barra",))

    # Ações
    def _recorte(self):
        if not self.caixa:
            return None
        return self.foto_tela.crop(self.caixa).convert("RGBA")

    def colar(self):
        img = self._recorte()
        self.fechar()
        if img is not None:
            self.ao_colar(img)

    def copiar(self):
        img = self._recorte()
        self.fechar()
        if img is not None:
            self.ao_copiar(img)

    def salvar(self):
        img = self._recorte()
        if img is None:
            return
        self.attributes("-topmost", False)
        caminho = filedialog.asksaveasfilename(parent=self, defaultextension=".png", initialfile="recorte",
                                               filetypes=[("Imagem PNG", "*.png"), ("JPEG", "*.jpg")])
        self.fechar()
        if caminho:
            (img.convert("RGB").save(caminho, quality=95) if caminho.lower().endswith(".jpg") else img.save(caminho))
            if self.avisar:
                self.avisar(f"Recorte salvo em {caminho}")

    def fechar(self):
        if self.winfo_exists():
            anterior = self.grab_anterior
            self.grab_release()
            self.destroy()
            if anterior is not None and anterior.winfo_exists():
                anterior.grab_set()
