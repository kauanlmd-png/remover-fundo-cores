"""Projetos guardados no disco, como no Canva: cada um é uma pasta com as páginas e as imagens."""
import json
import os
import shutil
import time
import uuid
from pathlib import Path

from PIL import Image

CHAVES_IMAGEM = ("recorte", "cheio", "origem")
CHAVES_VALOR = ("preciso", "interior", "ajustes", "x", "y", "escala", "angulo")
# Miniatura da 1ª página para a tela Continue criando (jpg: o gravar só limpa os .png)
CAPA = "capa.jpg"
LADO_CAPA = 420


def gravar_capa(pasta, imagem):
    pasta.mkdir(parents=True, exist_ok=True)
    capa = imagem.convert("RGB")
    capa.thumbnail((LADO_CAPA, LADO_CAPA), Image.Resampling.LANCZOS)
    temporario = pasta / (CAPA + ".tmp")
    capa.save(temporario, "JPEG", quality=88)
    os.replace(temporario, pasta / CAPA)


def _escrever(caminho, texto):
    """Troca o arquivo de uma vez: se o PC desligar no meio, o anterior continua inteiro."""
    temporario = caminho.with_name(caminho.name + ".tmp")
    temporario.write_text(texto, encoding="utf-8")
    os.replace(temporario, caminho)


def novo_id():
    return time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]


