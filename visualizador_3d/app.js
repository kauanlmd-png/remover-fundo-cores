import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { DRACOLoader } from "three/examples/jsm/loaders/DRACOLoader.js";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";

const $ = (id) => document.getElementById(id);
const atlas = $("atlas");
const palco = $("palco");
const canvas = $("gl");
const movimentoQuery = matchMedia("(prefers-reduced-motion: reduce)");
const numero = new Intl.NumberFormat("pt-BR");
const estado = {
  modelos: [], atual: -1, cache: new Map(), promessas: new Map(),
  zoom: 1, zoomAlvo: 1, foco: false, entardecer: false,
  pausado: false, reduzido: movimentoQuery.matches,
  ultimaInteracao: performance.now(), transicao: null, serial: 0,
};
const HOME = new THREE.Quaternion().setFromEuler(new THREE.Euler(0.12, 0.75, 0, "YXZ"));
const limitar = (v, a, b) => Math.max(a, Math.min(b, v));
const suave = (dt, taxa) => estado.reduzido ? 1 : 1 - Math.exp(-dt * taxa);
const nomeBonito = (arquivo) => {
  const texto = arquivo.replace(/\.(glb|gltf)$/i, "").replace(/[-_]+/g, " ").trim();
  return texto.replace(/\b\p{L}/gu, (letra) => letra.toLocaleUpperCase("pt-BR"));
};
const icone = (nome) => `<svg aria-hidden="true"><use href="#i-${nome}"/></svg>`;

let renderer, cena, camera, ambiente, luzPrincipal, luzContorno, loader, draco;
let medidas = { w: 1, h: 1, cx: 0, cy: 0, px: 200, tx: 0, ty: 0, tpx: 200 };
let ultimoQuadro = performance.now();
let filaYaw = 0;
let resetando = false;
let giroVelocidade = { x: 0, y: 0 };
let dicaEscondida = false;
let dracoWrapper = "";
let dracoWasm = null;
const fetchOriginal = window.fetch.bind(window);

window.fetch = (recurso, opcoes) => {
  const url = String(recurso instanceof Request ? recurso.url : recurso);
  if (url.endsWith("draco_wasm_wrapper.js")) return Promise.resolve(new Response(dracoWrapper));
  if (url.endsWith("draco_decoder.wasm")) return Promise.resolve(new Response(dracoWasm));
  if (/^https?:/i.test(url)) return Promise.reject(new Error("Conexões externas são desativadas no visualizador."));
  return fetchOriginal(recurso, opcoes);
};

function api() {
  if (!window.pywebview?.api) throw new Error("A ponte com o aplicativo ainda não está pronta.");
  return window.pywebview.api;
}

function bytesDeBase64(base64) {
  const texto = atob(base64);
  const bytes = new Uint8Array(texto.length);
  for (let i = 0; i < texto.length; i++) bytes[i] = texto.charCodeAt(i);
  return bytes;
}

function base64DeBuffer(buffer) {
  const bytes = new Uint8Array(buffer);
  let texto = "";
  for (let i = 0; i < bytes.length; i += 32768) texto += String.fromCharCode(...bytes.subarray(i, i + 32768));
  return btoa(texto);
}

function mostrarAviso(texto) {
  $("aviso-texto").textContent = texto;
  $("aviso").hidden = false;
}

function esconderDica() {
  if (dicaEscondida) return;
  dicaEscondida = true;
  $("dica").classList.add("some");
}

function interagir() {
  estado.ultimaInteracao = performance.now();
  resetando = false;
  esconderDica();
}

function formatoTamanho(bytes) {
  if (bytes < 1024) return `${numero.format(bytes)} B`;
  if (bytes < 1048576) return `${(bytes / 1024).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} KB`;
  return `${(bytes / 1048576).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} MB`;
}

function miniatura(modelo, classe = "") {
  if (modelo.preview) {
    const img = document.createElement("img");
    img.src = modelo.preview;
    img.alt = "";
    img.width = 76;
    img.height = 76;
    if (classe) img.className = classe;
    return img;
  }
  const vazio = document.createElement("span");
  vazio.className = `miniatura-vazia ${classe}`.trim();
  vazio.innerHTML = icone("cubo");
  return vazio;
}

