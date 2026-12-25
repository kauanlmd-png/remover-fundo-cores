"""Janela local do Visualizador 3D, isolada do loop principal do Tkinter."""
import base64
import io
import json
import mimetypes
import os
import re
import struct
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlencode, urlparse
from urllib.request import Request, urlopen

PASTA = Path(__file__).resolve().parent
ASSETS = PASTA / "visualizador_3d"
MODELOS = PASTA / "modelos_3d"
EXTENSOES_MODELO = {".glb", ".gltf"}
EXTENSOES_RECURSO = {".bin", ".png", ".jpg", ".jpeg", ".webp", ".ktx2", ".basis"}


def _dentro(caminho, pasta):
    caminho = Path(caminho).resolve()
    pasta = Path(pasta).resolve()
    try:
        caminho.relative_to(pasta)
    except ValueError:
        raise ValueError("O arquivo precisa estar dentro da pasta do visualizador.")
    return caminho


def _destino_unico(caminho):
    if not caminho.exists():
        return caminho
    for numero in range(2, 1000):
        alternativa = caminho.with_name(f"{caminho.stem} ({numero}){caminho.suffix}")
        if not alternativa.exists():
            return alternativa
    raise ValueError("Há modelos demais com este nome.")


def _png(caminho):
    imagem = caminho.with_suffix(".png")
    if not imagem.is_file():
        return None
    return "data:image/png;base64," + base64.b64encode(imagem.read_bytes()).decode("ascii")


def _copiar(origem, principal=False):
    origem = Path(origem).resolve()
    destino = MODELOS / origem.name
    if destino.exists():
        if destino.read_bytes() == origem.read_bytes():
            return destino.relative_to(MODELOS).as_posix()
        if principal:
            destino = _destino_unico(destino)
        else:
            raise ValueError(f"Já existe um recurso diferente chamado {origem.name}. Renomeie o arquivo importado.")
    destino.write_bytes(origem.read_bytes())
    return destino.relative_to(MODELOS).as_posix()


