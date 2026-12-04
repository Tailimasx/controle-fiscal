// Tela "Empresas": cadastro, edição no painel lateral e lançamentos de cada empresa (módulo ES).
import { api, formularioGuardado } from "./api.js";
import { recarregarAoMudar } from "./atualizacao.js";
import { carregar, enviarEdicao, semAlteracoes } from "./edicao.js";
import { avisarTelaCarregada } from "./eventos.js";
import { abrirPainelLateral, chipSituacao, fecharPainelLateral, formatarCnpj, formatarHora, mascararCnpj, mostrarErroCampo,
         rotuloCompetencia, toast } from "./ui.js";

const ESPERA_BUSCA_MS = 300;
const POR_PAGINA_LANCAMENTOS = 10;
const REGIMES = { SIMPLES: "Simples Nacional", PRESUMIDO_REAL: "Presumido/Real" };
const CAMPOS_TEXTO = ["codigo", "municipio", "insc_estadual", "insc_municipal", "perfil", "anexo", "observacao"];
const CAMPOS = ["razao_social", "regime_atual", "cnpj", ...CAMPOS_TEXTO, "ativo"];

const $ = (id) => document.getElementById(id);
const filtros = $("filtros").elements;
const area = $("lista-area");
const corpo = $("lista").tBodies[0];
const vazio = $("lista-vazia");

let empresas = [];
let aberto = null;  // painel: {registro (empresa carregada) | null, form, paginaLancamentos}
let pedidoLista = 0;

// ---------- campos do formulário ----------

// Valor do campo no formato da API (vazio → null; texto sem espaços nas pontas; CNPJ só com dígitos).
// Serve tanto para o que vem do formulário quanto para o registro carregado, para compará-los.
function normalizar(campo, valor) {
  if (campo === "ativo") return valor === true || valor === "true";
  if (valor === undefined || valor === null) return null;
  const texto = String(valor).replace(/\r\n/g, "\n").trim();  // o <textarea> sempre devolve "\n"
  if (campo === "cnpj") return texto.replace(/\D/g, "") || null;
  return texto || null;
}

function ler(form) {
  return Object.fromEntries(CAMPOS.map((campo) => [campo, normalizar(campo, form.elements[campo].value)]));
}

// O campo oculto `ativo` guarda "true"/"false"; o botão e o texto acompanham.
function mostrarEstadoAtivo(form, ativa) {
  form.elements.ativo.value = String(ativa);
  form.querySelector('[data-acao="alternar-ativo"]').textContent = ativa ? "Inativar" : "Reativar";
  form.querySelector(".empresa-situacao").textContent = ativa ? "Empresa ativa." : "Empresa inativa: não entra na carteira de meses novos.";
}

function preencher(form, valores) {
  const el = form.elements;
  for (const campo of ["razao_social", ...CAMPOS_TEXTO]) el[campo].value = valores[campo] ?? "";
  el.regime_atual.value = valores.regime_atual ?? "SIMPLES";
  el.cnpj.value = formatarCnpj(valores.cnpj);  // fora do padrão (dado antigo): como está, sem cortar
  mostrarEstadoAtivo(form, normalizar("ativo", valores.ativo ?? true));
}

const ESQUEMA = { nome: "cadastro", campos: CAMPOS, url: "/api/empresas", normalizar, ler, preencher };

// `registro`: empresa carregada (null = nova). CNPJ antigo fora do padrão não impede editar o resto:
// o tamanho só é exigido quando o CNPJ muda (sem mudança, ele nem é enviado).
function validar(form, valores, registro) {
  const cnpjMudou = valores.cnpj !== normalizar("cnpj", registro?.cnpj);
  const erros = {
    razao_social: valores.razao_social ? null : "Informe a razão social.",
    cnpj: cnpjMudou && valores.cnpj && valores.cnpj.length !== 14 ? "O CNPJ deve ter 14 dígitos." : null,
  };
  for (const [campo, mensagem] of Object.entries(erros)) mostrarErroCampo(form, campo, mensagem);
  const primeiro = Object.keys(erros).find((c) => erros[c]);
  if (primeiro) form.elements[primeiro].focus();
  return !primeiro;
}

// ---------- lista ----------

function linhaDe(e) {
  const tr = document.createElement("tr");
  tr.tabIndex = 0;
  tr.dataset.id = e.id;
  if (!e.ativo) tr.classList.add("linha-inativa");
  for (const texto of [e.razao_social, formatarCnpj(e.cnpj), e.codigo ?? "", e.municipio ?? "", REGIMES[e.regime_atual],
                       e.ativo ? "Sim" : "Não"]) {
    tr.insertCell().textContent = texto;
  }
  tr.cells[0].className = "celula-empresa";
  tr.cells[0].title = e.razao_social;
  return tr;
}

