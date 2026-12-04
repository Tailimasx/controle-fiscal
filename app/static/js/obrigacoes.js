// Tela "Obrigações": dia de vencimento e situação (ativa) de cada tipo de obrigação, por regime (módulo ES).
import { api } from "./api.js";
import { recarregarAoMudar } from "./atualizacao.js";
import { avisarTelaCarregada } from "./eventos.js";
import { toast } from "./ui.js";

const $ = (id) => document.getElementById(id);
const seletor = $("filtro-regime");
const area = $("lista-area");
const corpo = $("lista").tBodies[0];
const vazio = $("lista-vazia");

const linhas = new Map();  // id do tipo → {tr, dia, ativa, botao, erro, base (tipo no servidor), visto (o que a pessoa viu)}
let pedido = 0;

/** Dia digitado: número 1–31, null (vazio) ou NaN (inválido). */
function lerDia(texto) {
  const t = texto.trim();
  if (!t) return null;
  const n = Number(t);
  return Number.isInteger(n) && n >= 1 && n <= 31 ? n : NaN;
}

// Como cada campo da API aparece no controle da linha.
const CONTROLES = {
  dia_vencimento: { ler: (l) => lerDia(l.dia.value), mostrar: (l, v) => { l.dia.value = v ?? ""; } },
  ativo: { ler: (l) => l.ativa.checked, mostrar: (l, v) => { l.ativa.checked = v; } },
};

/** Só o que a pessoa mexeu: o controle difere do que ela viu (e não do que há agora no servidor). */
function alteracoes(linha) {
  return Object.fromEntries(Object.entries(CONTROLES)
    .map(([campo, controle]) => [campo, controle.ler(linha)])
    .filter(([campo, valor]) => !Object.is(valor, linha.visto[campo])));
}

/** Recebe o tipo vindo do servidor: atualiza, campo a campo, os controles em que a pessoa não mexeu. */
function sincronizar(linha, tipo) {
  const mexidos = alteracoes(linha);
  linha.base = tipo;
  for (const [campo, controle] of Object.entries(CONTROLES)) {
    if (campo in mexidos) continue;
    controle.mostrar(linha, tipo[campo]);
    linha.visto[campo] = tipo[campo];
  }
  linha.tr.classList.toggle("linha-inativa", !tipo.ativo);
  linha.botao.disabled = !Object.keys(alteracoes(linha)).length;
}

function criarLinha(tipo) {
  const tr = document.createElement("tr");
  tr.insertCell().textContent = tipo.nome;

  const dia = document.createElement("input");
  dia.type = "number";
  dia.min = "1";
  dia.max = "31";
  dia.step = "1";
  dia.className = "entrada-dia";
  dia.id = `dia-${tipo.id}`;
  dia.setAttribute("aria-label", `Dia de vencimento de ${tipo.nome}`);
  dia.setAttribute("aria-describedby", `erro-dia-${tipo.id}`);
  const erro = document.createElement("p");
  erro.id = `erro-dia-${tipo.id}`;
  erro.className = "erro-campo";
  erro.hidden = true;
  tr.insertCell().append(dia, erro);

  const ativa = document.createElement("input");
  ativa.type = "checkbox";
  ativa.setAttribute("aria-label", `${tipo.nome} ativa`);
  tr.insertCell().append(ativa);

  const botao = document.createElement("button");
  botao.type = "button";
  botao.className = "botao botao-pequeno botao-primario";
  botao.textContent = "Salvar";
  botao.setAttribute("aria-label", `Salvar ${tipo.nome}`);
  tr.insertCell().append(botao);

  const linha = { tr, dia, ativa, botao, erro, base: tipo, visto: { dia_vencimento: tipo.dia_vencimento, ativo: tipo.ativo } };
  for (const [campo, controle] of Object.entries(CONTROLES)) controle.mostrar(linha, tipo[campo]);
  sincronizar(linha, tipo);
  const atualizarBotao = () => { botao.disabled = !Object.keys(alteracoes(linha)).length; };
  // Saiu do campo sem mudança (ex.: desfez o que digitou): passa a mostrar o valor atual do servidor.
  for (const entrada of [dia, ativa]) entrada.addEventListener("blur", () => sincronizar(linha, linha.base));
  dia.addEventListener("input", () => { dia.setAttribute("aria-invalid", "false"); erro.hidden = true; atualizarBotao(); });
  ativa.addEventListener("change", atualizarBotao);
  botao.addEventListener("click", () => salvar(linha));
  linhas.set(tipo.id, linha);
  return tr;
}

async function salvar(linha) {
  const corpoPut = alteracoes(linha);  // só o que a pessoa mudou: o resto pode ter mudado no servidor
  if (!Object.keys(corpoPut).length) return;
  if (Number.isNaN(corpoPut.dia_vencimento)) {
    linha.dia.setAttribute("aria-invalid", "true");
    linha.erro.textContent = "Informe um dia de 1 a 31, ou deixe vazio.";
    linha.erro.hidden = false;
    linha.dia.focus();
    return;
  }
  const entradas = [linha.dia, linha.ativa, linha.botao];
  for (const e of entradas) e.disabled = true;  // durante a gravação
  try {
    const tipo = await api("PUT", `/api/tipos/${linha.base.id}`, corpoPut);
    for (const campo of Object.keys(corpoPut)) linha.visto[campo] = CONTROLES[campo].ler(linha);  // gravado: não está mais pendente
    sincronizar(linha, tipo);
    toast("sucesso", `${tipo.nome} salva.`);
  } catch {
    // api.js já mostrou o motivo; o que foi digitado continua na linha
  } finally {
    for (const e of entradas) e.disabled = false;
    linha.botao.disabled = !Object.keys(alteracoes(linha)).length;
  }
}

/** Busca os tipos do regime. Campos em que a pessoa mexeu não são sobrescritos. */
async function carregar() {
  const numero = ++pedido;
  area.setAttribute("aria-busy", "true");
  let tipos;
  try {
    tipos = await api("GET", `/api/tipos?regime=${seletor.value}`);
  } catch {
    if (numero === pedido) area.setAttribute("aria-busy", "false");
    return;  // api.js já avisou
  }
  if (numero !== pedido) return;  // o regime mudou enquanto esta resposta vinha
  if (linhas.size === tipos.length && tipos.every((t) => linhas.has(t.id))) {
    for (const tipo of tipos) sincronizar(linhas.get(tipo.id), tipo);
  } else {  // outro regime, ou a lista mudou
    linhas.clear();
    corpo.replaceChildren(...tipos.map(criarLinha));
  }
  $("lista").parentElement.hidden = !tipos.length;
  vazio.hidden = Boolean(tipos.length);
  if (!tipos.length) {
    vazio.replaceChildren(Object.assign(document.createElement("h2"), { textContent: "Nenhuma obrigação neste regime." }));
  }
  area.setAttribute("aria-busy", "false");
}

async function iniciar() {
  const regime = new URLSearchParams(location.search).get("regime");
  if (["SIMPLES", "PRESUMIDO_REAL"].includes(regime)) seletor.value = regime;
  seletor.addEventListener("change", () => {
    history.replaceState(null, "", `${location.pathname}?regime=${seletor.value}`);
    carregar();
  });
  $("filtros").addEventListener("submit", (evento) => evento.preventDefault());
  recarregarAoMudar((e) => e.entidade === "tipo", carregar);
  await carregar();
  avisarTelaCarregada();
}

iniciar();
