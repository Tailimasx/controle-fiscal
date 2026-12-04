// Tela "Painel": totais por situação e por responsável da competência (módulo ES).
import { api } from "./api.js";
import { recarregarAoMudar } from "./atualizacao.js";
import { avisarTelaCarregada } from "./eventos.js";
import { rotuloCompetencia, SITUACOES } from "./ui.js";

const ORDEM_SITUACOES = ["CONCLUIDO", "SEM_MOVIMENTO", "PENDENTE", "AGUARDANDO_CLIENTE", "ATRASADO"];

const $ = (id) => document.getElementById(id);
const filtros = $("filtros").elements;
const area = $("painel-area");
const vazio = $("painel-vazio");
const conteudo = $("painel-conteudo");

let usuarios = [];
let pedido = 0;

function cartao(situacao, quantidade, competencia, regime) {
  const info = SITUACOES[situacao];
  const consulta = new URLSearchParams({ competencia, situacao });
  if (regime) consulta.set("regime", regime);
  const link = document.createElement("a");
  link.className = `cartao cartao-${info.classe}`;
  link.href = `/lancamentos?${consulta}`;
  const numero = document.createElement("span");
  numero.className = "cartao-numero";
  numero.textContent = quantidade.toLocaleString("pt-BR");
  const rotulo = document.createElement("span");
  rotulo.className = "cartao-rotulo";
  rotulo.textContent = info.rotulo;
  link.append(numero, rotulo);
  const item = document.createElement("li");
  item.append(link);
  return item;
}

function celulaNumero(linha, texto, cabecalho = false) {
  const c = document.createElement(cabecalho ? "th" : "td");
  c.textContent = texto;
  c.className = "numero";
  if (cabecalho) c.scope = "col";
  linha.append(c);
}

function desenharTabela(dados) {
  const total = (totais) => ORDEM_SITUACOES.reduce((soma, s) => soma + totais[s], 0);
  const porId = new Map(dados.por_responsavel.map((l) => [l.responsavel_id, l]));
  // Linhas: usuários ativos (mesmo sem lançamentos), quem mais aparece na competência (ex.: inativo) e "Sem responsável".
  const conhecidos = new Set(usuarios.map((u) => u.id));
  const linhas = [
    ...usuarios.map((u) => ({ nome: u.nome, totais: porId.get(u.id)?.totais })),
    ...dados.por_responsavel.filter((l) => l.responsavel_id !== null && !conhecidos.has(l.responsavel_id))
      .map((l) => ({ nome: `${l.nome} (inativo)`, totais: l.totais })),
    { nome: "Sem responsável", totais: porId.get(null)?.totais },
  ].map((l) => ({ nome: l.nome, totais: l.totais ?? Object.fromEntries(ORDEM_SITUACOES.map((s) => [s, 0])) }));

  const cabecalho = document.createElement("tr");
  const quem = document.createElement("th");
  quem.scope = "col";
  quem.textContent = "Responsável";
  cabecalho.append(quem);
  for (const s of ORDEM_SITUACOES) celulaNumero(cabecalho, SITUACOES[s].rotulo, true);
  celulaNumero(cabecalho, "Total", true);
  $("por-responsavel").tHead.replaceChildren(cabecalho);

  $("por-responsavel").tBodies[0].replaceChildren(...linhas.map((l) => {
    const tr = document.createElement("tr");
    const nome = document.createElement("th");
    nome.scope = "row";
    nome.textContent = l.nome;
    tr.append(nome);
    for (const s of ORDEM_SITUACOES) celulaNumero(tr, l.totais[s]);
    celulaNumero(tr, total(l.totais));
    return tr;
  }));

  const rodape = document.createElement("tr");
  const rotulo = document.createElement("th");
  rotulo.scope = "row";
  rotulo.textContent = "Total";
  rodape.append(rotulo);
  for (const s of ORDEM_SITUACOES) celulaNumero(rodape, dados.totais[s]);
  celulaNumero(rodape, total(dados.totais));
  $("por-responsavel").tFoot.replaceChildren(rodape);
}

function salvarNaUrl() {
  const p = new URLSearchParams();
  for (const nome of ["competencia", "regime"]) if (filtros[nome].value) p.set(nome, filtros[nome].value);
  history.replaceState(null, "", `${location.pathname}?${p}`);
}

async function carregar() {
  if (!filtros.competencia.value) return;
  const numero = ++pedido;
  area.setAttribute("aria-busy", "true");
  const consulta = new URLSearchParams({ competencia: filtros.competencia.value });
  if (filtros.regime.value) consulta.set("regime", filtros.regime.value);
  let dados;
  try {
    dados = await api("GET", `/api/painel?${consulta}`);
  } catch {
    if (numero === pedido) area.setAttribute("aria-busy", "false");
    return;  // api.js já avisou
  }
  if (numero !== pedido) return;  // os filtros mudaram enquanto esta resposta vinha
  $("cartoes").replaceChildren(...ORDEM_SITUACOES.map((s) => cartao(s, dados.totais[s], dados.competencia, dados.regime)));
  desenharTabela(dados);
  area.setAttribute("aria-busy", "false");
}

async function iniciar() {
  const parametros = new URLSearchParams(location.search);
  let competencias;
  try {
    [competencias, usuarios] = await Promise.all([api("GET", "/api/competencias"), api("GET", "/api/usuarios")]);
  } catch {
    area.setAttribute("aria-busy", "false");
    return;  // api.js já avisou
  }
  if (!competencias.length) {
    conteudo.hidden = true;
    const h2 = document.createElement("h2");
    h2.textContent = "Ainda não há competências.";
    const p = document.createElement("p");
    p.textContent = "Importe a planilha de referência ou abra uma competência no Controle mensal.";
    vazio.replaceChildren(h2, p);
    vazio.hidden = false;
    area.setAttribute("aria-busy", "false");
    return;
  }
  filtros.competencia.replaceChildren(...competencias.map((c) => new Option(rotuloCompetencia(c), c)));
  filtros.competencia.value = competencias.includes(parametros.get("competencia")) ? parametros.get("competencia") : competencias[0];
  filtros.regime.value = parametros.get("regime") ?? "";
  salvarNaUrl();
  for (const nome of ["competencia", "regime"]) {
    filtros[nome].addEventListener("change", () => { salvarNaUrl(); carregar(); });
  }
  $("filtros").addEventListener("submit", (evento) => evento.preventDefault());
  // Lançamentos, obrigações (o vencimento muda o ATRASADO), importação e abertura de competência mudam os totais.
  recarregarAoMudar((e) => ["atividade", "tipo", "importacao", "carteira"].includes(e.entidade), carregar);
  await carregar();
  avisarTelaCarregada();
}

iniciar();
