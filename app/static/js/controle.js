// Tela "Controle mensal": matriz empresas × obrigações e painel lateral de lançamento (módulo ES).
import { api, formularioGuardado } from "./api.js";
import { abrirPainelLateral, CANAIS, chipSituacao, fecharPainelLateral, formatarData, formatarMoeda, lerMoeda,
         mostrarConflito, ROTULOS_CAMPOS, SITUACOES, toast } from "./ui.js";

const CAMPOS = ["situacao", "data_conclusao", "valor", "data_envio", "canal", "responsavel_id", "observacao"];
// Situação que dá a cor da célula quando há várias atividades: a que mais pede atenção.
const PRIORIDADE = ["ATRASADO", "PENDENTE", "AGUARDANDO_CLIENTE", "CONCLUIDO", "SEM_MOVIMENTO"];
const ORDEM_TOTAIS = ["CONCLUIDO", "SEM_MOVIMENTO", "PENDENTE", "AGUARDANDO_CLIENTE", "ATRASADO"];
const ICONES_CANAL = { EMAIL: "✉", WHATSAPP: "☎", EMAIL_WHATSAPP: "✉☎", OUTRO: "↗" };

const $ = (id) => document.getElementById(id);
const filtros = {
  competencia: $("filtro-competencia"), regime: $("filtro-regime"), q: $("filtro-empresa"),
  situacao: $("filtro-situacao"), responsavel: $("filtro-responsavel"),
};
const area = $("matriz-area");
const tabela = $("matriz");
const rolagem = tabela.parentElement;
const vazio = $("matriz-vazia");
const rodape = $("matriz-rodape");
const USUARIO_ID = Number(area.dataset.usuarioId);

let matriz = null;            // última resposta de /api/matriz
let usuarios = [];            // ativos, para o select Responsável
const nomes = new Map();      // id → nome (inclui inativos vistos na matriz, ex.: Importação)
let selecionada = null;       // {empresaId, tipoId}
let aberto = null;            // painel: {empresaId, tipoId, atividade (registro carregado) | null, form}
let pedidoMatriz = 0;

// ---------- utilitários ----------

const rotuloCompetencia = (c) => `${c.slice(5, 7)}/${c.slice(0, 4)}`;
const normalizarTexto = (t) => String(t ?? "").normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();

function mesSeguinte(c) {
  const ano = Number(c.slice(0, 4));
  const mes = Number(c.slice(5, 7));
  return mes === 12 ? `${ano + 1}-01` : `${ano}-${String(mes + 1).padStart(2, "0")}`;
}

function mesAtual() {
  const hoje = new Date();
  return `${hoje.getFullYear()}-${String(hoje.getMonth() + 1).padStart(2, "0")}`;
}

const linhaDa = (empresaId) => matriz?.linhas.find((l) => l.empresa.id === empresaId);
const tipoDo = (tipoId) => matriz?.tipos.find((t) => t.id === tipoId);
const atividadesDa = (empresaId, tipoId) => linhaDa(empresaId)?.celulas[String(tipoId)] ?? [];

function representante(atividades) {
  return [...atividades].sort((a, b) =>
    PRIORIDADE.indexOf(a.situacao_exibida) - PRIORIDADE.indexOf(b.situacao_exibida))[0];
}

function resumoAtividade(a) {
  const partes = [SITUACOES[a.situacao_exibida]?.rotulo ?? a.situacao_exibida];
  if (a.valor !== null) partes.push(`R$ ${formatarMoeda(a.valor)}`);
  if (a.data_conclusao) partes.push(`concluído em ${formatarData(a.data_conclusao)}`);
  if (a.data_envio) partes.push(`enviado em ${formatarData(a.data_envio)}${a.canal ? ` por ${CANAIS[a.canal]}` : ""}`);
  else if (a.canal) partes.push(`canal ${CANAIS[a.canal]}`);
  if (a.observacao) partes.push(a.observacao);
  return partes.join(" · ");
}

// Texto curto da célula: valor, senão data de conclusão (dd/mm), senão "S/M".
function textoCurto(a) {
  if (a.valor !== null) return formatarMoeda(a.valor);
  if (a.data_conclusao) return formatarData(a.data_conclusao).slice(0, 5);
  if (a.situacao === "SEM_MOVIMENTO") return "S/M";
  return "";
}

// ---------- filtros e URL ----------

