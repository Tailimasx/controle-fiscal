// Tela "Controle mensal": matriz empresas × obrigações e painel lateral de lançamento (módulo ES).
import { api, formularioGuardado } from "./api.js";
import { avisarTelaCarregada } from "./eventos.js";
import { carregar, enviarEdicao, semAlteracoes } from "./edicao.js";
import { CAMPOS, ESQUEMA_LANCAMENTO, excluirAtividade, ligarFormulario, mostrarOrigem, nomeParaConflito, preencherFormulario,
         preencherResponsavelDoForm, validar, valoresDoFormulario } from "./lancamento.js";
import { abrirPainelLateral, CANAIS, chipSituacao, fecharPainelLateral, formatarData, formatarHora, formatarMoeda,
         rotuloCompetencia, SITUACOES, toast } from "./ui.js";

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
let aberto = null;            // painel: {empresaId, tipoId, registro (lançamento carregado) | null, form}
let pedidoMatriz = 0;
const destacadas = new Set();  // "empresa:tipo" das células mudadas por outra pessoa há menos de 2 s

// ---------- utilitários ----------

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
const chaveCelula = (empresaId, tipoId) => `${empresaId}:${tipoId}`;
const tdDa = (empresaId, tipoId) => tabela.querySelector(`td[data-empresa="${empresaId}"][data-tipo="${tipoId}"]`);

/** Célula {empresaId, tipoId} em que está a atividade `id` na matriz carregada (ou null). */
function celulaDaAtividade(id) {
  for (const linha of matriz?.linhas ?? []) {
    for (const [tipoId, atividades] of Object.entries(linha.celulas)) {
      if (atividades.some((a) => a.id === id)) return { empresaId: linha.empresa.id, tipoId: Number(tipoId) };
    }
  }
  return null;
}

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
  td.classList.toggle("celula-destaque", destacadas.has(chaveCelula(linha.empresa.id, tipo.id)));
  desenharPresenca(td);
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
  td.prepend(conteudo);
  td.title = [`${linha.empresa.razao_social} · ${tipo.nome}`, ...atividades.map(resumoAtividade)].join("\n");
}

