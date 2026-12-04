// Tela "Lançamentos": consulta paginada com filtros, ordenação, exportação e edição no painel lateral (módulo ES).
import { api, formularioGuardado } from "./api.js";
import { recarregarAoMudar } from "./atualizacao.js";
import { avisarTelaCarregada } from "./eventos.js";
import { carregar, enviarEdicao, semAlteracoes } from "./edicao.js";
import { ESQUEMA_LANCAMENTO, excluirAtividade, ligarFormulario, mostrarOrigem, nomeParaConflito, preencherFormulario,
         preencherResponsavelDoForm, validar, valoresDoFormulario } from "./lancamento.js";
import { abrirPainelLateral, CANAIS, chipSituacao, fecharPainelLateral, formatarCnpj, formatarData, formatarHora,
         formatarMoeda, rotuloCompetencia, toast } from "./ui.js";

const POR_PAGINA = 50;
const REGIMES = { SIMPLES: "Simples Nacional", PRESUMIDO_REAL: "Presumido/Real" };
const ESPERA_BUSCA_MS = 300;

const $ = (id) => document.getElementById(id);
const form = $("filtros");
const filtros = form.elements;  // competencia, regime, q, tipo_id, situacao, responsavel_id, canal
const NOMES_FILTROS = ["competencia", "regime", "q", "tipo_id", "situacao", "responsavel_id", "canal"];
const area = $("lista-area");
const corpo = $("lista").tBodies[0];
const vazio = $("lista-vazia");

let itens = [];
let total = 0;
let pagina = 1;
let ordem = "";               // coluna da API, com "-" na frente se decrescente
let usuarios = [];
const nomes = new Map();      // id → nome (inclui inativos vistos nas linhas)
let aberto = null;            // painel: {registro (lançamento carregado), form}
let pedidoLista = 0;

// ---------- filtros, ordem e URL ----------

/** Filtros preenchidos, mais ordem e página, como parâmetros da API (`competencia` vazia = todas). */
function parametros(comPagina) {
  const p = new URLSearchParams();
  for (const nome of NOMES_FILTROS) if (filtros[nome].value.trim()) p.set(nome, filtros[nome].value.trim());
  if (ordem) p.set("ordem", ordem);
  if (comPagina && pagina > 1) p.set("pagina", pagina);
  return p;
}

function salvarNaUrl() {
  // A competência fica na URL mesmo vazia: sem ela, ao recarregar valeria a mais recente em vez de "Todas".
  const p = parametros(true);
  if (!p.has("competencia")) p.set("competencia", "");
  history.replaceState(null, "", `${location.pathname}?${p}`);
  // a exportação leva todos os filtros e a ordem (não a página)
  for (const formato of ["xlsx", "csv"]) {
    const exportar = parametros(false);
    exportar.set("formato", formato);
    $(`exportar-${formato}`).href = `/api/exportar/lancamentos?${exportar}`;
  }
}

function marcarOrdem() {
  for (const botao of document.querySelectorAll(".ordenar")) {
    const ativa = ordem.replace(/^-/, "") === botao.dataset.ordem;
    botao.parentElement.setAttribute("aria-sort", !ativa ? "none" : ordem.startsWith("-") ? "descending" : "ascending");
  }
}

function filtrar() {
  pagina = 1;
  salvarNaUrl();
  carregarLista();
}

function preencherFiltros(competencias, tipos, parametrosUrl) {
  filtros.competencia.replaceChildren(new Option("Todas", ""), ...competencias.map((c) => new Option(rotuloCompetencia(c), c)));
  const grupos = Object.entries(REGIMES).map(([regime, rotulo]) => {
    const grupo = document.createElement("optgroup");
    grupo.label = rotulo;
    grupo.append(...tipos.filter((t) => t.regime === regime).map((t) => new Option(t.nome, String(t.id))));
    return grupo;
  });
  filtros.tipo_id.replaceChildren(new Option("Todas", ""), ...grupos);
  filtros.responsavel_id.replaceChildren(new Option("Todos", ""), ...usuarios.map((u) => new Option(u.nome, String(u.id))));
  // Valores da URL; um valor que não existe mais na lista fica em "Todos" (o navegador ignora o inválido).
  for (const nome of NOMES_FILTROS) filtros[nome].value = parametrosUrl.get(nome) ?? "";
  if (!parametrosUrl.has("competencia")) filtros.competencia.value = competencias[0] ?? "";
}

