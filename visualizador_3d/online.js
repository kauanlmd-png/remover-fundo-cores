(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const painel = $("online");
  const grade = $("grade-online");
  const estado = $("estado-online");
  const reduzido = matchMedia("(prefers-reduced-motion: reduce)");
  const nomesFontes = { polyhaven: "Poly Haven", polypizza: "Poly Pizza", sketchfab: "Sketchfab", motionsites: "Motion Sites" };
  let itens = [];
  let selecionado = null;
  let cursor = null;
  let serial = 0;
  let carregando = false;
  let aberto = false;
  let debounce;
  let focoAnterior;

  const api = () => {
    if (!window.pywebview?.api) throw new Error("A ponte com o aplicativo ainda não está pronta.");
    return window.pywebview.api;
  };

  const observadorImagens = new IntersectionObserver((entradas, observer) => {
    for (const entrada of entradas) {
      if (!entrada.isIntersecting) continue;
      const imagem = entrada.target;
      observer.unobserve(imagem);
      carregarMiniatura(imagem);
    }
  }, { root: document.querySelector(".catalogo-online"), rootMargin: "320px" });

  const observadorPagina = new IntersectionObserver((entradas) => {
    if (aberto && entradas[0].isIntersecting && cursor && !carregando) buscar(false);
  }, { root: document.querySelector(".catalogo-online"), rootMargin: "180px" });
  observadorPagina.observe($("sentinela-online"));

  async function carregarMiniatura(imagem) {
    const area = imagem.closest(".card-imagem") || imagem.parentElement;
    const url = imagem.dataset.url;
    area.classList.remove("sem-miniatura", "carregada");
    if (!url) {
      area.classList.add("sem-miniatura");
      return;
    }
    const atual = imagem.dataset.url;
    const resposta = await api().miniatura_online(url).catch(() => ({}));
    if (imagem.dataset.url !== atual) return;
    if (resposta.dados) {
      imagem.src = resposta.dados;
      area.classList.add("carregada");
    } else {
      area.classList.add("sem-miniatura");
    }
  }

  function esqueleto() {
    estado.hidden = true;
    grade.replaceChildren();
    for (let i = 0; i < 12; i++) {
      const card = document.createElement("div");
      card.className = "card-esqueleto";
      card.innerHTML = '<div class="esqueleto-imagem"></div><div class="esqueleto-linha"></div><div class="esqueleto-linha curta"></div>';
      grade.append(card);
    }
  }

  function mensagem(titulo, texto, tentar = false) {
    grade.replaceChildren();
    estado.replaceChildren();
    estado.hidden = false;
    const conteudo = document.createElement("div");
    conteudo.className = "mensagem-online";
    const icone = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    icone.setAttribute("aria-hidden", "true");
    const uso = document.createElementNS("http://www.w3.org/2000/svg", "use");
    uso.setAttribute("href", "#i-cubo");
    icone.append(uso);
    const h2 = document.createElement("h2");
    h2.textContent = titulo;
    const p = document.createElement("p");
    p.textContent = texto;
    conteudo.append(icone, h2, p);
    if (tentar) {
      const botao = document.createElement("button");
      botao.className = "botao-tentar";
      botao.textContent = "Tentar novamente";
      botao.addEventListener("click", () => buscar(true));
      conteudo.append(botao);
    }
    estado.append(conteudo);
  }

  function cartao(item, indice) {
    const botao = document.createElement("button");
    botao.type = "button";
    botao.className = "card-online";
    botao.setAttribute("aria-label", `Ver ${item.nome}, de ${item.autor}`);
    botao.addEventListener("click", () => selecionar(item, botao));
    const area = document.createElement("span");
    area.className = "card-imagem";
    const imagem = document.createElement("img");
    imagem.alt = "";
    imagem.loading = "lazy";
    imagem.dataset.url = item.miniatura || "";
    area.append(imagem);
    const licenca = document.createElement("span");
    licenca.className = "card-licenca";
    licenca.textContent = item.licenca;
    area.append(licenca);
    const texto = document.createElement("span");
    texto.className = "card-texto";
    const nome = document.createElement("strong");
    nome.textContent = item.nome;
    const autor = document.createElement("small");
    autor.textContent = item.autor || "Autor não informado";
    texto.append(nome, autor);
    const marca = document.createElement("span");
    marca.className = "card-fonte";
    marca.textContent = nomesFontes[item.fonte] || item.fonte;
    botao.append(area, texto, marca);
    botao.style.setProperty("--ordem", indice % 24);
    observadorImagens.observe(imagem);
    return botao;
  }

  async function buscar(reiniciar = true) {
    if (carregando) {
      if (reiniciar) {
        clearTimeout(debounce);
        debounce = setTimeout(() => buscar(true), 120);
      }
      return;
    }
    carregando = true;
    const chamada = ++serial;
    if (reiniciar) {
      cursor = null;
      itens = [];
      esqueleto();
      selecionado = null;
      mostrarDetalhe(null);
    }
    $("resultado-online").textContent = "Descobrindo modelos…";
    const resposta = await api().explorar_online(
      $("fonte-online").value,
      $("busca-online").value.trim(),
      $("categoria-online").value,
      reiniciar ? null : cursor,
    ).catch(() => ({ erro: "Não foi possível conectar. Verifique a internet; seus modelos locais continuam disponíveis." }));
    carregando = false;
    if (chamada !== serial || !aberto) return;
    if (resposta.erro) {
      mensagem("A coleção está fora de alcance.", resposta.erro, true);
      $("resultado-online").textContent = "Catálogo local preservado";
      return;
    }
    cursor = resposta.proximo;
    itens.push(...resposta.itens);
    if (!itens.length) {
      mensagem("Nenhum modelo por aqui.", "Tente uma busca mais ampla ou escolha outra categoria.");
      $("resultado-online").textContent = "Nenhum resultado";
      return;
    }
    if (reiniciar) grade.replaceChildren();
    estado.hidden = true;
    resposta.itens.forEach((item, i) => grade.append(cartao(item, itens.length - resposta.itens.length + i)));
    const total = typeof resposta.total === "number" ? ` de ${new Intl.NumberFormat("pt-BR").format(resposta.total)}` : "";
    $("resultado-online").textContent = `${itens.length}${total} modelos`;
    if (!selecionado && itens.length) selecionar(itens[0], grade.querySelector(".card-online"));
  }

  function mostrarDetalhe(item) {
    $("detalhe-vazio").hidden = !!item;
    $("detalhe-preenchido").hidden = !item;
    if (!item) return;
    $("online-fonte").textContent = nomesFontes[item.fonte] || item.fonte;
    $("online-nome").textContent = item.nome;
    $("online-categoria").textContent = item.categoria || "Modelo 3D";
    $("online-autor").textContent = item.autor || "Não informado";
    $("online-licenca").textContent = item.licenca || "Consulte a fonte";
    const atribuicao = /by/i.test(item.licenca || "");
    $("online-licenca-ajuda").textContent = atribuicao ? "Mantenha o nome do autor ao compartilhar ou publicar." : "A licença fica registrada junto ao modelo baixado.";
    const imagem = $("preview-online-imagem");
    imagem.src = "";
    imagem.dataset.url = item.miniatura || "";
    if (item.miniatura) carregarMiniatura(imagem);
    const botao = $("baixar-online");
    const externo = $("abrir-externo-online");
    const baixavel = Boolean(item.download);
    botao.hidden = !baixavel;
    externo.hidden = !item.url;
    $("nota-download-online").hidden = !baixavel;
    if (baixavel) botao.querySelector("span").textContent = "Baixar para meus modelos";
    if (externo.hidden) externo.disabled = true;
    if (!reduzido.matches) {
      $("detalhe-preenchido").animate([
        { opacity: 0, transform: "translateX(16px)" },
        { opacity: 1, transform: "translateX(0)" },
      ], { duration: 460, easing: "cubic-bezier(.22,.8,.24,1)" });
    }
  }

  function selecionar(item, botao) {
    selecionado = item;
    grade.querySelectorAll(".card-online").forEach((card) => {
      const atual = card === botao;
      card.classList.toggle("selecionado", atual);
      card.setAttribute("aria-pressed", String(atual));
    });
    mostrarDetalhe(item);
  }

  async function baixar() {
    if (!selecionado || $("baixar-online").disabled) return;
    const botao = $("baixar-online");
    botao.disabled = true;
    botao.classList.add("baixando");
    botao.querySelector("span").textContent = "Baixando e preparando…";
    const resposta = await api().baixar_online(selecionado).catch(() => ({ erro: "A conexão foi interrompida. Tente novamente." }));
    botao.classList.remove("baixando");
    if (resposta.erro) {
      botao.disabled = false;
      botao.querySelector("span").textContent = "Tentar baixar novamente";
      window.visualizador.mostrarAviso(resposta.erro);
      return;
    }
    botao.querySelector("span").textContent = resposta.existente ? "Já está nos seus modelos" : "Modelo salvo. Abrindo…";
    await window.visualizador.atualizarModelos(resposta.id);
    fechar();
  }

  async function abrir() {
    if (aberto) return;
    aberto = true;
    focoAnterior = document.activeElement;
    window.visualizador.estado.online = true;
    painel.hidden = false;
    requestAnimationFrame(() => painel.classList.add("visivel"));
    document.body.classList.add("online-aberto");
    $("fechar-online").focus({ preventScroll: true });
    try {
      const resposta = await api().fontes_online();
      const select = $("fonte-online");
      select.replaceChildren();
      for (const fonte of resposta.fontes) {
        const opcao = document.createElement("option");
        opcao.value = fonte.id;
        opcao.textContent = fonte.nome;
        select.append(opcao);
      }
      buscar(true);
    } catch (erro) {
      mensagem("A coleção está fora de alcance.", erro.message, true);
    }
  }

  function fechar() {
    if (!aberto) return;
    aberto = false;
    serial++;
    carregando = false;
    painel.classList.remove("visivel");
    document.body.classList.remove("online-aberto");
    window.visualizador.estado.online = false;
    const terminar = () => { painel.hidden = true; };
    if (reduzido.matches) terminar();
    else setTimeout(terminar, 420);
    focoAnterior?.focus({ preventScroll: true });
  }

  $("abrir-online").addEventListener("click", abrir);
  $("abrir-online-compacto").addEventListener("click", abrir);
  $("fechar-online").addEventListener("click", fechar);
  $("baixar-online").addEventListener("click", baixar);
  $("busca-online").addEventListener("input", () => {
    clearTimeout(debounce);
    debounce = setTimeout(() => buscar(true), 380);
  });
  $("fonte-online").addEventListener("change", () => buscar(true));
  $("categoria-online").addEventListener("change", () => buscar(true));
  document.addEventListener("keydown", (evento) => {
    if (!aberto) return;
    if (evento.key === "Escape") {
      evento.preventDefault();
      evento.stopImmediatePropagation();
      fechar();
    }
    if (evento.key === "Tab") {
      const focos = [...painel.querySelectorAll("button:not(:disabled), input, select")].filter((el) => el.offsetParent !== null);
      const primeiro = focos[0], ultimo = focos[focos.length - 1];
      if (evento.shiftKey && document.activeElement === primeiro) { evento.preventDefault(); ultimo?.focus(); }
      else if (!evento.shiftKey && document.activeElement === ultimo) { evento.preventDefault(); primeiro?.focus(); }
    }
  }, true);
  document.addEventListener("pywebviewready", () => {
    if (aberto && !$("fonte-online").options.length) aberto = false, abrir();
  });
})();