function marcarSelecionada() {
  for (const tr of corpo.rows) tr.classList.toggle("linha-selecionada", Number(tr.dataset.id) === aberto?.registro?.id);
}

function desenharLista() {
  corpo.replaceChildren(...empresas.map(linhaDe));
  marcarSelecionada();
  $("lista").parentElement.hidden = !empresas.length;
  vazio.hidden = Boolean(empresas.length);
  if (!empresas.length) {
    const h2 = document.createElement("h2");
    h2.textContent = "Nenhuma empresa encontrada.";
    const p = document.createElement("p");
    p.textContent = "Mude a busca ou os filtros, ou cadastre uma empresa nova.";
    vazio.replaceChildren(h2, p);
  }
  $("lista-total").textContent = `${empresas.length} ${empresas.length === 1 ? "empresa" : "empresas"}`;
}

function salvarFiltrosNaUrl() {
  const p = new URLSearchParams();
  for (const nome of ["q", "regime", "ativo"]) if (filtros[nome].value.trim()) p.set(nome, filtros[nome].value.trim());
  history.replaceState(null, "", `${location.pathname}?${p}`);
  return p;
}

/** Busca as empresas com os filtros de agora e redesenha (também chamada pelo tempo real). */
async function carregarLista() {
  const pedido = ++pedidoLista;
  area.setAttribute("aria-busy", "true");
  let dados;
  try {
    dados = await api("GET", `/api/empresas?${salvarFiltrosNaUrl()}`);
  } catch {
    if (pedido === pedidoLista) area.setAttribute("aria-busy", "false");
    return;  // api.js já avisou
  }
  if (pedido !== pedidoLista) return;  // os filtros mudaram enquanto esta resposta vinha
  empresas = dados;
  desenharLista();
  area.setAttribute("aria-busy", "false");
}

// ---------- painel lateral ----------

const ativo = (ctx) => aberto === ctx && ctx.form.isConnected;
const temAlteracoes = () => Boolean(aberto && ativo(aberto)
  && !semAlteracoes(ESQUEMA, ler(aberto.form), aberto.registro ?? { ativo: true, regime_atual: "SIMPLES" }));
const podeDescartar = () => !temAlteracoes() || confirm("Há alterações não salvas neste cadastro. Descartar?");

/** Faixa amarela do painel (texto null = esconde). */
function mostrarAlteracao(ctx, texto) {
  const faixa = ctx.form.closest(".lancamento").querySelector(".lancamento-alteracao");
  faixa.textContent = texto ?? "";
  faixa.hidden = !texto;
}

/** Abre o painel da empresa `registro` (null = empresa nova). */
function mostrarEmpresa(registro) {
  const conteudo = $("modelo-empresa").content.cloneNode(true).firstElementChild;
  const form = conteudo.querySelector("form");
  const ctx = { registro: null, form, paginaLancamentos: 1, pedidoLancamentos: 0 };
  conteudo.querySelector(".lancamento-contexto").textContent = registro ? "Cadastro da empresa" : "Novo cadastro";
  conteudo.querySelector(".lancamento-titulo").textContent = registro ? registro.razao_social : "Nova empresa";
  preencher(form, registro ?? {});
  for (const acao of ["alternar-ativo", "excluir"]) form.querySelector(`[data-acao="${acao}"]`).hidden = !registro;
  form.elements.cnpj.addEventListener("input", () => { form.elements.cnpj.value = mascararCnpj(form.elements.cnpj.value); });
  form.addEventListener("submit", (evento) => { evento.preventDefault(); salvar(ctx); });
  form.querySelector('[data-acao="alternar-ativo"]').addEventListener("click", () => alternarAtivo(ctx));
  const confirmacao = form.querySelector(".confirmar-exclusao");
  form.querySelector('[data-acao="excluir"]').addEventListener("click", () => {
    confirmacao.hidden = false;
    confirmacao.querySelector('[data-acao="cancelar-exclusao"]').focus();
  });
  confirmacao.querySelector('[data-acao="cancelar-exclusao"]').addEventListener("click", () => { confirmacao.hidden = true; });
  confirmacao.querySelector('[data-acao="confirmar-exclusao"]').addEventListener("click", () => excluir(ctx));
  for (const [acao, passo] of [["anterior", -1], ["proxima", 1]]) {
    conteudo.querySelector(`[data-acao="${acao}"]`).addEventListener("click", () => {
      ctx.paginaLancamentos += passo;
      carregarLancamentos(ctx);
    });
  }
  aberto = ctx;
  carregar(ctx, registro);
  marcarSelecionada();
  abrirPainelLateral(conteudo, {
    focoAoFechar: () => corpo.querySelector(".linha-selecionada"),
    aoFechar: () => { aberto = null; marcarSelecionada(); },
  });
  if (registro) carregarLancamentos(ctx);
  return form;
}