function renderizarCatalogo() {
  const filtro = $("busca").value.trim().toLocaleLowerCase("pt-BR");
  const lista = $("lista-modelos");
  const abas = $("abas");
  lista.replaceChildren();
  abas.replaceChildren();
  const visiveis = estado.modelos.filter((m) => m.nome.toLocaleLowerCase("pt-BR").includes(filtro));
  $("contagem").textContent = `${estado.modelos.length} ${estado.modelos.length === 1 ? "arquivo" : "arquivos"}`;
  if (!visiveis.length) {
    const vazio = document.createElement("p");
    vazio.className = "lista-vazia";
    vazio.textContent = estado.modelos.length ? "Nenhum modelo combina com a busca." : "Abra um arquivo .glb ou .gltf para começar.";
    lista.append(vazio);
  }
  for (const modelo of visiveis) {
    const indice = estado.modelos.indexOf(modelo);
    const item = document.createElement("button");
    item.type = "button";
    item.className = "modelo-item";
    item.setAttribute("aria-current", String(indice === estado.atual));
    item.append(miniatura(modelo));
    const texto = document.createElement("span");
    const forte = document.createElement("strong");
    forte.textContent = modelo.nome;
    const pequeno = document.createElement("small");
    pequeno.textContent = `${modelo.extensao} · ${formatoTamanho(modelo.bytes)}`;
    texto.append(forte, pequeno);
    item.append(texto);
    item.addEventListener("click", () => selecionar(indice));
    lista.append(item);
  }
  for (const [indice, modelo] of estado.modelos.entries()) {
    const aba = document.createElement("button");
    aba.type = "button";
    aba.className = "aba";
    aba.id = `aba-${indice}`;
    aba.role = "tab";
    aba.setAttribute("aria-selected", String(indice === estado.atual));
    aba.tabIndex = indice === estado.atual ? 0 : -1;
    aba.append(miniatura(modelo));
    const texto = document.createElement("span");
    const forte = document.createElement("strong");
    forte.textContent = modelo.nome;
    const pequeno = document.createElement("small");
    pequeno.textContent = modelo.extensao;
    texto.append(forte, pequeno);
    aba.append(texto);
    aba.addEventListener("click", () => selecionar(indice));
    aba.addEventListener("keydown", (evento) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(evento.key)) return;
      evento.preventDefault();
      const delta = evento.key === "ArrowLeft" ? -1 : evento.key === "ArrowRight" ? 1 : 0;
      const destino = evento.key === "Home" ? 0 : evento.key === "End" ? estado.modelos.length - 1 : (indice + delta + estado.modelos.length) % estado.modelos.length;
      selecionar(destino);
      $(`aba-${destino}`)?.focus({ preventScroll: true });
    });
    abas.append(aba);
  }
}

function atualizarSelecaoUI() {
  [...$("lista-modelos").children].forEach((item) => {
    if (!item.classList.contains("modelo-item")) return;
    item.setAttribute("aria-current", "false");
  });
  const modelo = estado.modelos[estado.atual];
  document.querySelectorAll(".modelo-item").forEach((item) => {
    const nome = item.querySelector("strong")?.textContent;
    item.setAttribute("aria-current", String(nome === modelo?.nome));
  });
  document.querySelectorAll(".aba").forEach((aba, i) => {
    aba.setAttribute("aria-selected", String(i === estado.atual));
    aba.tabIndex = i === estado.atual ? 0 : -1;
  });
  if (!modelo) return;
  document.querySelector(".destaque strong").textContent = modelo.nome;
  const imagem = $("destaque-imagem");
  imagem.src = modelo.preview || "";
  imagem.hidden = !modelo.preview;
  const lente = $("lente-imagem");
  lente.src = modelo.preview || "";
  lente.hidden = !modelo.preview;
  $("closeup").disabled = false;
}

async function animarFicha(modelo) {
  const ficha = $("ficha");
  if (!estado.reduzido && ficha.animate) {
    const saida = ficha.animate([{ opacity: 1, transform: "translateY(0)" }, { opacity: 0, transform: "translateY(-6px)" }], { duration: 180, easing: "ease-in", fill: "forwards" });
    await saida.finished.catch(() => {});
  }
  $("tipo").textContent = `${modelo.extensao} · arquivo local`;
  $("nome").textContent = modelo.nome;
  $("estado-etiqueta").textContent = modelo.erro ? "Prévia 2D" : "Pronto";
  $("descricao").textContent = modelo.erro
    ? "O modelo 3D não pôde ser carregado. A prévia PNG de mesmo nome está sendo exibida no palco."
    : "Modelo armazenado neste computador. Gire livremente, aproxime os detalhes ou mude a iluminação para examinar seus materiais.";
  $("dado-tamanho").textContent = formatoTamanho(modelo.bytes);
  $("dado-poligonos").textContent = modelo.info ? `${numero.format(modelo.info.triangulos)} triângulos` : "—";
  $("dado-dimensoes").textContent = modelo.info ? modelo.info.dimensoes : "—";
  $("dado-meshes").textContent = modelo.info ? `${numero.format(modelo.info.meshes)} · ${numero.format(modelo.info.vertices)} vértices` : "—";
  $("dado-autor").textContent = modelo.autor || "Não informado";
  $("dado-licenca").textContent = modelo.licenca || "Não informada";
  $("caminho").textContent = `modelos_3d/${modelo.id}`;
  $("legenda").textContent = modelo.erro ? "Uma prévia local do modelo." : "Um modelo, todos os ângulos.";
  if (!estado.reduzido && ficha.animate) {
    const filhos = [...ficha.children];
    filhos.forEach((filho, i) => filho.animate([
      { opacity: 0, transform: "translateY(12px)" },
      { opacity: 1, transform: "translateY(0)" },
    ], { duration: 560, delay: i * 45, easing: "cubic-bezier(.22,.8,.24,1)", fill: "both" }));
    ficha.animate([{ opacity: 1 }, { opacity: 1 }], { duration: 1, fill: "forwards" });
  }
}