function salvarFiltrosNaUrl() {
  const parametros = new URLSearchParams();
  for (const [nome, campo] of Object.entries(filtros)) {
    if (campo.value.trim()) parametros.set(nome, campo.value.trim());
  }
  history.replaceState(null, "", `${location.pathname}?${parametros}`);
  $("botao-exportar").href = `/api/exportar/matriz?competencia=${filtros.competencia.value}&regime=${filtros.regime.value}`;
}

function preencherCompetencias(competencias, escolhida) {
  // Além dos meses com carteira, o mês seguinte ao mais recente: é por ele que se abre um mês novo.
  const opcoes = new Set(competencias);
  opcoes.add(competencias.length ? mesSeguinte(competencias[0]) : mesAtual());
  if (escolhida) opcoes.add(escolhida);
  filtros.competencia.replaceChildren(...[...opcoes].sort().reverse().map((c) =>
    new Option(competencias.includes(c) ? rotuloCompetencia(c) : `${rotuloCompetencia(c)} (não aberta)`, c)));
  filtros.competencia.value = escolhida && opcoes.has(escolhida) ? escolhida : (competencias[0] ?? mesAtual());
}

function preencherResponsaveis(escolhido) {
  filtros.responsavel.replaceChildren(new Option("Todos", ""),
    ...usuarios.map((u) => new Option(u.nome, String(u.id))));
  filtros.responsavel.value = usuarios.some((u) => String(u.id) === escolhido) ? escolhido : "";
}

// ---------- matriz ----------

function mostrarVazio(titulo, texto, botao) {
  const h2 = document.createElement("h2");
  h2.textContent = titulo;
  const p = document.createElement("p");
  p.textContent = texto;
  vazio.replaceChildren(h2, p, ...(botao ? [botao] : []));
  vazio.hidden = false;
}

function preencherCelula(td, linha, tipo) {
  const atividades = linha.celulas[String(tipo.id)] ?? [];
  td.className = "celula";
  td.replaceChildren();
  delete td.dataset.situacao;
  if (!atividades.length) {
    td.classList.add("celula-vazia");
    td.title = `${linha.empresa.razao_social} · ${tipo.nome}: sem lançamento. Clique para lançar.`;
    return;
  }
  const principal = representante(atividades);
  td.dataset.situacao = principal.situacao_exibida;
  td.classList.add(`celula-${SITUACOES[principal.situacao_exibida]?.classe ?? "sem-movimento"}`);
  const conteudo = document.createElement("span");
  conteudo.className = "celula-conteudo";
  const texto = document.createElement("span");
  texto.textContent = textoCurto(principal);
  conteudo.append(texto);
  if (principal.canal) {
    const canal = document.createElement("span");
    canal.className = "celula-canal";
    canal.textContent = ICONES_CANAL[principal.canal];
    conteudo.append(canal);
  }
  if (atividades.length > 1) {
    const contador = document.createElement("span");
    contador.className = "celula-contador";
    contador.textContent = `×${atividades.length}`;
    conteudo.append(contador);
  }
  td.append(conteudo);
  td.title = [`${linha.empresa.razao_social} · ${tipo.nome}`, ...atividades.map(resumoAtividade)].join("\n");
}