function abrir(registro) {
  if (aberto && ativo(aberto) && aberto.registro?.id === registro?.id) return;
  if (podeDescartar()) mostrarEmpresa(registro);
}

// ---------- lançamentos da empresa ----------

async function carregarLancamentos(ctx) {
  if (!ativo(ctx) || !ctx.registro) return;
  const secao = ctx.form.closest(".lancamento").querySelector(".empresa-lancamentos");
  const pedido = ++ctx.pedidoLancamentos;
  let dados;
  try {
    dados = await api("GET", `/api/atividades?empresa_id=${ctx.registro.id}&pagina=${ctx.paginaLancamentos}&por_pagina=${POR_PAGINA_LANCAMENTOS}`);
  } catch {
    return;  // api.js já avisou
  }
  if (!ativo(ctx) || pedido !== ctx.pedidoLancamentos) return;  // painel trocado ou outra página já pedida
  const paginas = Math.max(1, Math.ceil(dados.total / POR_PAGINA_LANCAMENTOS));
  if (ctx.paginaLancamentos > paginas) {
    ctx.paginaLancamentos = paginas;
    await carregarLancamentos(ctx);
    return;
  }
  secao.hidden = false;
  secao.querySelector(".empresa-lancamentos-vazio").hidden = Boolean(dados.total);
  secao.querySelector("table").hidden = secao.querySelector("nav").hidden = !dados.total;
  secao.querySelector("tbody").replaceChildren(...dados.itens.map((a) => {
    const tr = document.createElement("tr");
    tr.insertCell().textContent = rotuloCompetencia(a.competencia);
    tr.insertCell().textContent = a.tipo_nome;
    tr.insertCell().append(chipSituacao(a.situacao_exibida));
    const link = document.createElement("a");
    link.href = `/controle?${new URLSearchParams({ competencia: a.competencia, regime: a.regime, q: ctx.registro.cnpj || ctx.registro.razao_social })}`;  // o nome no mês pode ser outro
    link.textContent = "Abrir";
    link.setAttribute("aria-label", `Abrir ${a.tipo_nome} de ${rotuloCompetencia(a.competencia)} no controle mensal`);
    tr.insertCell().append(link);
    return tr;
  }));
  secao.querySelector(".empresa-lancamentos-pagina").textContent = `Página ${ctx.paginaLancamentos} de ${paginas} · ${dados.total} lançamentos`;
  secao.querySelector('[data-acao="anterior"]').disabled = ctx.paginaLancamentos <= 1;
  secao.querySelector('[data-acao="proxima"]').disabled = ctx.paginaLancamentos >= paginas;
}

// ---------- gravação ----------

// Liga o fluxo de gravação compartilhado (edicao.js) a esta tela.
const ganchos = {
  esquema: ESQUEMA,
  ativo,
  atualizar: carregarLista,
  aoSumir: async (ctx) => {  // 404: outra pessoa excluiu (api.js já avisou)
    if (ativo(ctx)) fecharPainelLateral();
    await carregarLista();
  },
  aoGravar: (ctx) => mostrarAlteracao(ctx, null),
  nomeDoValor: (campo, valor) => {  // tela de conflito: sem códigos internos
    if (campo === "regime_atual") return REGIMES[valor];
    return campo === "cnpj" ? formatarCnpj(valor) : undefined;
  },
};

async function salvar(ctx) {
  const valores = ler(ctx.form);
  if (!validar(ctx.form, valores, ctx.registro)) return;
  const botao = ctx.form.querySelector('button[type="submit"]');
  botao.disabled = true;
  try {
    if (ctx.registro) await enviarEdicao(ctx, valores, ganchos);
    else await criar(ctx, valores);
  } finally {
    botao.disabled = false;
  }
  if (ativo(ctx) && ctx.registro) {
    ctx.form.closest(".lancamento").querySelector(".lancamento-titulo").textContent = ctx.registro.razao_social;
  }
}

async function criar(ctx, valores) {
  const nova = Object.fromEntries(Object.entries(valores).filter(([, v]) => v !== null));
  let registro;
  try {
    registro = await api("POST", "/api/empresas", nova);  // 409 (CNPJ repetido) e 422: api.js já avisou
  } catch {
    return;
  }
  toast("sucesso", "Empresa cadastrada.");
  await carregarLista();
  if (ativo(ctx)) mostrarEmpresa(registro);
}