function definirOpacidade(rig, valor, final = false) {
  for (const material of rig.userData.materiais) {
    material.opacity = valor * material.userData.opacidadeOriginal;
    if (!final) {
      material.transparent = true;
      material.depthWrite = valor > 0.85;
    } else {
      material.transparent = material.userData.transparenteOriginal;
      material.depthWrite = material.userData.depthWriteOriginal;
    }
    material.needsUpdate = true;
  }
}

function prepararRig(gltf, modelo) {
  const objeto = gltf.scene;
  const caixa = new THREE.Box3().setFromObject(objeto);
  const esfera = caixa.getBoundingSphere(new THREE.Sphere());
  const tamanho = caixa.getSize(new THREE.Vector3());
  let vertices = 0, triangulos = 0, meshes = 0;
  const materiais = new Set();
  objeto.traverse((filho) => {
    if (!filho.isMesh) return;
    meshes++;
    filho.frustumCulled = false;
    const geometria = filho.geometry;
    if (geometria.attributes.position) {
      vertices += geometria.attributes.position.count;
      triangulos += Math.floor((geometria.index?.count || geometria.attributes.position.count) / 3);
    }
    const lista = Array.isArray(filho.material) ? filho.material : [filho.material];
    for (const material of lista) {
      if (!material) continue;
      if (material.map) material.map.anisotropy = renderer.capabilities.getMaxAnisotropy();
      if (!material.userData.opacidadeOriginal) {
        material.userData.opacidadeOriginal = material.opacity;
        material.userData.transparenteOriginal = material.transparent;
        material.userData.depthWriteOriginal = material.depthWrite;
      }
      materiais.add(material);
    }
  });
  objeto.position.sub(esfera.center);
  const holder = new THREE.Group();
  holder.scale.setScalar(1 / Math.max(esfera.radius, 0.00001));
  holder.add(objeto);
  const spin = new THREE.Group();
  spin.quaternion.copy(HOME);
  spin.add(holder);
  const pivot = new THREE.Group();
  pivot.add(spin);
  pivot.visible = false;
  pivot.userData = { spin, holder, materiais: [...materiais], extraYaw: 0, entrada: null };
  cena.add(pivot);
  const dimensao = (n) => `${n.toLocaleString("pt-BR", { maximumFractionDigits: n < 1 ? 3 : 2 })} m`;
  modelo.info = {
    vertices, triangulos, meshes,
    dimensoes: `${dimensao(tamanho.x)} × ${dimensao(tamanho.y)} × ${dimensao(tamanho.z)}`,
    animacoes: gltf.animations.length,
  };
  return pivot;
}

async function carregar(modelo) {
  if (estado.cache.has(modelo.id)) return estado.cache.get(modelo.id);
  if (estado.promessas.has(modelo.id)) return estado.promessas.get(modelo.id);
  const promessa = (async () => {
    const resposta = await api().ler_modelo(modelo.id);
    if (resposta.erro) throw new Error(resposta.erro);
    if (resposta.preview) modelo.preview = resposta.preview;
    let dados;
    if (modelo.id.toLowerCase().endsWith(".gltf")) {
      const json = JSON.parse(new TextDecoder().decode(bytesDeBase64(resposta.dados)));
      for (const secao of ["buffers", "images"]) {
        for (const item of json[secao] || []) {
          const uri = item.uri;
          if (uri && resposta.recursos?.[uri]) {
            const bytes = bytesDeBase64(resposta.recursos[uri]);
            item.uri = URL.createObjectURL(new Blob([bytes]));
          }
        }
      }
      dados = JSON.stringify(json);
    } else {
      dados = bytesDeBase64(resposta.dados).buffer;
    }
    const gltf = await loader.parseAsync(dados, "");
    const rig = prepararRig(gltf, modelo);
    estado.cache.set(modelo.id, rig);
    modelo.erro = false;
    return rig;
  })();
  estado.promessas.set(modelo.id, promessa);
  try { return await promessa; }
  finally { estado.promessas.delete(modelo.id); }
}