function desenharMatriz() {
  vazio.hidden = true;
  rodape.replaceChildren();
  if (!matriz.aberta || !matriz.linhas.length) rolagem.hidden = true;
  if (!matriz.aberta) {
    const rotulo = rotuloCompetencia(matriz.competencia);
    const botao = document.createElement("button");
    botao.type = "button";
    botao.className = "botao botao-primario";
    botao.textContent = `Abrir competência ${rotulo}`;
    botao.addEventListener("click", () => abrirCompetencia(botao, matriz.competencia));
    mostrarVazio(`A competência ${rotulo} ainda não foi aberta.`,
      "Abrir a competência cria a carteira do mês copiando as empresas ativas do mês anterior, como se copiava a aba da planilha.",
      botao);
    return;
  }
  if (!matriz.linhas.length) {
    mostrarVazio(`Nenhuma empresa do regime ${filtros.regime.selectedOptions[0].text} em ${rotuloCompetencia(matriz.competencia)}.`,
      "Troque o regime ou a competência nos filtros acima.");
    return;
  }

  const cabecalho = tabela.createTHead();
  cabecalho.replaceChildren();
  const linhaTopo = cabecalho.insertRow();
  const canto = document.createElement("th");
  canto.scope = "col";
  canto.className = "coluna-empresa";
  canto.textContent = "Empresa";
  linhaTopo.append(canto);
  for (const tipo of matriz.tipos) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = tipo.nome;
    th.title = tipo.nome;
    linhaTopo.append(th);
  }

  const corpo = document.createElement("tbody");
  for (const linha of matriz.linhas) {
    const tr = corpo.insertRow();
    tr.dataset.empresa = linha.empresa.id;
    const th = document.createElement("th");
    th.scope = "row";
    th.className = "coluna-empresa";
    th.textContent = linha.empresa.razao_social;
    th.title = [linha.empresa.razao_social, linha.empresa.cnpj && `CNPJ ${linha.empresa.cnpj}`,
                linha.empresa.municipio].filter(Boolean).join(" · ");
    tr.append(th);
    for (const tipo of matriz.tipos) {
      const td = tr.insertCell();
      td.tabIndex = 0;
      td.dataset.empresa = linha.empresa.id;
      td.dataset.tipo = tipo.id;
      preencherCelula(td, linha, tipo);
    }
  }
  tabela.tBodies[0]?.remove();
  tabela.append(corpo);
  aplicarFiltros();
}

function celulaCasa(atividades, situacao, responsavel) {
  return atividades.some((a) => (!situacao || a.situacao_exibida === situacao)
                                && (!responsavel || a.responsavel_id === responsavel));
}

/** Filtros locais (empresa, situação, responsável): escondem linhas na hora, sem ir ao servidor. */
function aplicarFiltros() {
  if (!matriz?.aberta || !matriz.linhas.length) return;
  const termo = normalizarTexto(filtros.q.value.trim());
  const digitos = /^[\d.\-/\s]+$/.test(termo) ? termo.replace(/\D/g, "") : "";
  const situacao = filtros.situacao.value;
  const responsavel = Number(filtros.responsavel.value) || null;
  const filtrandoCelulas = Boolean(situacao || responsavel);
  let visiveis = 0;
  for (const tr of tabela.tBodies[0].rows) {
    const linha = linhaDa(Number(tr.dataset.empresa));
    const atividades = Object.values(linha.celulas).flat();
    const casaEmpresa = !termo || normalizarTexto(linha.empresa.razao_social).includes(termo)
                        || (digitos && (linha.empresa.cnpj ?? "").includes(digitos));
    tr.hidden = !(casaEmpresa && (!filtrandoCelulas || celulaCasa(atividades, situacao, responsavel)));
    if (tr.hidden) continue;
    tr.classList.toggle("zebra", visiveis++ % 2 === 1);
    // Com filtro de situação/responsável, as células que não batem perdem a cor (destaca as que batem).
    for (const td of tr.cells) {
      if (td.dataset.tipo) {
        td.classList.toggle("celula-atenuada", filtrandoCelulas
          && !celulaCasa(atividadesDa(linha.empresa.id, Number(td.dataset.tipo)), situacao, responsavel));
      }
    }
  }

  if (!visiveis) {
    const limpar = document.createElement("button");
    limpar.type = "button";
    limpar.className = "botao";
    limpar.textContent = "Limpar filtros";
    limpar.addEventListener("click", () => {
      filtros.q.value = filtros.situacao.value = filtros.responsavel.value = "";
      salvarFiltrosNaUrl();
      aplicarFiltros();
    });
    mostrarVazio("Nenhuma empresa corresponde aos filtros.", "Mude a busca, a situação ou o responsável.", limpar);
  } else {
    vazio.hidden = true;
  }
  rolagem.hidden = !visiveis;
  desenharRodape(visiveis);
}

function desenharRodape(visiveis) {
  const total = matriz.linhas.length;
  const empresas = document.createElement("span");
  empresas.className = "rodape-empresas";
  const plural = total === 1 ? "empresa" : "empresas";
  empresas.textContent = visiveis === total ? `${total} ${plural}` : `${visiveis} de ${total} ${plural}`;
  const itens = ORDEM_TOTAIS.map((s) => {
    const chip = chipSituacao(s);
    chip.append(` ${matriz.totais[s] ?? 0}`);
    return chip;
  });
  rodape.replaceChildren(empresas, ...itens);
}