// Inativar/Reativar grava junto o que mais foi digitado. Se não gravar (cancelou o conflito, erro), volta o estado.
async function alternarAtivo(ctx) {
  const botao = ctx.form.querySelector('[data-acao="alternar-ativo"]');
  const campo = ctx.form.elements.ativo;
  botao.disabled = true;  // um segundo clique durante a gravação desfaria o primeiro
  campo.value = String(campo.value !== "true");
  try {
    await salvar(ctx);
  } finally {
    botao.disabled = false;
    if (ativo(ctx)) mostrarEstadoAtivo(ctx.form, ctx.registro.ativo);
  }
}

async function excluir(ctx) {
  const botao = ctx.form.querySelector('[data-acao="confirmar-exclusao"]');
  botao.disabled = true;
  try {
    await api("DELETE", `/api/empresas/${ctx.registro.id}?version=${ctx.registro.version}`);
  } catch (erro) {
    // 409 em texto ("Empresa possui lançamentos; inative-a em vez de excluir.") e 404: api.js já mostrou o toast
    botao.disabled = false;
    ctx.form.querySelector(".confirmar-exclusao").hidden = true;
    if (erro?.status === 404) await ganchos.aoSumir(ctx);
    else if (erro?.conflito) {
      toast("aviso", `${erro.conflito.mensagem} Nada foi excluído; confira os dados atuais.`);
      await carregarLista();
      const atual = empresas.find((e) => e.id === ctx.registro.id);
      if (atual && ativo(ctx)) mostrarEmpresa(atual);
    }
    return;
  }
  toast("sucesso", "Empresa excluída.");
  if (ativo(ctx)) fecharPainelLateral();
  await carregarLista();
}

// Mudança de outra pessoa na empresa aberta: só avisa; ao salvar o sistema junta ou mostra o conflito.
function avisarPainel(evento) {
  if (evento.entidade !== "empresa" || evento.proprio || !aberto || !ativo(aberto) || aberto.registro?.id !== evento.id) return;
  const excluida = evento.acao === "excluido";
  mostrarAlteracao(aberto, `${evento.por} ${excluida ? "excluiu" : "alterou"} esta empresa às ${formatarHora(evento.em)}.`
    + (excluida ? " O que está no formulário não foi gravado." : " Ao salvar, o sistema avisa se algum campo mudou nos dois lados."));
  if (excluida) for (const acao of ['button[type="submit"]', '[data-acao="excluir"]']) aberto.form.querySelector(acao).disabled = true;
}

// Depois de um novo login (sessão expirada), reabre o cadastro com o que a pessoa tinha digitado.
function restaurarFormulario() {
  const guardado = formularioGuardado("form-empresa");
  if (!guardado) return;
  let carregado = null;
  try { carregado = guardado._carregado ? JSON.parse(guardado._carregado) : null; } catch { return; }
  preencher(mostrarEmpresa(carregado), guardado);
  toast("info", "O que você tinha digitado foi recuperado. Confira e salve.");
}

// ---------- início ----------

function ligarEventos() {
  let espera = null;
  filtros.q.addEventListener("input", () => {
    clearTimeout(espera);
    espera = setTimeout(carregarLista, ESPERA_BUSCA_MS);
  });
  for (const nome of ["regime", "ativo"]) filtros[nome].addEventListener("change", carregarLista);
  $("filtros").addEventListener("submit", (evento) => evento.preventDefault());  // Enter na busca
  $("nova-empresa").addEventListener("click", () => abrir(null));
  corpo.addEventListener("click", (evento) => {
    const linha = evento.target.closest("tr[data-id]");
    const empresa = linha && empresas.find((e) => e.id === Number(linha.dataset.id));
    if (empresa) abrir(empresa);
  });
  corpo.addEventListener("keydown", (evento) => {
    if (evento.key === "Enter" || evento.key === " ") {
      evento.preventDefault();
      evento.target.closest("tr[data-id]")?.click();
    }
  });
  window.addEventListener("mudanca", ({ detail }) => avisarPainel(detail));
  // Empresas mudam a lista; lançamentos (e a importação) mudam a seção "Lançamentos da empresa" aberta.
  recarregarAoMudar((e) => ["empresa", "atividade", "importacao"].includes(e.entidade), () => {
    carregarLista();
    if (aberto) carregarLancamentos(aberto);
  });
}

async function iniciar() {
  const parametros = new URLSearchParams(location.search);
  filtros.q.value = parametros.get("q") ?? "";
  filtros.regime.value = parametros.get("regime") ?? "";
  filtros.ativo.value = parametros.get("ativo") ?? "";
  ligarEventos();
  await carregarLista();
  avisarTelaCarregada();
  restaurarFormulario();
}

iniciar();