function mostrarFallback(modelo) {
  for (const rig of estado.cache.values()) rig.visible = false;
  estado.transicao = null;
  palco.classList.remove("trocando");
  const imagem = $("fallback");
  if (modelo.preview) {
    imagem.src = modelo.preview;
    imagem.hidden = false;
    requestAnimationFrame(() => imagem.classList.add("visivel"));
  } else {
    imagem.hidden = true;
    mostrarAviso(`Não foi possível abrir ${modelo.nome}. Adicione um PNG com o mesmo nome para usar como prévia.`);
  }
}

async function capturarPrevia(modelo, rig) {
  if (modelo.preview || !renderer || rig !== estado.cache.get(modelo.id)) return;
  await new Promise((resolve) => setTimeout(resolve, estado.reduzido ? 50 : 750));
  if (estado.modelos[estado.atual] !== modelo || !rig.visible) return;
  renderer.render(cena, camera);
  const proporcao = canvas.width / medidas.w;
  const largura = Math.min(canvas.width, medidas.px * 2.8 * proporcao);
  const altura = Math.min(canvas.height, medidas.px * 2.35 * proporcao);
  const sx = limitar(medidas.cx * proporcao - largura / 2, 0, canvas.width - largura);
  const sy = limitar(medidas.cy * proporcao - altura / 2, 0, canvas.height - altura);
  const saida = document.createElement("canvas");
  saida.width = 360;
  saida.height = 280;
  saida.getContext("2d").drawImage(canvas, sx, sy, largura, altura, 0, 0, 360, 280);
  const data = saida.toDataURL("image/png");
  const resultado = await api().salvar_previa(modelo.id, data);
  if (resultado?.ok) {
    modelo.preview = data;
    atualizarSelecaoUI();
    renderizarCatalogo();
  }
}

async function selecionar(indice, inicial = false) {
  const modelo = estado.modelos[indice];
  if (!modelo || (indice === estado.atual && !inicial)) return;
  const serial = ++estado.serial;
  const anterior = estado.atual;
  const direcao = anterior < 0 ? 1 : Math.sign(indice - anterior) || 1;
  estado.atual = indice;
  estado.zoomAlvo = 1;
  filaYaw = 0;
  giroVelocidade = { x: 0, y: 0 };
  resetando = false;
  $("closeup").setAttribute("aria-pressed", "false");
  $("fallback").classList.remove("visivel");
  $("fallback").hidden = true;
  $("carregando").classList.add("visivel");
  atualizarSelecaoUI();
  const atualizarTexto = setTimeout(() => {
    if (serial === estado.serial) animarFicha(modelo);
  }, estado.reduzido ? 0 : 170);
  try {
    const novo = await carregar(modelo);
    if (serial !== estado.serial) return;
    $("carregando").classList.remove("visivel");
    const antigo = anterior >= 0 ? estado.cache.get(estado.modelos[anterior]?.id) : null;
    novo.visible = true;
    novo.userData.spin.quaternion.copy(HOME);
    novo.userData.extraYaw = 0;
    if (estado.reduzido) {
      for (const rig of estado.cache.values()) rig.visible = rig === novo;
      novo.scale.setScalar(1);
      novo.position.set(0, 0, 0);
      definirOpacidade(novo, 1, true);
    } else if (antigo && antigo !== novo) {
      palco.classList.add("trocando");
      antigo.visible = true;
      estado.transicao = { inicio: performance.now(), antigo, novo, direcao };
    } else {
      for (const rig of estado.cache.values()) if (rig !== novo) rig.visible = false;
      novo.userData.entrada = performance.now();
      novo.scale.setScalar(.88);
      novo.position.y = -.08;
      definirOpacidade(novo, 0);
    }
    renderizarCatalogo();
    $("dado-poligonos").textContent = `${numero.format(modelo.info.triangulos)} triângulos`;
    $("dado-dimensoes").textContent = modelo.info.dimensoes;
    $("dado-meshes").textContent = `${numero.format(modelo.info.meshes)} · ${numero.format(modelo.info.vertices)} vértices`;
    capturarPrevia(modelo, novo);
    const proximo = estado.modelos[(indice + 1) % estado.modelos.length];
    if (proximo && proximo !== modelo) carregar(proximo).catch(() => {});
  } catch (erro) {
    clearTimeout(atualizarTexto);
    if (serial !== estado.serial) return;
    console.error(erro);
    modelo.erro = true;
    $("carregando").classList.remove("visivel");
    mostrarFallback(modelo);
    animarFicha(modelo);
    if (!modelo.preview) mostrarAviso(`${modelo.nome}: ${erro.message || "formato não suportado"}.`);
  }
}