def listar(raiz):
    """Do mais recente para o mais antigo; pasta sem projeto.json válido fica de fora."""
    projetos = []
    if not raiz.exists():
        return projetos
    for pasta in raiz.iterdir():
        arquivo = pasta / "projeto.json"
        if not arquivo.is_file():
            continue
        try:
            dados = json.loads(arquivo.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        projetos.append({
            "id": pasta.name, "nome": dados.get("nome", pasta.name), "atualizado": dados.get("atualizado", 0),
            "paginas": len(dados.get("paginas") or []) or 1, "largura": dados.get("largura", 1920), "altura": dados.get("altura", 1080),
            "capa": pasta / CAPA if (pasta / CAPA).is_file() else None,
        })
    projetos.sort(key=lambda p: p["atualizado"], reverse=True)
    return projetos


def proximo_nome(raiz):
    usados = {p["nome"] for p in listar(raiz)}
    n = 1
    while f"Projeto {n}" in usados:
        n += 1
    return f"Projeto {n}"


def ler_ultimo(raiz):
    try:
        return (raiz / "ultimo.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def marcar_ultimo(raiz, identificador):
    raiz.mkdir(parents=True, exist_ok=True)
    _escrever(raiz / "ultimo.txt", identificador)


def foto(nome, paginas, atual, largura, altura, tela_inteira=False):
    """Copia o estado na hora, para gravar depois sem segurar a tela."""
    return {
        "nome": nome, "atual": atual, "largura": largura, "altura": altura, "tela_inteira": tela_inteira,
        "paginas": [[dict(e) for e in p["elementos"]] for p in paginas],
        "fundos": [p.get("fundo") for p in paginas],
        "paginas_foto": [bool(p.get("foto")) for p in paginas],
    }


def gravar(pasta, estado, nomes):
    """`nomes` lembra as imagens já no disco (por identidade): só o que é novo vira arquivo."""
    pasta.mkdir(parents=True, exist_ok=True)
    usados = {}

    def arquivo_de(imagem):
        # A mesma imagem pode aparecer várias vezes, até nesta gravação
        guardado = usados.get(id(imagem)) or nomes.get(id(imagem))
        if guardado is None:
            arquivo = uuid.uuid4().hex + ".png"
            temporario = pasta / (arquivo + ".tmp")
            imagem.save(temporario, "PNG", compress_level=1)
            os.replace(temporario, pasta / arquivo)
            guardado = (imagem, arquivo)
        usados[id(imagem)] = guardado
        return guardado[1]

    paginas = []
    for pagina in estado["paginas"]:
        elementos = []
        for el in pagina:
            item = {k: el[k] for k in CHAVES_VALOR}
            item["foto"] = bool(el.get("foto"))
            if el.get("texto"):
                item["texto"] = el["texto"]   # para o "Editar texto" funcionar depois de reabrir
            for chave in CHAVES_IMAGEM:
                imagem = el.get(chave)
                item[chave] = None if imagem is None else arquivo_de(imagem)
            elementos.append(item)
        paginas.append(elementos)
    # Fundo: None, uma cor ou "transparente" vão como texto; imagem vira arquivo
    fundos = [f if f is None or isinstance(f, str) else {"imagem": arquivo_de(f)} for f in estado.get("fundos", [])]
    _escrever(pasta / "projeto.json", json.dumps({
        "nome": estado["nome"], "atualizado": time.time(), "atual": estado["atual"],
        "largura": estado["largura"], "altura": estado["altura"], "tela_inteira": estado.get("tela_inteira", False), "paginas": paginas,
        "fundos": fundos, "paginas_foto": estado.get("paginas_foto", []),
    }, ensure_ascii=False, default=float))
    nomes.clear()
    nomes.update(usados)
    # Só apaga as imagens antigas depois que o projeto novo já está gravado
    validos = {g[1] for g in usados.values()}
    for arquivo in pasta.glob("*.png"):
        if arquivo.name not in validos:
            arquivo.unlink(missing_ok=True)


def carregar(pasta):
    """Devolve o estado e os `nomes`; a mesma imagem usada em dois lugares volta como um objeto só."""
    dados = json.loads((pasta / "projeto.json").read_text(encoding="utf-8"))
    abertas = {}
    nomes = {}

    def abrir(arquivo):
        if arquivo not in abertas:
            try:
                with Image.open(pasta / arquivo) as imagem:
                    abertas[arquivo] = imagem.convert("RGBA")
            except OSError:
                # Um arquivo sumido não pode derrubar o projeto inteiro: só aquela imagem fica de fora
                abertas[arquivo] = None
                return None
            nomes[id(abertas[arquivo])] = (abertas[arquivo], arquivo)
        return abertas[arquivo]

    paginas = []
    for pagina in dados["paginas"]:
        elementos = []
        for item in pagina:
            el = {k: item[k] for k in CHAVES_VALOR}
            el["foto"] = bool(item.get("foto"))
            if item.get("texto"):
                el["texto"] = item["texto"]
            for chave in CHAVES_IMAGEM:
                el[chave] = abrir(item[chave]) if item.get(chave) else None
            if el["recorte"] is None:
                # Sem o recorte, usa o que sobrou dessa imagem (com interior ou a original); sem nada, sai
                el["recorte"] = el["cheio"] or el["origem"]
                if el["recorte"] is None:
                    continue
            el["imagem"], el["_cache"] = None, None
            elementos.append(el)
        paginas.append(elementos)
    # Projetos de antes do fundo não têm a lista: todas as páginas ficam brancas
    fundos = dados.get("fundos") or []
    dados["fundos"] = [abrir(f["imagem"]) if isinstance(f, dict) else f for f in fundos]
    return dados, paginas, nomes


def renomear(pasta, nome):
    arquivo = pasta / "projeto.json"
    dados = json.loads(arquivo.read_text(encoding="utf-8"))
    dados["nome"] = nome
    _escrever(arquivo, json.dumps(dados, ensure_ascii=False, default=float))


def apagar(pasta):
    shutil.rmtree(pasta, ignore_errors=True)


def lixeira(raiz):
    """Fica do lado da pasta de projetos (fora dela, para não aparecer na lista)."""
    return raiz.parent / "projetos_apagados"


def mandar_para_lixeira(raiz, identificador):
    """O X do card: o projeto vai para a lixeira e o Ctrl+Z traz de volta."""
    destino = lixeira(raiz)
    destino.mkdir(parents=True, exist_ok=True)
    alvo = destino / identificador
    if alvo.exists():
        shutil.rmtree(alvo, ignore_errors=True)
    shutil.move(str(raiz / identificador), str(alvo))


def tirar_da_lixeira(raiz, identificador):
    origem = lixeira(raiz) / identificador
    if not origem.exists() or (raiz / identificador).exists():
        return False
    shutil.move(str(origem), str(raiz / identificador))
    return True


def limpar_lixeira(raiz, dias=30):
    """Apagados há mais de `dias` saem de vez (até lá o Ctrl+Z da sessão ou a pasta guardam)."""
    pasta = lixeira(raiz)
    if not pasta.exists():
        return
    limite = time.time() - dias * 86400
    for item in pasta.iterdir():
        try:
            if item.stat().st_mtime < limite:
                shutil.rmtree(item, ignore_errors=True)
        except OSError:
            pass