function marcarSelecionada() {
  for (const td of tabela.querySelectorAll(".celula-selecionada")) td.classList.remove("celula-selecionada");
  if (!selecionada) return null;
  const td = tabela.querySelector(`td[data-empresa="${selecionada.empresaId}"][data-tipo="${selecionada.tipoId}"]`);
  td?.classList.add("celula-selecionada");
  return td;
}

/**
 * Busca a matriz de novo e redesenha, mantendo rolagem e célula selecionada.
 * Ponto único de atualização: a Task 8 (tempo real) chama via window.controle.recarregarMatriz().
 */
export async function recarregarMatriz() {
  const pedido = ++pedidoMatriz;
  area.setAttribute("aria-busy", "true");
  let dados;
  try {
    dados = await api("GET", `/api/matriz?competencia=${filtros.competencia.value}&regime=${filtros.regime.value}`);
  } catch {
    if (pedido === pedidoMatriz) area.setAttribute("aria-busy", "false");
    return;  // api.js já avisou
  }
  if (pedido !== pedidoMatriz) return;  // os filtros mudaram enquanto esta resposta vinha
  const focoNaCelula = document.activeElement?.closest?.("#matriz td[data-tipo]");
  const foco = focoNaCelula && { empresa: focoNaCelula.dataset.empresa, tipo: focoNaCelula.dataset.tipo };
  const { scrollTop, scrollLeft } = rolagem;
  matriz = dados;
  for (const a of matriz.linhas.flatMap((l) => Object.values(l.celulas).flat())) {
    if (a.responsavel_id && a.responsavel_nome) nomes.set(a.responsavel_id, a.responsavel_nome);
  }
  desenharMatriz();
  rolagem.scrollTop = scrollTop;
  rolagem.scrollLeft = scrollLeft;
  marcarSelecionada();
  // as células foram recriadas: devolve o foco do teclado à célula equivalente
  if (foco) tabela.querySelector(`td[data-empresa="${foco.empresa}"][data-tipo="${foco.tipo}"]`)?.focus({ preventScroll: true });
  if (aberto && ativo(aberto)) desenharListaDoPainel(aberto);
  area.setAttribute("aria-busy", "false");
}

async function abrirCompetencia(botao, competencia) {
  botao.disabled = true;
  const rotulo = rotuloCompetencia(competencia);
  try {
    const resposta = await api("POST", `/api/competencias/${competencia}/abrir`);
    if (resposta.ja_existia) toast("info", `A competência ${rotulo} já tinha sido aberta (talvez por outra pessoa agora há pouco).`);
    else toast("sucesso", `Competência ${rotulo} aberta com ${resposta.carteira.length} empresas.`);
    preencherCompetencias(await api("GET", "/api/competencias"), competencia);
    salvarFiltrosNaUrl();
    await recarregarMatriz();
  } catch {
    botao.disabled = false;  // 422 (sem carteira no mês anterior) etc.: api.js já mostrou a mensagem
  }
}

// ---------- painel lateral: formulário do lançamento ----------

// Valores do formulário no formato da API (vazio → null; valor → número, NaN se inválido).
function valoresDoFormulario(form) {
  const el = form.elements;
  const vazioNulo = (v) => (v.trim() === "" ? null : v);
  return {
    situacao: el.situacao.value,
    data_conclusao: vazioNulo(el.data_conclusao.value),
    valor: lerMoeda(el.valor.value),
    data_envio: vazioNulo(el.data_envio.value),
    canal: vazioNulo(el.canal.value),
    responsavel_id: el.responsavel_id.value ? Number(el.responsavel_id.value) : null,
    observacao: vazioNulo(el.observacao.value),
  };
}

// Registro da API no mesmo formato de valoresDoFormulario (o valor vem como texto "1234.50").
// Observação importada pode ter "\r\n"; o <textarea> sempre devolve "\n".
function normalizarCampo(campo, valor) {
  if (valor === undefined || valor === null || valor === "") return null;
  if (campo === "valor") return Number(valor);
  return campo === "observacao" ? valor.replace(/\r\n/g, "\n") : valor;
}

function preencherFormulario(form, valores) {
  const el = form.elements;
  el.situacao.value = valores.situacao ?? "PENDENTE";
  el.data_conclusao.value = valores.data_conclusao ?? "";
  el.valor.value = formatarMoeda(valores.valor);
  el.data_envio.value = valores.data_envio ?? "";
  el.canal.value = valores.canal ?? "";
  el.responsavel_id.value = valores.responsavel_id ? String(valores.responsavel_id) : "";
  el.observacao.value = valores.observacao ?? "";
}