function desenharMatriz() {
  $("botao-incluir").hidden = !matriz.aberta;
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
    if (!Object.values(linha.celulas).some((atividades) => atividades.length)) th.append(botaoRetirar(linha));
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
    const nomesDaEmpresa = [linha.empresa.razao_social, linha.empresa.razao_social_cadastro];  // no mês e no cadastro
    const casaEmpresa = !termo || nomesDaEmpresa.some((n) => normalizarTexto(n).includes(termo))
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
  if (matriz.competencia !== competenciaDasPresencas) carregarPresencas();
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

// ---------- carteira do mês: incluir e retirar empresa ----------

function botaoRetirar(linha) {
  const botao = document.createElement("button");
  botao.type = "button";
  botao.className = "botao botao-fantasma botao-pequeno botao-retirar";
  botao.textContent = "Retirar";
  botao.setAttribute("aria-label", `Retirar ${linha.empresa.razao_social} do mês`);
  botao.addEventListener("click", async () => {
    const rotulo = rotuloCompetencia(matriz.competencia);
    if (!confirm(`Retirar ${linha.empresa.razao_social} de ${rotulo}? O cadastro da empresa continua.`)) return;
    if (aberto?.empresaId === linha.empresa.id) {
      if (!podeDescartar()) return;
      fecharPainelLateral();
    }
    botao.disabled = true;
    try {
      await api("DELETE", `/api/carteira/${linha.carteira_id}`);
      toast("sucesso", "Empresa retirada do mês.");
    } catch { /* api.js já avisou (ex.: alguém lançou algo nela agora há pouco) */ }
    await recarregarMatriz();
  });
  return botao;
}

async function abrirInclusao() {
  if (!podeDescartar()) return;
  const competencia = matriz.competencia;
  const regime = filtros.regime.value;
  let empresas;
  try {
    empresas = await api("GET", `/api/empresas?ativo=true&regime=${regime}`);
  } catch {
    return;  // api.js já avisou
  }
  const naMatriz = new Set(matriz.linhas.map((l) => l.empresa.id));
  const fora = empresas.filter((e) => !naMatriz.has(e.id));
  const conteudo = $("modelo-incluir").content.cloneNode(true).firstElementChild;
  const form = conteudo.querySelector("form");
  const botao = form.querySelector('button[type="submit"]');
  conteudo.querySelector(".lancamento-contexto").textContent =
    `${rotuloCompetencia(competencia)} · ${filtros.regime.selectedOptions[0].text}`;
  form.elements.empresa_id.replaceChildren(new Option("Escolha a empresa", ""),
    ...fora.map((e) => new Option(e.razao_social, String(e.id))));
  conteudo.querySelector(".incluir-ajuda").textContent = fora.length
    ? "Aparecem as empresas ativas deste regime que ainda não estão no mês."
    : "Todas as empresas ativas deste regime já estão no mês. Cadastre uma nova na tela Empresas.";
  botao.disabled = !fora.length;
  form.addEventListener("submit", async (evento) => {
    evento.preventDefault();
    const empresaId = Number(form.elements.empresa_id.value);
    if (!empresaId) {
      toast("aviso", "Escolha a empresa.");
      return;
    }
    botao.disabled = true;
    try {
      await api("POST", "/api/carteira", { empresa_id: empresaId, competencia, regime });
    } catch {
      botao.disabled = false;  // 409 (já está no mês): api.js já avisou
      return;
    }
    toast("sucesso", "Empresa incluída no mês.");
    if (form.isConnected) fecharPainelLateral();
    // a empresa entra no fim da lista: filtra por ela para ficar à vista
    filtros.q.value = fora.find((e) => e.id === empresaId).razao_social;
    salvarFiltrosNaUrl();
    await recarregarMatriz();
  });
  aberto = null;
  selecionada = null;
  marcarSelecionada();
  abrirPainelLateral(conteudo, { focoAoFechar: () => $("botao-incluir") });
  sairDaCelula();
}

// ---------- painel lateral: formulário do lançamento ----------

// O painel `ctx` ainda é o que está na tela? (A pessoa pode abrir outra célula enquanto um pedido corre.)
const ativo = (ctx) => aberto === ctx && ctx.form.isConnected;

// Valores de um lançamento novo, antes de a pessoa digitar.
const NOVO = () => ({ situacao: "PENDENTE", responsavel_id: USUARIO_ID });

/** Há algo digitado no painel aberto que ainda não foi gravado? */
function temAlteracoes() {
  if (!aberto || !ativo(aberto)) return false;
  const valores = valoresDoFormulario(aberto.form);
  const base = aberto.registro ?? NOVO();
  return !semAlteracoes(ESQUEMA_LANCAMENTO, valores, base);
}

function podeDescartar() {
  return !temAlteracoes() || confirm("Há alterações não salvas neste lançamento. Descartar?");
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
    if (a.id === ctx.registro?.id) botao.setAttribute("aria-current", "true");
    botao.append(chipSituacao(a.situacao_exibida), ` ${i + 1}º · ${textoCurto(a) || "sem valor"}`);
    botao.title = resumoAtividade(a);
    botao.addEventListener("click", () => {
      if (a.id !== ctx.registro?.id && podeDescartar()) mostrarLancamento(empresaId, tipoId, a);
    });
    const li = document.createElement("li");
    li.append(botao);
    return li;
  }));

  const aviso = painel.querySelector(".lancamento-aviso");
  aviso.hidden = Boolean(ctx.registro) || !atividades.length;
  aviso.textContent = atividades.length === 1
    ? "Já existe 1 lançamento desta obrigação neste mês. Este será mais um."
    : `Já existem ${atividades.length} lançamentos desta obrigação neste mês. Este será mais um.`;
}

