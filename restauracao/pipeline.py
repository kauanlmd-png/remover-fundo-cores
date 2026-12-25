"""Os três modos de restauração e as etapas avulsas. Cada etapa só roda se a foto precisar.

Ordem: análise -> manchas -> mofo -> pontos/riscos -> ruído -> cor/tom -> rostos (opcional)
-> ampliação (opcional) -> nitidez -> conferência. A ampliação vem depois da limpeza para não aumentar os danos.
"""
import numpy as np
from PIL import Image

from . import analise, cor, danos, nitidez, qualidade

MODOS = {
    #              manchas mofo  riscos ruido contraste nitidez rostos(padrão) ampliar fidelidade_ia
    "fiel":       dict(manchas=0.7, mofo=0.5, riscos=0.6, ruido=0.7, contraste=0.2, nitidez=0.2, rostos=0.0, ampliar=1, fidelidade=0.6),
    # Fidelidade alta na ampliação: com a IA pura, foto borrada vira "aquarela" (manchas chapadas na pele e no fundo)
    "equilibrada": dict(manchas=1.0, mofo=0.8, riscos=1.0, ruido=1.0, contraste=0.3, nitidez=0.35, rostos=0.0, ampliar=2, fidelidade=0.75),
    "intensa":    dict(manchas=1.2, mofo=1.0, riscos=1.3, ruido=1.3, contraste=0.45, nitidez=0.5, rostos=0.7, ampliar=2, fidelidade=0.5),
}
NOMES = {"fiel": "Restauração fiel", "equilibrada": "Restauração equilibrada", "intensa": "Restauração intensa"}


def etapa(imagem, nome, forca=1.0, progresso=None):
    """Uma etapa avulsa (os botões Remover manchas, Remover mofo...). Devolve (PIL, texto do que foi feito)."""
    imagem = imagem.convert("RGBA")
    alfa = imagem.getchannel("A")
    rgb = np.array(imagem.convert("RGB"))
    info = analise.analisar(rgb)
    mono = info["monocromatica"]
    texto = ""
    if nome == "manchas":
        rgb, m = danos.manchas_de_cor(rgb, forca, mono)
        texto = f"Manchas de cor tratadas ({m.mean() * 100:.1f}% da foto)." if m.mean() > 0.002 else "Não achei manchas de cor."
    elif nome == "mofo":
        rgb, m = danos.mofo(rgb, forca)
        texto = "Manchas de mofo tratadas." if m.mean() > 0.0005 else "Não achei manchas de mofo."
    elif nome == "riscos":
        rgb, m, grande = danos.pontos_e_riscos(rgb, forca)
        texto = "Pontos e riscos removidos." if m.mean() > 0.0002 else "Não achei riscos pequenos."
        if grande > 0.002:
            texto += " Há danos grandes que não dá para recuperar com fidelidade."
    elif nome == "qualidade":
        rgb = nitidez.tirar_ruido(rgb, max(info["ruido"], 3.0), forca, mono)
        if mono:
            L, _ = nitidez.tirar_textura_do_papel(cor.luz_de_foto_mono(rgb), forca)
            rgb = cor.tingir(cor.tons(L, 0.2 * forca), "sepia" if info["amarelado"] > 4 else "neutro")
        rgb = nitidez.realcar(rgb, 0.3 * forca)
        texto = "Ruído, textura do papel, tons e nitidez ajustados."
    elif nome in ("ampliar2", "ampliar4"):
        from . import ampliar

        vezes = 2 if nome == "ampliar2" else 4
        rgb = ampliar.ampliar(rgb, vezes, 0.6, progresso)
        ampliar.liberar()
        texto = f"Resolução {vezes}x."
    elif nome == "rostos":
        from . import rostos

        rgb, rel = rostos.restaurar(rgb, 0.7 * forca, progresso=progresso)
        rostos.liberar()
        n = sum(1 for r in rel if r.get("tratado"))
        texto = f"{n} rosto(s) mais nítidos (o formato do rosto é o da foto)." if n else "Não achei rosto nessa imagem."
    final = Image.fromarray(rgb).convert("RGBA")
    final.putalpha(alfa.resize(final.size, Image.Resampling.LANCZOS))
    return final, texto