function carregar(ctx, registro) {
  ctx.atividade = registro;
  ctx.form.elements._carregado.value = registro ? JSON.stringify(registro) : "";
}

// O painel `ctx` ainda é o que está na tela? (A pessoa pode abrir outra célula enquanto um pedido corre.)
const ativo = (ctx) => aberto === ctx && ctx.form.isConnected;

// Valores de um lançamento novo, antes de a pessoa digitar.
const NOVO = () => ({ situacao: "PENDENTE", responsavel_id: USUARIO_ID });

/** Há algo digitado no painel aberto que ainda não foi gravado? */
function temAlteracoes() {
  if (!aberto || !ativo(aberto)) return false;
  const valores = valoresDoFormulario(aberto.form);
  const base = aberto.atividade ?? NOVO();
  return CAMPOS.some((c) => valores[c] !== normalizarCampo(c, base[c]));  // valor inválido (NaN) conta como alteração
}

function podeDescartar() {
  return !temAlteracoes() || confirm("Há alterações não salvas neste lançamento. Descartar?");
}

function preencherResponsavelDoForm(form, registro) {
  const select = form.elements.responsavel_id;
  select.replaceChildren(new Option("(sem responsável)", ""), ...usuarios.map((u) => new Option(u.nome, String(u.id))));
  const id = registro?.responsavel_id;
  if (id && !usuarios.some((u) => u.id === id)) {
    select.append(new Option(`${nomes.get(id) ?? `Usuário ${id}`} (inativo)`, String(id)));
  }
}

function mostrarErroCampo(form, campo, mensagem) {
  const entrada = form.elements[campo];
  const erro = form.querySelector(`#erro-${campo}`);
  entrada.setAttribute("aria-invalid", String(Boolean(mensagem)));
  erro.textContent = mensagem ?? "";
  erro.hidden = !mensagem;
}

function validar(form, valores) {
  const erros = {
    valor: Number.isNaN(valores.valor) ? "Valor inválido. Use um número positivo no formato 1.234,56." : null,
    canal: valores.data_envio && !valores.canal ? "Informe o canal: há data de envio." : null,
  };
  for (const [campo, mensagem] of Object.entries(erros)) mostrarErroCampo(form, campo, mensagem);
  const primeiro = Object.keys(erros).find((c) => erros[c]);
  if (primeiro) form.elements[primeiro].focus();
  return !primeiro;
}

function desenharListaDoPainel(ctx) {
  const { form, empresaId, tipoId } = ctx;
  const painel = form.closest(".lancamento");
  const atividades = atividadesDa(empresaId, tipoId);
  const lista = painel.querySelector(".lancamento-lista");
  lista.hidden = atividades.length < 2;
  lista.querySelector("ul").replaceChildren(...atividades.map((a, i) => {
    const botao = document.createElement("button");
    botao.type = "button";
    botao.className = "item-lancamento";
    if (a.id === ctx.atividade?.id) botao.setAttribute("aria-current", "true");
    botao.append(chipSituacao(a.situacao_exibida), ` ${i + 1}º · ${textoCurto(a) || "sem valor"}`);
    botao.title = resumoAtividade(a);
    botao.addEventListener("click", () => {
      if (a.id !== ctx.atividade?.id && podeDescartar()) mostrarLancamento(empresaId, tipoId, a);
    });
    const li = document.createElement("li");
    li.append(botao);
    return li;
  }));

  const aviso = painel.querySelector(".lancamento-aviso");
  aviso.hidden = Boolean(ctx.atividade) || !atividades.length;
  aviso.textContent = atividades.length === 1
    ? "Já existe 1 lançamento desta obrigação neste mês. Este será mais um."
    : `Já existem ${atividades.length} lançamentos desta obrigação neste mês. Este será mais um.`;
}