class Api:
    def __init__(self):
        self._janela = None
        self._config = self._ler_config()
        self._ph_assets = None
        self._miniaturas = {}

    def _ler_config(self):
        try:
            return json.loads((ASSETS / "config.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def listar_modelos(self):
        MODELOS.mkdir(exist_ok=True)
        arquivos = [p for p in MODELOS.rglob("*") if p.is_file() and p.suffix.lower() in EXTENSOES_MODELO]
        arquivos.sort(key=lambda p: (p.name != "papagaio.glb", p.name.lower()))
        modelos = []
        for p in arquivos:
            try:
                metadados = json.loads(p.with_name(p.name + ".json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                metadados = {}
            modelos.append({
                "id": p.relative_to(MODELOS).as_posix(),
                "bytes": p.stat().st_size,
                "extensao": p.suffix[1:].upper(),
                "preview": _png(p),
                "nome": metadados.get("nome", ""),
                "autor": metadados.get("autor", ""),
                "licenca": metadados.get("licenca", ""),
                "fonte": metadados.get("fonte", ""),
                "url": metadados.get("url", ""),
            })
        return modelos

    def ler_recurso(self, caminho):
        arquivo = _dentro(ASSETS / caminho, ASSETS)
        if not arquivo.is_file():
            raise ValueError("Recurso local não encontrado.")
        return base64.b64encode(arquivo.read_bytes()).decode("ascii")

    def ler_modelo(self, caminho):
        try:
            arquivo = _dentro(MODELOS / caminho, MODELOS)
            if arquivo.suffix.lower() not in EXTENSOES_MODELO or not arquivo.is_file():
                raise ValueError("Modelo não encontrado.")
            resposta = {
                "dados": base64.b64encode(arquivo.read_bytes()).decode("ascii"),
                "preview": _png(arquivo),
                "recursos": {},
            }
            if arquivo.suffix.lower() == ".gltf":
                documento = json.loads(arquivo.read_text(encoding="utf-8-sig"))
                uris = set()
                for secao in ("buffers", "images"):
                    for item in documento.get(secao, []):
                        uri = item.get("uri", "")
                        if uri and not uri.startswith(("data:", "http:", "https:")):
                            uris.add(uri)
                for uri in uris:
                    recurso = _dentro(arquivo.parent / unquote(uri), MODELOS)
                    if recurso.is_file():
                        resposta["recursos"][uri] = base64.b64encode(recurso.read_bytes()).decode("ascii")
            return resposta
        except (OSError, ValueError, json.JSONDecodeError) as erro:
            return {"erro": str(erro)}

    def salvar_previa(self, caminho, imagem):
        try:
            modelo = _dentro(MODELOS / caminho, MODELOS)
            destino = modelo.with_suffix(".png")
            if destino.exists():
                return {"ok": False}
            dados = imagem.split(",", 1)[1] if "," in imagem else imagem
            conteudo = base64.b64decode(dados, validate=True)
            if not conteudo.startswith(b"\x89PNG\r\n\x1a\n") or len(conteudo) > 12 * 1024 * 1024:
                raise ValueError("Prévia PNG inválida.")
            destino.write_bytes(conteudo)
            return {"ok": True}
        except (OSError, ValueError, IndexError) as erro:
            return {"ok": False, "erro": str(erro)}

    def abrir_modelo(self):
        try:
            import webview
            selecionados = self._janela.create_file_dialog(
                webview.FileDialog.OPEN,
                allow_multiple=True,
                file_types=("Modelos 3D (*.glb;*.gltf)", "Arquivos de apoio (*.bin;*.png;*.jpg;*.jpeg;*.webp;*.ktx2)", "Todos os arquivos (*.*)"),
            )
            if not selecionados:
                return {"modelos": []}
            principais = [Path(p) for p in selecionados if Path(p).suffix.lower() in EXTENSOES_MODELO]
            if not principais:
                raise ValueError("Selecione ao menos um arquivo .glb ou .gltf.")
            fila = list(selecionados)
            for principal in principais:
                if principal.suffix.lower() != ".gltf":
                    continue
                documento = json.loads(principal.read_text(encoding="utf-8-sig"))
                for secao in ("buffers", "images"):
                    for item in documento.get(secao, []):
                        uri = item.get("uri", "")
                        if uri and not uri.startswith(("data:", "http:", "https:")):
                            recurso = principal.parent / unquote(uri)
                            if recurso.is_file() and str(recurso) not in fila:
                                fila.append(str(recurso))
            importados = []
            for nome in fila:
                caminho = Path(nome)
                if caminho.suffix.lower() not in EXTENSOES_MODELO | EXTENSOES_RECURSO:
                    continue
                relativo = _copiar(caminho, caminho.suffix.lower() in EXTENSOES_MODELO)
                if caminho.suffix.lower() in EXTENSOES_MODELO:
                    importados.append(relativo)
            return {"modelos": importados}
        except (OSError, ValueError, json.JSONDecodeError) as erro:
            return {"erro": str(erro)}

    def importar_arquivos(self, arquivos):
        try:
            pacote = []
            for item in arquivos:
                nome = Path(item.get("nome", "")).name
                if not nome or Path(nome).suffix.lower() not in EXTENSOES_MODELO | EXTENSOES_RECURSO:
                    continue
                conteudo = base64.b64decode(item.get("dados", ""), validate=True)
                if len(conteudo) > 512 * 1024 * 1024:
                    raise ValueError(f"{nome} é grande demais para importar pela janela.")
                pacote.append((nome, conteudo))
            if not any(Path(n).suffix.lower() in EXTENSOES_MODELO for n, _ in pacote):
                raise ValueError("Solte ao menos um arquivo .glb ou .gltf.")
            importados = []
            for nome, conteudo in pacote:
                principal = Path(nome).suffix.lower() in EXTENSOES_MODELO
                destino = MODELOS / nome
                if destino.exists():
                    if destino.read_bytes() == conteudo:
                        if principal:
                            importados.append(destino.relative_to(MODELOS).as_posix())
                        continue
                    if principal:
                        destino = _destino_unico(destino)
                    else:
                        raise ValueError(f"Já existe um recurso diferente chamado {nome}.")
                destino.write_bytes(conteudo)
                if principal:
                    importados.append(destino.relative_to(MODELOS).as_posix())
            return {"modelos": importados}
        except (OSError, ValueError) as erro:
            return {"erro": str(erro)}

    def _rede(self, url, headers=None, limite=512 * 1024 * 1024):
        if urlparse(url).scheme != "https":
            raise ValueError("O endereço online precisa usar HTTPS.")
        cabecalhos = {"User-Agent": "Atlas3D/1.0", **(headers or {})}
        with urlopen(Request(url, headers=cabecalhos), timeout=35) as resposta:
            tamanho = int(resposta.headers.get("Content-Length") or 0)
            if tamanho > limite:
                raise ValueError("O download é grande demais para esta janela.")
            dados = resposta.read(limite + 1)
            if len(dados) > limite:
                raise ValueError("O download é grande demais para esta janela.")
            return dados, resposta.headers.get_content_type()

    def _json_rede(self, url, headers=None):
        dados, _ = self._rede(url, headers, 32 * 1024 * 1024)
        return json.loads(dados.decode("utf-8"))

    def fontes_online(self):
        fontes = [{"id": "polyhaven", "nome": "Poly Haven"}]
        if self._config.get("polypizza", {}).get("api_key"):
            fontes.append({"id": "polypizza", "nome": "Poly Pizza"})
        if self._config.get("sketchfab", {}).get("access_token"):
            fontes.append({"id": "sketchfab", "nome": "Sketchfab"})
        if self._config.get("motionsites", {}).get("models"):
            fontes.append({"id": "motionsites", "nome": "Motion Sites"})
        return {"fontes": fontes}

    @staticmethod
    def _categoria_ok(texto, categoria):
        if not categoria:
            return True
        grupos = {
            "natureza": ("nature", "plant", "tree", "rock", "terrain", "natural"),
            "animais": ("animal", "bird", "fish", "insect", "creature"),
            "personagens": ("character", "people", "human", "person"),
            "mobiliario": ("furniture", "chair", "table", "sofa", "lamp"),
            "arquitetura": ("architecture", "building", "house", "door", "window"),
            "veiculos": ("vehicle", "car", "bicycle", "boat", "plane"),
            "objetos": ("prop", "object", "tool", "food", "misc", "household"),
        }
        return any(termo in texto for termo in grupos.get(categoria, (categoria,)))

    def _explorar_ph(self, busca, categoria, cursor):
        if self._ph_assets is None:
            self._ph_assets = self._json_rede("https://api.polyhaven.com/assets?t=models")
        termo = busca.casefold()
        encontrados = []
        for identidade, item in self._ph_assets.items():
            texto = " ".join([item.get("name", ""), identidade, item.get("category", ""), *item.get("categories", []), *item.get("tags", [])]).casefold()
            if termo and termo not in texto:
                continue
            if not self._categoria_ok(texto, categoria):
                continue
            encontrados.append((identidade, item))
        encontrados.sort(key=lambda par: par[1].get("download_count", 0), reverse=True)
        inicio = int(cursor or 0)
        pagina = encontrados[inicio:inicio + 24]
        itens = [{
            "fonte": "polyhaven", "id": identidade,
            "nome": item.get("name", identidade),
            "autor": ", ".join(item.get("authors", {})) or "Poly Haven",
            "licenca": "CC0 1.0",
            "categoria": item.get("category", "Modelo 3D"),
            "miniatura": item.get("thumbnail_url") or f"https://cdn.polyhaven.com/asset_img/thumbs/{identidade}.png?width=512&height=512&format=webp",
            "url": f"https://polyhaven.com/a/{identidade}",
        } for identidade, item in pagina]
        proximo = str(inicio + len(pagina)) if inicio + len(pagina) < len(encontrados) else None
        return {"itens": itens, "proximo": proximo, "total": len(encontrados)}

    def _explorar_pizza(self, busca, categoria, cursor):
        chave = self._config["polypizza"]["api_key"]
        termo = busca or "low poly"
        url = f"https://api.poly.pizza/v1.1/search/{quote(termo)}?{urlencode({'limit': 24, 'offset': int(cursor or 0)})}"
        dados = self._json_rede(url, {"X-Auth-Token": chave})
        resultados = dados.get("results", [])
        itens = []
        for item in resultados:
            texto = json.dumps(item, ensure_ascii=False).casefold()
            if not self._categoria_ok(texto, categoria):
                continue
            autor = item.get("Creator", "Poly Pizza")
            if isinstance(autor, dict):
                autor = autor.get("username") or autor.get("name") or "Poly Pizza"
            identidade = str(item.get("ID") or item.get("Id") or item.get("id"))
            itens.append({
                "fonte": "polypizza", "id": identidade,
                "nome": item.get("Title") or item.get("Name") or identidade,
                "autor": str(autor), "licenca": str(item.get("License") or "CC0 1.0"),
                "categoria": str(item.get("Category") or "Low poly"),
                "miniatura": item.get("Thumbnail") or item.get("ThumbnailUrl") or "",
                "download": item.get("Download") or item.get("DownloadUrl") or "",
                "url": item.get("URL") or f"https://poly.pizza/m/{identidade}",
            })
        proximo = str(int(cursor or 0) + len(resultados)) if len(resultados) == 24 else None
        return {"itens": itens, "proximo": proximo, "total": None}

    def _explorar_sketchfab(self, busca, categoria, cursor):
        if cursor:
            if urlparse(cursor).hostname != "api.sketchfab.com":
                raise ValueError("Paginação inválida do Sketchfab.")
            url = cursor
        else:
            parametros = {"type": "models", "downloadable": "true", "count": 24, "sort_by": "-likeCount"}
            if busca:
                parametros["q"] = busca
            if categoria:
                parametros["categories"] = categoria
            url = "https://api.sketchfab.com/v3/search?" + urlencode(parametros)
        dados = self._json_rede(url)
        itens = []
        for item in dados.get("results", []):
            licenca = item.get("license") or {}
            miniaturas = item.get("thumbnails", {}).get("images", [])
            miniatura = min(miniaturas, key=lambda im: abs(im.get("width", 0) - 512), default={}).get("url", "")
            itens.append({
                "fonte": "sketchfab", "id": item.get("uid"),
                "nome": item.get("name", "Modelo Sketchfab"),
                "autor": (item.get("user") or {}).get("displayName", "Sketchfab"),
                "licenca": licenca.get("label") or licenca.get("name") or "Consulte a página do modelo",
                "categoria": ", ".join(c.get("name", "") for c in item.get("categories", [])) or "Modelo 3D",
                "miniatura": miniatura, "url": item.get("viewerUrl") or item.get("uri", ""),
            })
        return {"itens": itens, "proximo": dados.get("next"), "total": dados.get("count")}

    def _explorar_motion(self, busca, categoria, cursor):
        modelos = self._config.get("motionsites", {}).get("models", [])
        itens = []
        for indice, item in enumerate(modelos):
            texto = json.dumps(item, ensure_ascii=False).casefold()
            if busca.casefold() not in texto or not self._categoria_ok(texto, categoria):
                continue
            itens.append({
                "fonte": "motionsites", "id": str(item.get("id") or indice),
                "nome": item.get("name", "Modelo 3D"), "autor": item.get("author", ""),
                "licenca": item.get("license", ""), "categoria": item.get("category", "Modelo 3D"),
                "miniatura": item.get("thumbnail", ""), "download": item.get("download", ""),
                "url": item.get("url", ""),
            })
        return {"itens": itens[int(cursor or 0):int(cursor or 0) + 24], "proximo": None, "total": len(itens)}

    def explorar_online(self, fonte, busca="", categoria="", cursor=None):
        try:
            if fonte == "polyhaven":
                return self._explorar_ph(busca, categoria, cursor)
            if fonte == "polypizza" and self._config.get("polypizza", {}).get("api_key"):
                return self._explorar_pizza(busca, categoria, cursor)
            if fonte == "sketchfab" and self._config.get("sketchfab", {}).get("access_token"):
                return self._explorar_sketchfab(busca, categoria, cursor)
            if fonte == "motionsites" and self._config.get("motionsites", {}).get("models"):
                return self._explorar_motion(busca, categoria, cursor)
            return {"erro": "Esta fonte não está configurada."}
        except HTTPError as erro:
            if erro.code in (401, 403):
                return {"erro": "A fonte recusou a chave configurada. Revise config.json e tente novamente."}
            if erro.code == 429:
                return {"erro": "A fonte recebeu muitas solicitações. Aguarde um pouco antes de tentar novamente."}
            return {"erro": f"A fonte respondeu com erro HTTP {erro.code}. Tente novamente."}
        except (URLError, TimeoutError, OSError):
            return {"erro": "Não foi possível conectar. Verifique a internet; seus modelos locais continuam disponíveis."}
        except (ValueError, KeyError, TypeError, json.JSONDecodeError) as erro:
            return {"erro": f"A resposta da fonte não pôde ser lida: {erro}"}

    def miniatura_online(self, url):
        if url in self._miniaturas:
            return {"dados": self._miniaturas[url]}
        try:
            host = urlparse(url).hostname or ""
            permitido = host == "cdn.polyhaven.com" or host == "static.poly.pizza" or host.endswith(".sketchfab.com")
            if not permitido:
                permitido = any(item.get("thumbnail") == url for item in self._config.get("motionsites", {}).get("models", []))
            if not permitido:
                raise ValueError("Endereço de miniatura não permitido.")
            dados, tipo = self._rede(url, limite=8 * 1024 * 1024)
            if not tipo.startswith("image/"):
                raise ValueError("A miniatura recebida não é uma imagem.")
            resultado = f"data:{tipo};base64," + base64.b64encode(dados).decode("ascii")
            self._miniaturas[url] = resultado
            return {"dados": resultado}
        except (HTTPError, URLError, TimeoutError, OSError, ValueError):
            return {"erro": "Miniatura indisponível."}

    @staticmethod
    def _empacotar_glb(documento, recursos):
        binario = bytearray()
        vistas = documento.get("bufferViews", [])
        for indice, buffer in enumerate(documento.get("buffers", [])):
            uri = buffer.get("uri")
            if not uri:
                raise ValueError("O GLTF precisa informar seus buffers externos.")
            dados = recursos.get(uri) or recursos.get(unquote(uri))
            if dados is None:
                raise ValueError(f"Recurso ausente: {uri}")
            while len(binario) % 4:
                binario.append(0)
            inicio = len(binario)
            binario.extend(dados)
            for vista in vistas:
                if vista.get("buffer") == indice:
                    vista["buffer"] = 0
                    vista["byteOffset"] = inicio + vista.get("byteOffset", 0)
        for imagem in documento.get("images", []):
            uri = imagem.get("uri")
            if not uri:
                continue
            dados = recursos.get(uri) or recursos.get(unquote(uri))
            if dados is None:
                raise ValueError(f"Textura ausente: {uri}")
            while len(binario) % 4:
                binario.append(0)
            imagem["bufferView"] = len(vistas)
            imagem["mimeType"] = imagem.get("mimeType") or mimetypes.guess_type(uri)[0] or "image/png"
            vistas.append({"buffer": 0, "byteOffset": len(binario), "byteLength": len(dados)})
            binario.extend(dados)
            del imagem["uri"]
        documento["buffers"] = [{"byteLength": len(binario)}]
        json_bytes = json.dumps(documento, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        json_bytes += b" " * (-len(json_bytes) % 4)
        binario.extend(b"\0" * (-len(binario) % 4))
        total = 12 + 8 + len(json_bytes) + 8 + len(binario)
        return struct.pack("<III", 0x46546C67, 2, total) + struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes + struct.pack("<II", len(binario), 0x004E4942) + bytes(binario)

    def _baixar_ph(self, identidade):
        arquivos = self._json_rede(f"https://api.polyhaven.com/files/{quote(identidade)}")
        principal = arquivos["gltf"]["1k"]["gltf"]
        documento = json.loads(self._rede(principal["url"], limite=16 * 1024 * 1024)[0].decode("utf-8"))
        recursos = {}
        for nome, item in principal.get("include", {}).items():
            recursos[nome] = self._rede(item["url"])[0]
        return self._empacotar_glb(documento, recursos)

    def _baixar_sketchfab(self, identidade):
        token = self._config["sketchfab"]["access_token"]
        dados = self._json_rede(f"https://api.sketchfab.com/v3/models/{quote(identidade)}/download", {"Authorization": f"Bearer {token}"})
        formato = dados.get("glb") or dados.get("gltf")
        if not formato.get("url"):
            raise ValueError("O Sketchfab não liberou este modelo para download.")
        conteudo = self._rede(formato["url"])[0]
        if conteudo.startswith(b"glTF"):
            return conteudo
        with zipfile.ZipFile(io.BytesIO(conteudo)) as pacote:
            nomes = [n for n in pacote.namelist() if n.lower().endswith(".gltf")]
            if not nomes:
                raise ValueError("O pacote do Sketchfab não contém um GLTF.")
            principal = min(nomes, key=lambda n: (n.count("/"), len(n)))
            base = str(PurePosixPath(principal).parent)
            base = "" if base == "." else base + "/"
            documento = json.loads(pacote.read(principal).decode("utf-8-sig"))
            recursos = {}
            for secao in ("buffers", "images"):
                for item in documento.get(secao, []):
                    uri = item.get("uri")
                    if uri and not uri.startswith("data:"):
                        recursos[uri] = pacote.read(base + unquote(uri))
            return self._empacotar_glb(documento, recursos)

    def _salvar_miniatura_online(self, destino, url):
        if not url or destino.with_suffix(".png").exists():
            return
        resposta = self.miniatura_online(url)
        if not resposta.get("dados"):
            return
        try:
            from PIL import Image
            dados = base64.b64decode(resposta["dados"].split(",", 1)[1])
            imagem = Image.open(io.BytesIO(dados)).convert("RGBA")
            imagem.thumbnail((768, 768))
            imagem.save(destino.with_suffix(".png"), "PNG")
        except (OSError, ValueError):
            pass

    def baixar_online(self, item):
        try:
            fonte = item.get("fonte")
            identidade = str(item.get("id") or "")
            if not identidade:
                raise ValueError("Modelo online inválido.")
            for arquivo in MODELOS.glob("*.glb.json"):
                try:
                    meta = json.loads(arquivo.read_text(encoding="utf-8"))
                    if meta.get("fonte") == fonte and str(meta.get("id_online")) == identidade:
                        return {"ok": True, "id": arquivo.name[:-5], "existente": True}
                except (OSError, ValueError):
                    pass
            if fonte == "polyhaven":
                conteudo = self._baixar_ph(identidade)
            elif fonte == "sketchfab" and self._config.get("sketchfab", {}).get("access_token"):
                conteudo = self._baixar_sketchfab(identidade)
            elif fonte in ("polypizza", "motionsites"):
                url = item.get("download", "")
                host = urlparse(url).hostname or ""
                if fonte == "polypizza" and (not self._config.get("polypizza", {}).get("api_key") or host != "static.poly.pizza"):
                    raise ValueError("Download do Poly Pizza não permitido.")
                if fonte == "motionsites" and not any(str(m.get("id") or i) == identidade and m.get("download") == url for i, m in enumerate(self._config.get("motionsites", {}).get("models", []))):
                    raise ValueError("Este download não está na lista configurada do Motion Sites.")
                conteudo = self._rede(url)[0]
            else:
                raise ValueError("Fonte online não configurada.")
            if not conteudo.startswith(b"glTF"):
                raise ValueError("A fonte não entregou um modelo GLB válido.")
            nome = re.sub(r"[^\w.-]+", "_", identidade, flags=re.UNICODE).strip("._") or "modelo_online"
            destino = _destino_unico(MODELOS / f"{nome}.glb")
            destino.write_bytes(conteudo)
            metadados = {
                "nome": item.get("nome", nome), "autor": item.get("autor", ""),
                "licenca": item.get("licenca", ""), "fonte": fonte,
                "id_online": identidade, "url": item.get("url", ""),
            }
            destino.with_name(destino.name + ".json").write_text(json.dumps(metadados, ensure_ascii=False, indent=2), encoding="utf-8")
            self._salvar_miniatura_online(destino, item.get("miniatura", ""))
            return {"ok": True, "id": destino.name, "bytes": len(conteudo)}
        except HTTPError as erro:
            return {"erro": f"O download foi recusado pela fonte (HTTP {erro.code})."}
        except (URLError, TimeoutError, OSError):
            return {"erro": "A conexão foi interrompida. Nada foi salvo; verifique a internet e tente novamente."}
        except (ValueError, KeyError, TypeError, zipfile.BadZipFile, json.JSONDecodeError) as erro:
            return {"erro": f"Não foi possível preparar o modelo: {erro}"}


def abrir_em_processo():
    """Chamado pelo app principal: dois loops de interface ficam em processos separados."""
    kwargs = {"cwd": str(PASTA)}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    return subprocess.Popen([sys.executable, str(Path(__file__))], **kwargs)


def main():
    import webview

    MODELOS.mkdir(exist_ok=True)
    ponte = Api()
    ponte._janela = webview.create_window(
        "Visualizador 3D",
        (ASSETS / "index.html").as_uri(),
        js_api=ponte,
        width=1440,
        height=900,
        min_size=(940, 620),
        maximized=True,
        background_color="#f6f1e7",
    )
    webview.start(gui="edgechromium", debug=False)


if __name__ == "__main__":
    main()