// ---------- lista ----------

function mostrarVazio(titulo, texto) {
  const h2 = document.createElement("h2");
  h2.textContent = titulo;
  const p = document.createElement("p");
  p.textContent = texto;
  vazio.replaceChildren(h2, p);
  vazio.hidden = false;
}

function linhaDe(a) {
  const tr = document.createElement("tr");
  tr.tabIndex = 0;
  tr.dataset.id = a.id;
  const texto = (valor, classe) => {
    const td = tr.insertCell();
    td.textContent = valor;
    if (classe) td.className = classe;
    return td;
  };
  texto(a.empresa_nome, "celula-empresa").title = a.empresa_nome;
  texto(formatarCnpj(a.empresa_cnpj));
  texto(rotuloCompetencia(a.competencia));
  texto(a.tipo_nome);
  tr.insertCell().append(chipSituacao(a.situacao_exibida));
  texto(formatarData(a.data_conclusao));
  texto(formatarMoeda(a.valor), "numero");
  texto(formatarData(a.data_envio));
  texto(a.canal ? CANAIS[a.canal] : "");
  texto(a.responsavel_nome ?? "");
  texto(a.observacao ?? "", "celula-observacao").title = a.observacao ?? "";
  return tr;
}

function marcarSelecionada() {
  for (const tr of corpo.rows) tr.classList.toggle("linha-selecionada", Number(tr.dataset.id) === aberto?.registro?.id);
}

function desenharLista() {
  const paginas = Math.max(1, Math.ceil(total / POR_PAGINA));
  corpo.replaceChildren(...itens.map(linhaDe));
  marcarSelecionada();
  $("lista").parentElement.hidden = !itens.length;
  vazio.hidden = Boolean(itens.length);
  if (!itens.length) mostrarVazio("Nenhum lançamento encontrado.", "Mude os filtros ou use “Limpar filtros”.");
  $("lista-total").textContent = `${total.toLocaleString("pt-BR")} ${total === 1 ? "lançamento" : "lançamentos"}`;
  $("pagina-texto").textContent = `Página ${pagina} de ${paginas}`;
  $("pagina-anterior").disabled = pagina <= 1;
  $("pagina-proxima").disabled = pagina >= paginas;
  marcarOrdem();
}

/** Busca a página atual com os filtros de agora e redesenha (também chamada pelo tempo real). */
async function carregarLista() {
  const pedido = ++pedidoLista;
  area.setAttribute("aria-busy", "true");
  const p = parametros(false);
  p.set("pagina", pagina);
  p.set("por_pagina", POR_PAGINA);
  let dados;
  try {
    dados = await api("GET", `/api/atividades?${p}`);
  } catch {
    if (pedido === pedidoLista) area.setAttribute("aria-busy", "false");
    return;  // api.js já avisou
  }
  if (pedido !== pedidoLista) return;  // os filtros mudaram enquanto esta resposta vinha
  ({ itens, total } = dados);
  for (const a of itens) if (a.responsavel_id && a.responsavel_nome) nomes.set(a.responsavel_id, a.responsavel_nome);
  const ultima = Math.max(1, Math.ceil(total / POR_PAGINA));
  if (pagina > ultima) {  // a última página esvaziou (exclusões)
    pagina = ultima;
    salvarNaUrl();
    await carregarLista();
    return;
  }
  desenharLista();
  area.setAttribute("aria-busy", "false");
}

// ---------- painel lateral ----------

const ativo = (ctx) => aberto === ctx && ctx.form.isConnected;
const temAlteracoes = () => Boolean(aberto && ativo(aberto) && !semAlteracoes(ESQUEMA_LANCAMENTO, valoresDoFormulario(aberto.form), aberto.registro));
const podeDescartar = () => !temAlteracoes() || confirm("Há alterações não salvas neste lançamento. Descartar?");