/** Abre o painel com o lançamento `atividade` da célula (null = novo lançamento). */
function mostrarLancamento(empresaId, tipoId, atividade) {
  const linha = linhaDa(empresaId);
  const tipo = tipoDo(tipoId);
  const conteudo = $("modelo-lancamento").content.cloneNode(true).firstElementChild;
  const form = conteudo.querySelector("form");
  const ctx = { empresaId, tipoId, atividade: null, form };
  conteudo.querySelector(".lancamento-contexto").textContent =
    `${linha.empresa.razao_social} · ${rotuloCompetencia(matriz.competencia)}`;
  conteudo.querySelector(".lancamento-titulo").textContent = atividade
    ? tipo.nome : `${tipo.nome} · novo lançamento`;
  form.elements._celula.value = `${empresaId}:${tipoId}`;
  preencherResponsavelDoForm(form, atividade);
  preencherFormulario(form, atividade ?? NOVO());

  const origem = conteudo.querySelector(".lancamento-origem");
  if (atividade && (atividade.responsavel_nome || atividade.origem_celula)) {
    origem.textContent = [atividade.responsavel_nome && `Lançado por ${atividade.responsavel_nome}`,
                          atividade.origem_celula && `origem ${atividade.origem_celula}`].filter(Boolean).join(" · ");
    origem.hidden = false;
  }
  for (const acao of ["nova", "excluir"]) form.querySelector(`[data-acao="${acao}"]`).hidden = !atividade;

  form.addEventListener("submit", (evento) => { evento.preventDefault(); salvar(ctx); });
  form.querySelector('[data-acao="nova"]').addEventListener("click", () => {
    if (podeDescartar()) mostrarLancamento(empresaId, tipoId, null);
  });
  const confirmacao = form.querySelector(".confirmar-exclusao");
  form.querySelector('[data-acao="excluir"]').addEventListener("click", () => {
    confirmacao.hidden = false;
    confirmacao.querySelector('[data-acao="cancelar-exclusao"]').focus();
  });
  confirmacao.querySelector('[data-acao="cancelar-exclusao"]').addEventListener("click", () => { confirmacao.hidden = true; });
  confirmacao.querySelector('[data-acao="confirmar-exclusao"]').addEventListener("click", () => excluir(ctx));

  aberto = ctx;
  carregar(ctx, atividade);
  selecionada = { empresaId, tipoId };
  marcarSelecionada();
  // ao fechar, o foco volta à célula selecionada (a original pode ter sido recriada por um recarregamento)
  abrirPainelLateral(conteudo, { focoAoFechar: () => tabela.querySelector(".celula-selecionada") });
  desenharListaDoPainel(ctx);
  return form;
}

function abrirCelula(td) {
  const empresaId = Number(td.dataset.empresa);
  const tipoId = Number(td.dataset.tipo);
  const mesmaCelula = aberto && ativo(aberto) && aberto.empresaId === empresaId && aberto.tipoId === tipoId;
  if (mesmaCelula || !podeDescartar()) return;
  mostrarLancamento(empresaId, tipoId, representante(atividadesDa(empresaId, tipoId)) ?? null);
}

// Cada função abaixo recebe o painel (`ctx`) em que a pessoa clicou e, depois de cada `await`,
// só mexe no formulário se esse painel ainda estiver aberto; senão, só atualiza a matriz.
async function salvar(ctx) {
  const valores = valoresDoFormulario(ctx.form);
  if (!validar(ctx.form, valores)) return;
  const botao = ctx.form.querySelector('button[type="submit"]');
  botao.disabled = true;
  try {
    if (ctx.atividade) await enviarEdicao(ctx, valores);
    else await criar(ctx, valores);
  } finally {
    botao.disabled = false;
  }
}

async function criar(ctx, valores) {
  const corpo = { empresa_id: ctx.empresaId, competencia: matriz.competencia, tipo_obrigacao_id: ctx.tipoId };
  for (const campo of CAMPOS) if (valores[campo] !== null) corpo[campo] = valores[campo];
  let registro;
  try {
    registro = await api("POST", "/api/atividades", corpo);
  } catch {
    return;  // api.js já avisou (422 com a mensagem do campo)
  }
  toast("sucesso", "Lançamento criado.");
  await recarregarMatriz();
  if (ativo(ctx)) mostrarLancamento(ctx.empresaId, ctx.tipoId, registro);
}