async function atualizarModelos(destino = null) {
  const resposta = await api().listar_modelos();
  estado.modelos = resposta.map((m) => ({ ...m, nome: m.nome || nomeBonito(m.id.split("/").pop()) }));
  estado.atual = -1;
  renderizarCatalogo();
  if (!estado.modelos.length) return;
  let indice = destino ? estado.modelos.findIndex((m) => m.id === destino) : -1;
  if (indice < 0) indice = Math.max(0, estado.modelos.findIndex((m) => m.id === "papagaio.glb"));
  await selecionar(indice, true);
}

function medir() {
  if (!renderer) return;
  const w = atlas.clientWidth, h = atlas.clientHeight;
  const r = palco.getBoundingClientRect();
  const a = atlas.getBoundingClientRect();
  medidas.w = w;
  medidas.h = h;
  medidas.tx = estado.foco ? w / 2 : r.left - a.left + r.width / 2;
  medidas.ty = estado.foco ? h * .5 : r.top - a.top + r.height * .44;
  medidas.tpx = estado.foco
    ? Math.min(w * .34, h * .6) * 1.16
    : Math.min(r.width * .5, r.height * .6) * 1.16;
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}

function girar(rig, dx, dy) {
  const k = Math.PI / Math.max(260, medidas.px * 1.6);
  const spin = rig.userData.spin;
  spin.quaternion.premultiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), dx * k));
  spin.quaternion.premultiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), dy * k));
}

function zoomPor(fator) {
  interagir();
  estado.zoomAlvo = limitar(estado.zoomAlvo * fator, .55, 3.4);
  $("closeup").setAttribute("aria-pressed", String(estado.zoomAlvo > 2.2));
}

function resetar() {
  interagir();
  resetando = true;
  estado.zoomAlvo = 1;
  filaYaw = 0;
  giroVelocidade = { x: 0, y: 0 };
  const rig = estado.cache.get(estado.modelos[estado.atual]?.id);
  if (rig) rig.userData.pitchAlvo = 0;
  $("closeup").setAttribute("aria-pressed", "false");
}

function alternarFoco() {
  interagir();
  estado.foco = !estado.foco;
  atlas.classList.toggle("foco", estado.foco);
  $("foco").setAttribute("aria-pressed", String(estado.foco));
  medir();
}

function alternarLuz() {
  interagir();
  estado.entardecer = !estado.entardecer;
  atlas.dataset.light = estado.entardecer ? "dusk" : "day";
  $("luz").setAttribute("aria-pressed", String(estado.entardecer));
  $("luz").querySelector("use").setAttribute("href", estado.entardecer ? "#i-lua" : "#i-sol");
}

function alternarPausa() {
  estado.pausado = !estado.pausado;
  $("pausa").setAttribute("aria-pressed", String(estado.pausado));
  $("pausa").setAttribute("aria-label", estado.pausado ? "Retomar balanço" : "Pausar balanço");
  $("pausa").querySelector("use").setAttribute("href", estado.pausado ? "#i-play" : "#i-pausa");
  estado.ultimaInteracao = performance.now();
}