/** Faixa amarela do painel (texto null = esconde). */
function mostrarAlteracao(ctx, texto) {
  const faixa = ctx.form.closest(".lancamento").querySelector(".lancamento-alteracao");
  faixa.textContent = texto ?? "";
  faixa.hidden = !texto;
}

function mostrarLancamento(atividade) {
  const conteudo = $("modelo-lancamento").content.cloneNode(true).firstElementChild;
  const formulario = conteudo.querySelector("form");
  const ctx = { registro: null, form: formulario };
  conteudo.querySelector(".lancamento-contexto").textContent = `${atividade.empresa_nome} · ${rotuloCompetencia(atividade.competencia)}`;
  conteudo.querySelector(".lancamento-titulo").textContent = atividade.tipo_nome;
  preencherResponsavelDoForm(formulario, atividade, usuarios, nomes);
  preencherFormulario(formulario, atividade);
  mostrarOrigem(conteudo, atividade);
  ligarFormulario(formulario, { aoSalvar: () => salvar(ctx), aoExcluir: () => excluir(ctx) });
  aberto = ctx;
  carregar(ctx, atividade);
  marcarSelecionada();
  abrirPainelLateral(conteudo, {
    focoAoFechar: () => corpo.querySelector(".linha-selecionada"),
    aoFechar: () => { aberto = null; marcarSelecionada(); },
  });
  return formulario;
}

function abrir(atividade) {
  if (aberto && ativo(aberto) && aberto.registro.id === atividade.id) return;
  if (podeDescartar()) mostrarLancamento(atividade);
}

// Liga o fluxo de gravação compartilhado (lancamento.js) a esta tela.
const ganchos = {
  esquema: ESQUEMA_LANCAMENTO,
  ativo,
  atualizar: carregarLista,
  aoSumir: async (ctx) => {  // 404: outra pessoa excluiu (api.js já avisou)
    if (ativo(ctx)) fecharPainelLateral();
    await carregarLista();
  },
  aoGravar: (ctx) => mostrarAlteracao(ctx, null),
  nomeDoValor: nomeParaConflito(nomes),
};

async function salvar(ctx) {
  const valores = valoresDoFormulario(ctx.form);
  if (!validar(ctx.form, valores)) return;
  const botao = ctx.form.querySelector('button[type="submit"]');
  botao.disabled = true;
  try {
    await enviarEdicao(ctx, valores, ganchos);
  } finally {
    botao.disabled = false;
  }
}

async function excluir(ctx) {
  const botao = ctx.form.querySelector('[data-acao="confirmar-exclusao"]');
  botao.disabled = true;
  const resultado = await excluirAtividade(ctx.registro);
  if (resultado !== "excluido") {
    botao.disabled = false;
    ctx.form.querySelector(".confirmar-exclusao").hidden = true;
    if (resultado === "sumiu") await ganchos.aoSumir(ctx);
    else if (resultado === "conflito") {
      // Alguém alterou depois que o painel abriu: mostra o registro atual antes de deixar excluir.
      await carregarLista();
      const atual = itens.find((a) => a.id === ctx.registro.id);
      if (atual && ativo(ctx)) mostrarLancamento(atual);
    }
    return;
  }
  if (ativo(ctx)) fecharPainelLateral();
  await carregarLista();
}

// Mudança de outra pessoa no lançamento aberto: só avisa; o que foi digitado fica, e ao salvar o sistema
// junta as alterações ou mostra o conflito por campo.
function avisarPainel(evento) {
  if (evento.entidade !== "atividade" || evento.proprio || !aberto || !ativo(aberto) || aberto.registro.id !== evento.id) return;
  const excluido = evento.acao === "excluido";
  mostrarAlteracao(aberto, `${evento.por} ${excluido ? "excluiu" : "alterou"} este lançamento às ${formatarHora(evento.em)}.`
    + (excluido ? " O que está no formulário não foi gravado." : " Ao salvar, o sistema avisa se algum campo mudou nos dois lados."));
  if (excluido) for (const acao of ['button[type="submit"]', '[data-acao="excluir"]']) aberto.form.querySelector(acao).disabled = true;
}