// Envia só os campos alterados: "de" = valor como foi carregado, "para" = valor do formulário.
async function enviarEdicao(ctx, valores) {
  const carregado = ctx.atividade;
  const alteracoes = {};
  for (const campo of CAMPOS) {
    if (valores[campo] !== normalizarCampo(campo, carregado[campo])) {
      alteracoes[campo] = { de: carregado[campo] ?? null, para: valores[campo] };
    }
  }
  if (!Object.keys(alteracoes).length) {
    toast("info", "Nada mudou desde que o lançamento foi aberto.");
    return;
  }
  const vistos = Object.fromEntries(CAMPOS.map((c) => [c, carregado[c] ?? null]));
  let resposta;
  try {
    resposta = await api("PUT", `/api/atividades/${carregado.id}`, { version: carregado.version, alteracoes, vistos });
  } catch (erro) {
    if (erro?.conflito && ativo(ctx)) await resolverConflito(ctx, erro.conflito, valores);
    else if (erro?.conflito) {
      toast("aviso", `${erro.conflito.mensagem} Nada foi gravado.`);
      await recarregarMatriz();
    } else if (erro?.status === 404) await lancamentoSumiu(ctx);
    return;
  }
  const { registro, mesclados } = resposta;
  if (ativo(ctx)) {
    carregar(ctx, registro);
    preencherFormulario(ctx.form, registro);  // inclui o que outra pessoa mudou (mesclados)
  }
  toast("sucesso", "Salvo.");
  if (mesclados.length) {
    const campos = mesclados.map((c) => ROTULOS_CAMPOS[c] ?? c).join(", ");
    toast("info", `Outra pessoa atualizou ${campos} enquanto você editava. Os valores novos já estão no formulário.`);
  }
  await recarregarMatriz();
}

/**
 * Conflito (409): outra pessoa mudou um campo que esta pessoa também mudou, e nada foi gravado.
 * Ela escolhe, por campo em conflito, o próprio valor ou o atual. Depois o formulário passa a partir do
 * registro atual (nova version): fica o que ela digitou nos campos em que mudou algo e escolheu "meu"
 * (ou que não estavam em conflito), e o valor atual no resto. Salvar de novo então manda "de" = valor atual.
 */
async function resolverConflito(ctx, detail, digitado) {
  const escolhas = await mostrarConflito(detail, digitado, nomeParaConflito);
  if (!escolhas) {
    toast("aviso", "Nada foi gravado. O que você digitou continua no formulário.");
    return;
  }
  const anterior = ctx.atividade;
  const atual = { ...anterior, ...detail.atual };  // detail.atual: campos editáveis + id + version
  const final = {};
  for (const campo of CAMPOS) {
    const mudou = digitado[campo] !== normalizarCampo(campo, anterior[campo]);
    final[campo] = mudou && escolhas[campo] !== "atual" ? digitado[campo] : atual[campo];
  }
  carregar(ctx, atual);
  preencherFormulario(ctx.form, final);
  const valores = valoresDoFormulario(ctx.form);
  if (CAMPOS.every((c) => valores[c] === normalizarCampo(c, atual[c]))) {
    // Ficou tudo como está no servidor: só atualiza a tela.
    toast("info", "Mantidos os valores atuais. Nada mais a gravar.");
    try {
      const registro = await api("GET", `/api/atividades/${atual.id}`);
      if (ativo(ctx)) carregar(ctx, registro);
    } catch { /* api.js já avisou */ }
    await recarregarMatriz();
    return;
  }
  await enviarEdicao(ctx, valores);  // pode dar novo conflito, se alguém gravou de novo nesse meio-tempo
}

function nomeParaConflito(campo, valor) {
  if (campo === "responsavel_id") return nomes.get(Number(valor)) ?? `Usuário ${valor}`;
  return undefined;
}

// 404: outra pessoa excluiu o lançamento (api.js já mostrou "Este lançamento foi excluído.").
async function lancamentoSumiu(ctx) {
  if (ativo(ctx)) {
    fecharPainelLateral();
    aberto = null;
  }
  await recarregarMatriz();
}

async function excluir(ctx) {
  const { form, atividade, empresaId, tipoId } = ctx;
  const botao = form.querySelector('[data-acao="confirmar-exclusao"]');
  botao.disabled = true;
  try {
    await api("DELETE", `/api/atividades/${atividade.id}?version=${atividade.version}`);
  } catch (erro) {
    botao.disabled = false;
    form.querySelector(".confirmar-exclusao").hidden = true;
    if (erro?.status === 404) await lancamentoSumiu(ctx);
    else if (erro?.conflito) {
      // Alguém alterou depois que o painel abriu: mostra o registro atual antes de deixar excluir.
      toast("aviso", `${erro.conflito.mensagem} Nada foi excluído; confira os dados atuais.`);
      await recarregarMatriz();
      const atual = atividadesDa(empresaId, tipoId).find((a) => a.id === atividade.id);
      if (atual && ativo(ctx)) mostrarLancamento(empresaId, tipoId, atual);
    }
    return;
  }
  toast("sucesso", "Lançamento excluído.");
  await recarregarMatriz();
  if (!ativo(ctx)) return;
  const restantes = atividadesDa(empresaId, tipoId);
  if (restantes.length) mostrarLancamento(empresaId, tipoId, representante(restantes));
  else {
    fecharPainelLateral();
    aberto = null;
  }
}