function animar(agora) {
  requestAnimationFrame(animar);
  const dt = Math.min((agora - ultimoQuadro) / 1000, .05);
  ultimoQuadro = agora;
  if (!renderer || document.hidden || estado.online) return;
  const modelo = estado.modelos[estado.atual];
  const rig = modelo ? estado.cache.get(modelo.id) : null;
  const easingEnquadro = suave(dt, 7);
  medidas.cx += (medidas.tx - medidas.cx) * easingEnquadro;
  medidas.cy += (medidas.ty - medidas.cy) * easingEnquadro;
  medidas.px += (medidas.tpx - medidas.px) * easingEnquadro;
  estado.zoom += (estado.zoomAlvo - estado.zoom) * suave(dt, 6);
  camera.position.z = medidas.h / (2 * Math.tan(THREE.MathUtils.degToRad(13)) * Math.max(1, medidas.px) * estado.zoom);
  camera.setViewOffset(medidas.w, medidas.h, medidas.w / 2 - medidas.cx, medidas.h / 2 - medidas.cy, medidas.w, medidas.h);
  camera.lookAt(0, 0, 0);

  if (rig?.visible) {
    const spin = rig.userData.spin;
    if (filaYaw && !estado.reduzido) {
      const passo = filaYaw * (1 - Math.exp(-dt * 4.2));
      spin.quaternion.premultiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), passo));
      filaYaw -= passo;
    } else if (filaYaw) {
      spin.quaternion.premultiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), filaYaw));
      filaYaw = 0;
    }
    if (resetando) {
      spin.quaternion.slerp(HOME, suave(dt, 6));
      if (spin.quaternion.angleTo(HOME) < .001) {
        spin.quaternion.copy(HOME);
        resetando = false;
      }
    }
    if (!resetando && (Math.abs(giroVelocidade.x) + Math.abs(giroVelocidade.y)) > .02 && !estado.reduzido) {
      girar(rig, giroVelocidade.x * dt, giroVelocidade.y * dt);
      const decaimento = Math.exp(-dt * 4.5);
      giroVelocidade.x *= decaimento;
      giroVelocidade.y *= decaimento;
    }
  }

  if (estado.transicao) {
    const tr = estado.transicao;
    const t = limitar((agora - tr.inicio) / 780, 0, 1);
    const eSaida = t * t * t;
    const e = 1 - Math.pow(1 - t, 3);
    const back = 1 + 2.2 * Math.pow(t - 1, 3) + 1.2 * Math.pow(t - 1, 2);
    const slide = palco.clientWidth * .95 / Math.max(1, medidas.px);
    tr.antigo.scale.setScalar(Math.max(0, 1 - eSaida));
    tr.antigo.position.x = -tr.direcao * eSaida * slide;
    tr.antigo.userData.extraYaw = -tr.direcao * eSaida * 1.4;
    tr.novo.scale.setScalar(Math.max(.01, back * (.25 + .75 * e)));
    tr.novo.position.x = tr.direcao * (1 - e) * slide;
    tr.novo.userData.extraYaw = tr.direcao * (1 - e) * 1.6;
    if (t >= 1) {
      tr.antigo.visible = false;
      tr.antigo.scale.setScalar(1);
      tr.antigo.position.set(0, 0, 0);
      tr.antigo.userData.extraYaw = 0;
      tr.novo.scale.setScalar(1);
      tr.novo.position.set(0, 0, 0);
      tr.novo.userData.extraYaw = 0;
      estado.transicao = null;
      palco.classList.remove("trocando");
    }
  }

  for (const [id, item] of estado.cache) {
    if (!item.visible) continue;
    if (item.userData.entrada) {
      const t = limitar((agora - item.userData.entrada) / 700, 0, 1);
      const e = 1 - Math.pow(1 - t, 3);
      item.scale.setScalar(.88 + .12 * e);
      item.position.y = -.08 * (1 - e);
      definirOpacidade(item, e, t >= 1);
      if (t >= 1) item.userData.entrada = null;
    }
    const idleAlvo = !estado.pausado && !estado.reduzido && !estado.transicao && agora - estado.ultimaInteracao > 1800 ? 1 : 0;
    item.userData.idle = (item.userData.idle || 0) + (idleAlvo - (item.userData.idle || 0)) * suave(dt, .67);
    const idle = item.userData.idle;
    const t = agora / 1000;
    item.userData.holder.rotation.x += ((item.userData.pitchAlvo || 0) - item.userData.holder.rotation.x) * suave(dt, 6);
    item.rotation.y = item.userData.extraYaw + Math.sin(t * .55) * .16 * idle;
    item.rotation.x = Math.sin(t * .9) * .03 * idle;
    if (!item.userData.entrada && !estado.transicao) item.position.y = Math.sin(t * 1.3 + id.length) * .028 * idle;
  }

  const luzSuave = suave(dt, 4);
  const corPrincipal = new THREE.Color(estado.entardecer ? "#ffc98a" : "#fff4e2");
  luzPrincipal.color.lerp(corPrincipal, luzSuave);
  luzPrincipal.intensity += ((estado.entardecer ? 2.6 : 1.6) - luzPrincipal.intensity) * luzSuave;
  luzContorno.intensity += ((estado.entardecer ? 1.9 : .5) - luzContorno.intensity) * luzSuave;
  cena.environmentIntensity += ((estado.entardecer ? .28 : .95) - cena.environmentIntensity) * luzSuave;
  renderer.toneMappingExposure += ((estado.entardecer ? 1 : 1.05) - renderer.toneMappingExposure) * luzSuave;
  renderer.render(cena, camera);
}

