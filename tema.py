"""Tema visual do app: uma paleta só, e botões que reagem ao mouse.

Só muda a cara; as funções continuam as mesmas. As janelas importam daqui
para ficarem todas com a mesma cara.
"""
import tkinter as tk

try:
    import customtkinter as ctk
    ctk.set_appearance_mode("dark")
except ImportError:
    ctk = None

# Paleta: preto profundo de editor moderno, painéis em camadas, roxo violeta de destaque
FUNDO = "#0e0e12"
PAINEL = "#15151b"
CARD = "#1d1d26"
PASSANDO = "#2a2a37"
BORDA = "#26262f"
TEXTO = "#ededf2"
APAGADO = "#8e8e9c"
DESTAQUE = "#6e56cf"
DESTAQUE_HOVER = "#8267e8"
VERDE, AMARELO, VERMELHO = "#4ade80", "#fbbf24", "#f87171"

FONTE = "Segoe UI"
FONTE_TEXTO = (FONTE, 10)
FONTE_BOTAO = ("Segoe UI Semibold", 10)
FONTE_DICA = (FONTE, 9)


def _passando(widget, cor_normal, cor_hover, borda_normal=None, borda_hover=None):
    """Troca a cor de fundo (e da borda) quando o mouse entra/sai."""
    def entrou(_):
        if str(widget.cget("state")) == "normal":
            widget.configure(bg=cor_hover)
            if borda_hover:
                widget.configure(highlightbackground=borda_hover)

    def saiu(_):
        widget.configure(bg=cor_normal)
        if borda_normal:
            widget.configure(highlightbackground=borda_normal)

    widget.bind("<Enter>", entrou, add="+")
    widget.bind("<Leave>", saiu, add="+")


def botao(pai, texto, acao, cor=None):
    """Botão de texto: redondinho quando tem CustomTkinter; senão, o de antes com borda fina."""
    cor = cor or CARD
    principal = cor == DESTAQUE
    hover = DESTAQUE_HOVER if principal else PASSANDO
    if ctk is not None:
        return ctk.CTkButton(
            pai, text=texto, command=acao, corner_radius=9, height=38,
            fg_color=cor, hover_color=hover, text_color="#ffffff" if principal else TEXTO,
            text_color_disabled=APAGADO,
            border_width=0 if principal else 1, border_color=BORDA,
            cursor="hand2", font=FONTE_BOTAO,
        )
    borda = DESTAQUE if principal else BORDA
    b = tk.Button(
        pai, text=texto, command=acao, bg=cor, fg="#ffffff" if principal else TEXTO,
        activebackground=hover, activeforeground="#ffffff" if principal else TEXTO,
        disabledforeground=APAGADO, relief="flat", bd=0,
        highlightthickness=1, highlightbackground=borda,
        padx=18, pady=9, cursor="hand2", font=FONTE_BOTAO,
    )
    _passando(b, cor, hover, borda, DESTAQUE if not principal else DESTAQUE_HOVER)
    return b


def botao_icone(pai, foto, acao):
    """Botão de ícone da barra de cima: chip redondinho que acende ao passar o mouse."""
    if ctk is not None:
        return ctk.CTkButton(
            pai, image=foto, text="", command=acao, corner_radius=9, width=42, height=38,
            fg_color=CARD, hover_color=PASSANDO, text_color=TEXTO, text_color_disabled=APAGADO,
            border_width=1, border_color=BORDA, cursor="hand2",
        )
    b = tk.Button(
        pai, image=foto, command=acao, bg=CARD, activebackground=PASSANDO,
        activeforeground=TEXTO, disabledforeground=APAGADO,
        relief="flat", bd=0, highlightthickness=1, highlightbackground=BORDA,
        padx=11, pady=7, cursor="hand2",
    )
    _passando(b, CARD, PASSANDO, BORDA, DESTAQUE)
    return b


def separador(pai, lado="right"):
    """Tracinho vertical entre grupos de ferramentas."""
    caixa = tk.Frame(pai, bg=FUNDO, width=7)
    caixa.pack(side=lado, fill="y")
    tk.Frame(caixa, bg=BORDA, width=1).pack(fill="y", padx=3, pady=9)
    return caixa


def estilo_opcao():
    """Aparência das caixinhas de marcar (Tirar o fundo, Manter o interior)."""
    return dict(
        bg=FUNDO, fg=TEXTO, selectcolor=CARD, activebackground=FUNDO, activeforeground=TEXTO,
        bd=0, highlightthickness=0, cursor="hand2", font=FONTE_TEXTO,
    )


def estilo_menu():
    return dict(tearoff=0, bg=CARD, fg=TEXTO, activebackground=DESTAQUE, activeforeground="#ffffff",
                bd=0, relief="flat", activeborderwidth=0)


def arredondado(canvas, x0, y0, x1, y1, raio, **kwargs):
    """Retângulo de cantos redondos no canvas (para a barra de progresso)."""
    pontos = [
        x0 + raio, y0, x1 - raio, y0, x1, y0, x1, y0 + raio, x1, y1 - raio, x1, y1,
        x1 - raio, y1, x0 + raio, y1, x0, y1, x0, y1 - raio, x0, y0 + raio, x0, y0,
    ]
    return canvas.create_polygon(pontos, smooth=True, **kwargs)