// Depois de um novo login (sessão expirada), reabre o lançamento com o que a pessoa tinha digitado.
// O registro "carregado" volta como era (mesma version): se alguém mudou nesse meio-tempo, salvar mescla ou avisa.
function restaurarFormulario() {
  const guardado = formularioGuardado("form-lancamento");
  if (!guardado || !matriz?.aberta) return;
  const [empresaId, tipoId] = String(guardado._celula ?? "").split(":").map(Number);
  if (!linhaDa(empresaId) || !tipoDo(tipoId)) return;
  let carregado = null;
  try { carregado = guardado._carregado ? JSON.parse(guardado._carregado) : null; } catch { return; }
  if (carregado && !atividadesDa(empresaId, tipoId).some((a) => a.id === carregado.id)) {
    toast("aviso", "O lançamento que você editava foi excluído.");
    return;
  }
  const form = mostrarLancamento(empresaId, tipoId, carregado);
  preencherFormulario(form, guardado);
  form.elements.valor.value = guardado.valor ?? "";  // como foi digitado (mesmo se ainda inválido)
  toast("info", "O que você tinha digitado foi recuperado. Confira e salve.");
}

// ---------- início ----------

function ligarEventos() {
  for (const nome of ["competencia", "regime"]) {
    let anterior = filtros[nome].value;
    filtros[nome].addEventListener("change", () => {
      if (!podeDescartar()) {
        filtros[nome].value = anterior;  // a pessoa preferiu continuar no lançamento
        return;
      }
      anterior = filtros[nome].value;
      fecharPainelLateral();
      aberto = null;
      selecionada = null;
      salvarFiltrosNaUrl();
      recarregarMatriz();
    });
  }
  filtros.q.addEventListener("input", () => { salvarFiltrosNaUrl(); aplicarFiltros(); });
  for (const nome of ["situacao", "responsavel"]) {
    filtros[nome].addEventListener("change", () => { salvarFiltrosNaUrl(); aplicarFiltros(); });
  }
  $("filtros").addEventListener("submit", (evento) => evento.preventDefault());  // Enter na busca
  tabela.addEventListener("click", (evento) => {
    const td = evento.target.closest("td[data-tipo]");
    if (td) abrirCelula(td);
  });
  tabela.addEventListener("keydown", (evento) => {
    const td = evento.target.closest("td[data-tipo]");
    if (td && (evento.key === "Enter" || evento.key === " ")) {
      evento.preventDefault();
      abrirCelula(td);
    }
  });
}

async function iniciar() {
  const parametros = new URLSearchParams(location.search);
  if (["SIMPLES", "PRESUMIDO_REAL"].includes(parametros.get("regime"))) filtros.regime.value = parametros.get("regime");
  filtros.q.value = parametros.get("q") ?? "";
  if (SITUACOES[parametros.get("situacao")]) filtros.situacao.value = parametros.get("situacao");
  let competencias;
  try {
    [competencias, usuarios] = await Promise.all([api("GET", "/api/competencias"), api("GET", "/api/usuarios")]);
  } catch {
    mostrarVazio("Não foi possível carregar a tela.", "Confira a conexão e recarregue a página.");
    area.setAttribute("aria-busy", "false");
    return;
  }
  for (const u of usuarios) nomes.set(u.id, u.nome);
  const competencia = /^\d{4}-(0[1-9]|1[0-2])$/.test(parametros.get("competencia") ?? "") ? parametros.get("competencia") : null;
  preencherCompetencias(competencias, competencia);
  preencherResponsaveis(parametros.get("responsavel"));
  salvarFiltrosNaUrl();
  ligarEventos();
  await recarregarMatriz();
  restaurarFormulario();
}

window.controle = { recarregarMatriz };
iniciar();