function configurarPonteiro() {
  const ponteiros = new Map();
  let anterior = null;
  let distancia = 0;
  palco.addEventListener("pointerdown", (evento) => {
    if (evento.target.closest("button")) return;
    interagir();
    palco.setPointerCapture(evento.pointerId);
    ponteiros.set(evento.pointerId, { x: evento.clientX, y: evento.clientY });
    anterior = { x: evento.clientX, y: evento.clientY, t: performance.now() };
    giroVelocidade = { x: 0, y: 0 };
    if (ponteiros.size === 2) {
      const [a, b] = [...ponteiros.values()];
      distancia = Math.hypot(a.x - b.x, a.y - b.y);
    }
  });
  palco.addEventListener("pointermove", (evento) => {
    if (!ponteiros.has(evento.pointerId)) return;
    ponteiros.set(evento.pointerId, { x: evento.clientX, y: evento.clientY });
    interagir();
    const rig = estado.cache.get(estado.modelos[estado.atual]?.id);
    if (!rig) return;
    if (ponteiros.size === 2) {
      const [a, b] = [...ponteiros.values()];
      const nova = Math.hypot(a.x - b.x, a.y - b.y);
      if (distancia > 0) zoomPor(nova / distancia);
      distancia = nova;
      return;
    }
    const agora = performance.now();
    const dx = evento.clientX - anterior.x;
    const dy = evento.clientY - anterior.y;
    const dt = Math.max((agora - anterior.t) / 1000, .008);
    girar(rig, dx, dy);
    giroVelocidade.x = giroVelocidade.x * .55 + (dx / dt) * .45;
    giroVelocidade.y = giroVelocidade.y * .55 + (dy / dt) * .45;
    anterior = { x: evento.clientX, y: evento.clientY, t: agora };
  });
  const soltar = (evento) => {
    ponteiros.delete(evento.pointerId);
    if (ponteiros.size < 2) distancia = 0;
    if (!ponteiros.size) estado.ultimaInteracao = performance.now();
  };
  palco.addEventListener("pointerup", soltar);
  palco.addEventListener("pointercancel", soltar);
  palco.addEventListener("wheel", (evento) => {
    if (evento.target.closest("button")) return;
    evento.preventDefault();
    interagir();
    const fator = Math.exp(-evento.deltaY * (evento.ctrlKey ? .01 : .0016));
    estado.zoomAlvo = limitar(estado.zoomAlvo * fator, .55, 3.4);
  }, { passive: false });
  palco.addEventListener("dblclick", (evento) => {
    if (!evento.target.closest("button")) resetar();
  });
}

function configurarEventos() {
  $("zoom-mais").addEventListener("click", () => zoomPor(1.35));
  $("zoom-menos").addEventListener("click", () => zoomPor(1 / 1.35));
  $("girar-esquerda").addEventListener("click", () => { interagir(); filaYaw -= Math.PI / 2; });
  $("girar-direita").addEventListener("click", () => { interagir(); filaYaw += Math.PI / 2; });
  $("girar-360").addEventListener("click", () => { interagir(); filaYaw += Math.PI * 2; });
  $("resetar").addEventListener("click", resetar);
  $("foco").addEventListener("click", alternarFoco);
  $("luz").addEventListener("click", alternarLuz);
  $("pausa").addEventListener("click", alternarPausa);
  $("closeup").addEventListener("click", () => {
    const abrir = estado.zoomAlvo <= 2.2;
    estado.zoomAlvo = abrir ? 2.6 : 1;
    $("closeup").setAttribute("aria-pressed", String(abrir));
    interagir();
  });
  $("fechar-aviso").addEventListener("click", () => { $("aviso").hidden = true; });
  $("busca").addEventListener("input", renderizarCatalogo);
  palco.addEventListener("keydown", (evento) => {
    if (evento.target !== palco) return;
    const giros = { ArrowLeft: -Math.PI / 10, ArrowRight: Math.PI / 10 };
    const inclinacoes = { ArrowUp: -.18, ArrowDown: .18 };
    if (evento.key in giros) {
      evento.preventDefault();
      interagir();
      filaYaw += giros[evento.key];
    } else if (evento.key in inclinacoes) {
      evento.preventDefault();
      interagir();
      const rig = estado.cache.get(estado.modelos[estado.atual]?.id);
      if (rig) rig.userData.pitchAlvo = limitar((rig.userData.pitchAlvo || 0) + inclinacoes[evento.key], -.5, .5);
    } else if (["+", "=", "Add"].includes(evento.key)) { evento.preventDefault(); zoomPor(1.2); }
    else if (["-", "Subtract"].includes(evento.key)) { evento.preventDefault(); zoomPor(1 / 1.2); }
    else if (evento.key === "0") { evento.preventDefault(); resetar(); }
  });
  window.addEventListener("keydown", (evento) => {
    if (evento.target.matches("input")) return;
    if (evento.key === "Escape" && estado.foco) alternarFoco();
    if (evento.key.toLowerCase() === "f") alternarFoco();
    if (evento.key.toLowerCase() === "l") alternarLuz();
    if (evento.key.toLowerCase() === "p") alternarPausa();
  });
  movimentoQuery.addEventListener("change", (evento) => { estado.reduzido = evento.matches; });
  new ResizeObserver(medir).observe(atlas);
  new ResizeObserver(medir).observe(palco);

  let profundidade = 0;
  window.addEventListener("dragenter", (evento) => {
    evento.preventDefault();
    profundidade++;
    $("soltar").classList.add("visivel");
  });
  window.addEventListener("dragover", (evento) => { evento.preventDefault(); });
  window.addEventListener("dragleave", (evento) => {
    evento.preventDefault();
    profundidade = Math.max(0, profundidade - 1);
    if (!profundidade) $("soltar").classList.remove("visivel");
  });
  window.addEventListener("drop", async (evento) => {
    evento.preventDefault();
    profundidade = 0;
    $("soltar").classList.remove("visivel");
    const arquivos = [...evento.dataTransfer.files];
    if (!arquivos.length) return;
    $("carregando").classList.add("visivel");
    try {
      const pacote = [];
      for (const arquivo of arquivos) pacote.push({ nome: arquivo.name, dados: base64DeBuffer(await arquivo.arrayBuffer()) });
      const resultado = await api().importar_arquivos(pacote);
      if (resultado.erro) throw new Error(resultado.erro);
      await atualizarModelos(resultado.modelos?.[0]);
    } catch (erro) { mostrarAviso(erro.message || "Não foi possível importar os arquivos."); }
    finally { $("carregando").classList.remove("visivel"); }
  });
  $("abrir-modelo").addEventListener("click", async () => {
    try {
      const resultado = await api().abrir_modelo();
      if (resultado?.erro) throw new Error(resultado.erro);
      if (resultado?.modelos?.length) await atualizarModelos(resultado.modelos[0]);
    } catch (erro) { mostrarAviso(erro.message || "Não foi possível abrir o modelo."); }
  });
}