def restaurar(imagem, modo="fiel", intensidade=1.0, rostos=None, ampliar=None, tom="sepia", progresso=None):
    """imagem PIL -> (PIL, relatorio). `rostos`: força 0..1 (None = a do modo; 0 = desligado).
    `ampliar`: 1, 2 ou 4 (None = a do modo, e só se a foto for pequena). `tom` (P&B): "sepia", "neutro" ou "original".
    """
    p = dict(MODOS[modo])
    for chave in ("manchas", "mofo", "riscos", "ruido", "contraste", "nitidez"):
        p[chave] *= intensidade
    imagem = imagem.convert("RGBA")
    alfa = imagem.getchannel("A")
    rgb = np.array(imagem.convert("RGB"))
    original = rgb.copy()
    info = analise.analisar(rgb)
    feito, avisos = [], []

    def passo(fracao):
        if progresso:
            progresso(fracao)

    mono = info["monocromatica"]
    rgb, m = danos.manchas_de_cor(rgb, p["manchas"], mono)
    if m.mean() > 0.002:
        feito.append(f"manchas de cor ({m.mean() * 100:.1f}% da foto)")
    passo(0.12)
    rgb, m = danos.mofo(rgb, p["mofo"])
    if m.mean() > 0.0005:
        feito.append("manchas de mofo")
    rgb, m, grande = danos.pontos_e_riscos(rgb, p["riscos"])
    if m.mean() > 0.0002:
        feito.append("pontos e riscos")
    if grande > 0.002:
        avisos.append("Há danos grandes que não foram preenchidos: recuperar com fidelidade ali não é possível.")
    passo(0.25)
    # Foto antiga escaneada tem o papel manchadinho mesmo com pouco ruído medido: uma passada leve sempre
    nivel = max(info["ruido"], 3.0 if mono else 0.0)
    if nivel > 2.0:
        rgb = nitidez.tirar_ruido(rgb, nivel, p["ruido"], mono)
        feito.append(f"ruído (nível {nivel:.1f})")
    passo(0.4)
    if mono:
        L = cor.luz_de_foto_mono(rgb)
        L, textura = nitidez.tirar_textura_do_papel(L, p["ruido"])
        if textura:
            feito.append("textura do papel (listras)")
        L = cor.nivelar_iluminacao(L, 0.15 * min(intensidade, 1.2))
        L = cor.tons(L, p["contraste"])
        if tom == "original":
            rgb = cor.tingir(L, "sepia", forca=max(min(info["amarelado"] / 14, 1.5), 0))
        else:
            rgb = cor.tingir(L, tom)
        feito.append("tons e contraste (P&B " + ("sépia" if tom != "neutro" else "neutro") + ")")
    else:
        rgb = cor.corrigir_colorida(rgb, min(intensidade, 1.3))
        feito.append("cores, amarelado e contraste")
    passo(0.5)
    forca_rosto = p["rostos"] if rostos is None else rostos
    relatorio_rostos = []
    if forca_rosto > 0:
        from . import rostos as mod_rostos

        rgb, relatorio_rostos = mod_rostos.restaurar(rgb, forca_rosto)
        tratados = [r for r in relatorio_rostos if r.get("tratado")]
        if tratados:
            feito.append(f"{len(tratados)} rosto(s) com GFPGAN (só o detalhe fino; formato do rosto é o original)")
        mod_rostos.liberar()
    passo(0.62)
    vezes = p["ampliar"] if ampliar is None else ampliar
    if ampliar is None and max(info["tamanho"]) >= 2000:
        vezes = 1   # já grande: não amplia sem pedirem
    if vezes > 1:
        from . import ampliar as mod_ampliar

        rgb = mod_ampliar.ampliar(rgb, vezes, p["fidelidade"], lambda f: passo(0.62 + 0.3 * f))
        mod_ampliar.liberar()
        feito.append(f"resolução {vezes}x (Real-ESRGAN)")
    if p["nitidez"] > 0:
        rgb = nitidez.realcar(rgb, p["nitidez"])
        feito.append("nitidez moderada")
    passo(0.97)
    avisos += qualidade.conferir(original, rgb, relatorio_rostos)
    if modo == "intensa":
        avisos.append("Modo intenso: texturas e detalhes podem ter mudado um pouco.")
    final = Image.fromarray(rgb).convert("RGBA")
    final.putalpha(alfa.resize(final.size, Image.Resampling.LANCZOS))
    passo(1.0)
    return final, {"analise": info, "feito": feito, "avisos": avisos, "rostos": relatorio_rostos}