/** Abre o painel com o lançamento `atividade` da célula (null = novo lançamento). */
function mostrarLancamento(empresaId, tipoId, atividade) {
  const linha = linhaDa(empresaId);
  if (!linha) {  // outra pessoa retirou a empresa do mês
    fecharPainelLateral();
    return null;
  }
  const tipo = tipoDo(tipoId);
  const conteudo = $("modelo-lancamento").content.cloneNode(true).firstElementChild;
  const form = conteudo.querySelector("form");
  const ctx = { empresaId, tipoId, registro: null, form };
  conteudo.querySelector(".lancamento-contexto").textContent =
    `${linha.empresa.razao_social} · ${rotuloCompetencia(matriz.competencia)}`;
  conteudo.querySelector(".lancamento-titulo").textContent = atividade
    ? tipo.nome : `${tipo.nome} · novo lançamento`;
  form.elements._celula.value = `${empresaId}:${tipoId}`;
  preencherResponsavelDoForm(form, atividade, usuarios, nomes);
  preencherFormulario(form, atividade ?? NOVO());

  mostrarOrigem(conteudo, atividade);
  for (const acao of ["nova", "excluir"]) form.querySelector(`[data-acao="${acao}"]`).hidden = !atividade;

  ligarFormulario(form, { aoSalvar: () => salvar(ctx), aoExcluir: () => excluir(ctx) });
  form.querySelector('[data-acao="nova"]').addEventListener("click", () => {
    if (podeDescartar()) mostrarLancamento(empresaId, tipoId, null);
  });

  aberto = ctx;
  carregar(ctx, atividade);
  selecionada = { empresaId, tipoId };
  marcarSelecionada();
  // ao fechar, o foco volta à célula selecionada (a original pode ter sido recriada por um recarregamento)
  abrirPainelLateral(conteudo, { focoAoFechar: () => tabela.querySelector(".celula-selecionada"),
                                 aoFechar: sairDaCelula });
  desenharListaDoPainel(ctx);
  entrarNaCelula(empresaId, tipoId);
  desenharAvisoPresenca();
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
    if (ctx.registro) await enviarEdicao(ctx, valores, ganchos);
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
  } catch (erro) {
    if (erro?.status === 409) await recarregarMatriz();  // a empresa saiu do mês: mostra a matriz atual
    return;  // api.js já avisou (422 com a mensagem do campo)
  }
  toast("sucesso", "Lançamento criado.");
  await recarregarMatriz();
  if (ativo(ctx)) mostrarLancamento(ctx.empresaId, ctx.tipoId, registro);
}

// Liga o fluxo de gravação compartilhado (lancamento.js) a esta tela.
const ganchos = {
  esquema: ESQUEMA_LANCAMENTO,
  ativo,
  atualizar: recarregarMatriz,
  aoSumir: (ctx) => lancamentoSumiu(ctx),
  aoGravar: (ctx) => mostrarAlteracao(ctx, null),
  nomeDoValor: nomeParaConflito(nomes),
};

// 404: outra pessoa excluiu o lançamento (api.js já mostrou "Este lançamento foi excluído.").
async function lancamentoSumiu(ctx) {
  if (ativo(ctx)) {
    fecharPainelLateral();
    aberto = null;
  }
  await recarregarMatriz();
}