// Depois de um novo login (sessão expirada), reabre o lançamento com o que a pessoa tinha digitado.
function restaurarFormulario() {
  const guardado = formularioGuardado("form-lancamento");
  if (!guardado?._carregado) return;
  let carregado;
  try { carregado = JSON.parse(guardado._carregado); } catch { return; }
  const formulario = mostrarLancamento(carregado);
  preencherFormulario(formulario, guardado);
  formulario.elements.valor.value = guardado.valor ?? "";  // como foi digitado (mesmo se ainda inválido)
  toast("info", "O que você tinha digitado foi recuperado. Confira e salve.");
}

// ---------- início ----------

function ligarEventos() {
  for (const nome of NOMES_FILTROS) {
    if (nome === "q") continue;
    filtros[nome].addEventListener("change", filtrar);
  }
  let espera = null;
  filtros.q.addEventListener("input", () => {
    clearTimeout(espera);
    espera = setTimeout(filtrar, ESPERA_BUSCA_MS);
  });
  form.addEventListener("submit", (evento) => evento.preventDefault());  // Enter na busca
  $("limpar-filtros").addEventListener("click", () => {
    for (const nome of NOMES_FILTROS) filtros[nome].value = "";
    filtrar();
  });
  for (const botao of document.querySelectorAll(".ordenar")) {
    // asc → desc → ordem padrão da API (competência mais recente, empresa, obrigação)
    botao.addEventListener("click", () => {
      const coluna = botao.dataset.ordem;
      ordem = ordem === coluna ? `-${coluna}` : ordem === `-${coluna}` ? "" : coluna;
      filtrar();
    });
  }
  $("pagina-anterior").addEventListener("click", () => { pagina -= 1; salvarNaUrl(); carregarLista(); });
  $("pagina-proxima").addEventListener("click", () => { pagina += 1; salvarNaUrl(); carregarLista(); });
  corpo.addEventListener("click", (evento) => {
    const linha = evento.target.closest("tr[data-id]");
    const atividade = linha && itens.find((a) => a.id === Number(linha.dataset.id));
    if (atividade) abrir(atividade);
  });
  corpo.addEventListener("keydown", (evento) => {
    if (evento.key === "Enter" || evento.key === " ") {
      evento.preventDefault();
      evento.target.closest("tr[data-id]")?.click();
    }
  });
  window.addEventListener("mudanca", ({ detail }) => avisarPainel(detail));
  // Atividades, empresas (nome), obrigações (vencimento muda o ATRASADO) e importação mudam o que a lista mostra.
  recarregarAoMudar((e) => ["atividade", "empresa", "tipo", "importacao"].includes(e.entidade), carregarLista);
}

async function iniciar() {
  const parametrosUrl = new URLSearchParams(location.search);
  let competencias, tipos;
  try {
    [competencias, tipos, usuarios] = await Promise.all([api("GET", "/api/competencias"), api("GET", "/api/tipos"),
                                                         api("GET", "/api/usuarios")]);
  } catch {
    mostrarVazio("Não foi possível carregar a tela.", "Confira a conexão e recarregue a página.");
    area.setAttribute("aria-busy", "false");
    return;
  }
  for (const u of usuarios) nomes.set(u.id, u.nome);
  preencherFiltros(competencias, tipos, parametrosUrl);
  ordem = /^-?(competencia|empresa|tipo|situacao|valor|atualizado_em)$/.test(parametrosUrl.get("ordem") ?? "") ? parametrosUrl.get("ordem") : "";
  pagina = Math.max(1, Number.parseInt(parametrosUrl.get("pagina"), 10) || 1);
  salvarNaUrl();
  ligarEventos();
  await carregarLista();
  avisarTelaCarregada();
  restaurarFormulario();
}

iniciar();