async function prepararDraco() {
  const [wrapper, wasm] = await Promise.all([
    api().ler_recurso("draco/draco_wasm_wrapper.js"),
    api().ler_recurso("draco/draco_decoder.wasm"),
  ]);
  dracoWrapper = new TextDecoder().decode(bytesDeBase64(wrapper));
  dracoWasm = bytesDeBase64(wasm);
  draco = new DRACOLoader();
  draco.setDecoderPath("draco/");
  draco.setWorkerLimit(2);
  loader = new GLTFLoader();
  loader.setDRACOLoader(draco);
  loader.setMeshoptDecoder(MeshoptDecoder);
}

function prepararCena() {
  renderer = new THREE.WebGLRenderer({ canvas, alpha: true, antialias: true, preserveDrawingBuffer: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 2));
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.toneMappingExposure = 1.05;
  renderer.setClearColor(0, 0);
  cena = new THREE.Scene();
  const pmrem = new THREE.PMREMGenerator(renderer);
  const quarto = new RoomEnvironment();
  ambiente = pmrem.fromScene(quarto, .04).texture;
  cena.environment = ambiente;
  cena.environmentIntensity = .95;
  quarto.dispose();
  pmrem.dispose();
  camera = new THREE.PerspectiveCamera(26, 1, .01, 1000);
  luzPrincipal = new THREE.DirectionalLight("#fff4e2", 1.6);
  luzPrincipal.position.set(2.5, 4, 5);
  luzContorno = new THREE.DirectionalLight("#bfd8ff", .5);
  luzContorno.position.set(-4, 2, -3);
  cena.add(luzPrincipal, luzContorno);
  medir();
  medidas.cx = medidas.tx;
  medidas.cy = medidas.ty;
  medidas.px = medidas.tpx;
  requestAnimationFrame(animar);
}

async function iniciar() {
  configurarEventos();
  configurarPonteiro();
  try {
    if (!window.pywebview?.api) await new Promise((resolve) => window.addEventListener("pywebviewready", resolve, { once: true }));
    await prepararDraco();
    prepararCena();
    await atualizarModelos();
  } catch (erro) {
    console.error(erro);
    $("carregando").classList.remove("visivel");
    mostrarAviso(`O visualizador não pôde ser iniciado: ${erro.stack || erro.message || erro}`);
  }
}

window.visualizador = { selecionar, resetar, alternarFoco, alternarLuz, atualizarModelos, mostrarAviso, estado };
iniciar();