async function excluir(ctx) {
  const { form, registro, empresaId, tipoId } = ctx;
  const botao = form.querySelector('[data-acao="confirmar-exclusao"]');
  botao.disabled = true;
  const resultado = await excluirAtividade(registro);
  if (resultado !== "excluido") {
    botao.disabled = false;
    form.querySelector(".confirmar-exclusao").hidden = true;
    if (resultado === "sumiu") await lancamentoSumiu(ctx);
    else if (resultado === "conflito") {
      // Alguém alterou depois que o painel abriu: mostra o registro atual antes de deixar excluir.
      await recarregarMatriz();
      const atual = atividadesDa(empresaId, tipoId).find((a) => a.id === registro.id);
      if (atual && ativo(ctx)) mostrarLancamento(empresaId, tipoId, atual);
    }
    return;
  }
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

// ---------- tempo real: mudanças de outras pessoas ----------

const DURACAO_DESTAQUE_MS = 2000;
let recargaAgendada = null;
let mudancasPendentes = [];  // eventos de atividade de outras pessoas, para destacar depois de recarregar

function destacar(empresaId, tipoId) {
  const chave = chaveCelula(empresaId, tipoId);
  destacadas.add(chave);
  tdDa(empresaId, tipoId)?.classList.add("celula-destaque");
  setTimeout(() => {
    destacadas.delete(chave);
    tdDa(empresaId, tipoId)?.classList.remove("celula-destaque");  // a célula pode ter sido recriada
  }, DURACAO_DESTAQUE_MS);
}

/** Faixa amarela do painel sobre mudança de outra pessoa no lançamento aberto (texto null = esconde). */
function mostrarAlteracao(ctx, texto) {
  const faixa = ctx.form.closest(".lancamento").querySelector(".lancamento-alteracao");
  faixa.textContent = texto ?? "";
  faixa.hidden = !texto;
}

// O lançamento aberto no painel foi alterado ou excluído por outra pessoa. Nunca apaga o que foi digitado:
// se a pessoa já mexeu no formulário, os valores ficam e a mescla/conflito por campo resolve ao salvar.
function avisarPainel(evento) {
  const ctx = aberto;
  if (!ctx || !ativo(ctx) || ctx.registro?.id !== evento.id) return;
  const quando = `${evento.por} ${evento.acao === "excluido" ? "excluiu" : "alterou"} este lançamento às ${formatarHora(evento.em)}`;
  if (evento.acao === "excluido") {
    mostrarAlteracao(ctx, `${quando}. O que está no formulário não foi gravado.`);
    for (const acao of ['button[type="submit"]', '[data-acao="excluir"]']) ctx.form.querySelector(acao).disabled = true;
    return;
  }
  const atual = atividadesDa(ctx.empresaId, ctx.tipoId).find((a) => a.id === evento.id);
  if (!temAlteracoes() && atual) {
    carregar(ctx, atual);
    preencherFormulario(ctx.form, atual);
    mostrarAlteracao(ctx, `${quando}. Os dados atualizados já estão no formulário.`);
  } else {
    mostrarAlteracao(ctx, quando);
  }
}

// Vários eventos seguidos (ex.: abrir competência) viram uma recarga só.
function agendarRecarga() {
  clearTimeout(recargaAgendada);
  recargaAgendada = setTimeout(async () => {
    const mudancas = mudancasPendentes;
    mudancasPendentes = [];
    await recarregarMatriz();
    for (const { evento, antes } of mudancas) {
      const celula = celulaDaAtividade(evento.id) ?? antes;  // excluída: some da matriz nova
      if (celula) destacar(celula.empresaId, celula.tipoId);
      avisarPainel(evento);
    }
  }, 150);
}

// A matriz é recarregada inteira (uma requisição): assim os totais do rodapé e os filtros também ficam certos.
// recarregarMatriz preserva rolagem, foco, seleção e o painel aberto.
function aoMudarDados(evento) {
  if (evento.entidade === "importacao") {
    // planilha importada (por qualquer pessoa): há competências novas na lista e a matriz mudou
    api("GET", "/api/competencias").then((lista) => {
      preencherCompetencias(lista, filtros.competencia.value);
      salvarFiltrosNaUrl();
      recarregarMatriz();
    }, () => {});
    return;
  }
  if (!matriz) return;
  if (evento.entidade === "carteira" && evento.id === 0 && !evento.proprio) {
    // outra pessoa abriu uma competência: atualiza a lista do filtro (tira o "não aberta")
    api("GET", "/api/competencias").then((lista) => preencherCompetencias(lista, filtros.competencia.value), () => {});
  }
  if (evento.competencia && evento.competencia !== matriz.competencia) return;
  if (evento.entidade === "atividade" && !evento.proprio) {
    mudancasPendentes.push({ evento, antes: celulaDaAtividade(evento.id) });
  }
  agendarRecarga();
}

// ---------- tempo real: aviso "em uso" (presença por célula) ----------

const RENOVAR_PRESENCA_MS = 20000;  // o servidor dá a pessoa como saída após 60 s sem renovação
// Identificador desta aba, novo a cada carregamento da página. Não usa sessionStorage porque "duplicar aba"
// copia o sessionStorage (duas abas com o mesmo id). getRandomValues funciona também por HTTP na rede local.
const ABA_ID = Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("");
const presentes = new Map();  // "empresa:tipo" → Map(usuarioId → nome): outras pessoas, competência exibida
let competenciaDasPresencas = null;
let minhaPresenca = null;     // corpo do POST /api/presenca enquanto o painel está aberto
let renovacao = null;

/** "Fiscal 2" → "F2"; sem número no fim, as duas primeiras letras ("Ana" → "AN"). */
function iniciais(nome) {
  const limpo = nome.trim();
  const numero = /\d+$/.exec(limpo);
  return (numero ? limpo[0] + numero[0] : limpo.slice(0, 2)).toUpperCase();
}

const juntarNomes = (lista) => (lista.length === 1 ? lista[0] : `${lista.slice(0, -1).join(", ")} e ${lista.at(-1)}`);
const nomesNaCelula = (empresaId, tipoId) =>
  [...(presentes.get(chaveCelula(empresaId, tipoId))?.values() ?? [])].sort();

function desenharPresenca(td) {
  td.querySelector(".celula-presenca")?.remove();
  const lista = nomesNaCelula(Number(td.dataset.empresa), Number(td.dataset.tipo));
  if (!lista.length) return;
  const marca = document.createElement("span");
  marca.className = "celula-presenca";
  marca.textContent = lista.map(iniciais).join(" ");
  marca.title = `${juntarNomes(lista)} ${lista.length === 1 ? "está" : "estão"} editando esta célula`;
  td.append(marca);
}

function desenharAvisoPresenca() {
  if (!aberto || !ativo(aberto)) return;
  const aviso = aberto.form.closest(".lancamento").querySelector(".lancamento-presenca");
  const lista = nomesNaCelula(aberto.empresaId, aberto.tipoId);
  aviso.hidden = !lista.length;
  if (!lista.length) return;
  aviso.textContent = lista.length === 1
    ? `${lista[0]} está editando esta célula agora. Você pode editar; se os dois alterarem o mesmo campo, o sistema vai avisar antes de gravar.`
    : `${juntarNomes(lista)} estão editando esta célula agora. Você pode editar; se duas pessoas alterarem o mesmo campo, o sistema vai avisar antes de gravar.`;
}

// Avisos de presença usam fetch direto: uma falha não merece toast (o indicador de conexão já mostra).
function avisarPresenca() {
  if (!minhaPresenca) return;
  fetch("/api/presenca", { method: "POST", headers: { "Content-Type": "application/json" },
                           body: JSON.stringify(minhaPresenca) }).catch(() => {});
}

function entrarNaCelula(empresaId, tipoId) {
  minhaPresenca = { aba_id: ABA_ID, competencia: matriz.competencia, empresa_id: empresaId, tipo_id: tipoId };
  avisarPresenca();
  clearInterval(renovacao);
  // aba em segundo plano não renova (o navegador atrasa os temporizadores e a presença piscaria saindo/entrando)
  renovacao = setInterval(() => { if (!document.hidden) avisarPresenca(); }, RENOVAR_PRESENCA_MS);
}

function sairDaCelula() {
  clearInterval(renovacao);
  if (!minhaPresenca) return;
  minhaPresenca = null;
  fetch(`/api/presenca/${ABA_ID}`, { method: "DELETE" }).catch(() => {});
}

async function carregarPresencas() {
  const competencia = matriz.competencia;
  competenciaDasPresencas = competencia;
  let lista;
  try {
    lista = await api("GET", `/api/presenca?competencia=${competencia}`);
  } catch {
    competenciaDasPresencas = null;  // tenta de novo na próxima recarga
    return;
  }
  if (competencia !== matriz.competencia) return;  // a competência mudou enquanto a resposta vinha
  presentes.clear();
  for (const item of lista) {
    if (item.usuario.id !== USUARIO_ID) marcarPresente(item.empresa_id, item.tipo_id, item.usuario, true);
  }
  for (const td of tabela.querySelectorAll("td[data-tipo]")) desenharPresenca(td);
  desenharAvisoPresenca();
}

function marcarPresente(empresaId, tipoId, usuario, presente) {
  const chave = chaveCelula(empresaId, tipoId);
  const pessoas = presentes.get(chave) ?? new Map();
  if (presente) pessoas.set(usuario.id, usuario.nome);
  else pessoas.delete(usuario.id);
  if (pessoas.size) presentes.set(chave, pessoas);
  else presentes.delete(chave);
}

function aoMudarPresenca(evento) {
  if (evento.proprio || !matriz || evento.competencia !== matriz.competencia) return;
  marcarPresente(evento.empresa_id, evento.tipo_id, evento.usuario, evento.acao === "entrou");
  const td = tdDa(evento.empresa_id, evento.tipo_id);
  if (td) desenharPresenca(td);
  desenharAvisoPresenca();
}

function ligarTempoReal() {
  window.addEventListener("mudanca", ({ detail }) => {
    if (detail.entidade === "presenca") aoMudarPresenca(detail);
    else aoMudarDados(detail);
  });
  // Reconectou: eventos podem ter sido perdidos (e o servidor pode ter reiniciado, zerando as presenças).
  window.addEventListener("recarregar", () => {
    competenciaDasPresencas = null;
    avisarPresenca();
    recarregarMatriz();
  });
  window.addEventListener("pagehide", () => {
    if (minhaPresenca) navigator.sendBeacon(`/api/presenca/${ABA_ID}/sair`);
  });
  window.addEventListener("pageshow", (evento) => { if (evento.persisted) avisarPresenca(); });
  // Voltou para a aba: renova na hora, antes de o servidor dar a pessoa como saída.
  document.addEventListener("visibilitychange", () => { if (!document.hidden) avisarPresenca(); });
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
  $("botao-incluir").addEventListener("click", abrirInclusao);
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
  ligarTempoReal();
  await recarregarMatriz();
  avisarTelaCarregada();
  restaurarFormulario();
}

window.controle = { recarregarMatriz };
iniciar();
