// Utilitários de interface compartilhados pelas telas (módulo ES, sem dependências).

export const SITUACOES = {
  CONCLUIDO: { rotulo: "Concluído", classe: "concluido" },
  PENDENTE: { rotulo: "Pendente", classe: "pendente" },
  AGUARDANDO_CLIENTE: { rotulo: "Aguardando cliente", classe: "pendente" },
  ATRASADO: { rotulo: "Atrasado", classe: "atrasado" },
  SEM_MOVIMENTO: { rotulo: "Sem movimento", classe: "sem-movimento" },
};

export const CANAIS = { EMAIL: "E-mail", WHATSAPP: "WhatsApp", EMAIL_WHATSAPP: "E-mail e WhatsApp", OUTRO: "Outro" };

// Nomes dos campos da API como aparecem na tela (mensagens de erro e conflito).
export const ROTULOS_CAMPOS = {
  situacao: "Situação",
  data_conclusao: "Data de conclusão",
  valor: "Valor",
  data_envio: "Data de envio",
  canal: "Canal",
  responsavel_id: "Responsável",
  observacao: "Observação",
  empresa_id: "Empresa",
  tipo_obrigacao_id: "Obrigação",
  competencia: "Competência",
  razao_social: "Razão social",
  regime_atual: "Regime",
  codigo: "Código",
  cnpj: "CNPJ",
  municipio: "Município",
  insc_estadual: "Inscrição estadual",
  insc_municipal: "Inscrição municipal",
  perfil: "Perfil",
  anexo: "Anexo",
  ativo: "Ativa",
  dia_vencimento: "Dia de vencimento",
};

// ---------- toasts ----------

const DURACAO_TOAST = { sucesso: 4000, info: 5000, aviso: 7000, erro: 9000 };

/** Mostra um aviso no canto da tela. tipo: "sucesso" | "erro" | "aviso" | "info". */
export function toast(tipo, texto) {
  let pilha = document.getElementById("toasts");
  if (!pilha) {
    pilha = document.createElement("div");
    pilha.id = "toasts";
    pilha.className = "toasts";
    document.body.append(pilha);
  }
  const item = document.createElement("div");
  item.className = `toast toast-${tipo}`;
  item.setAttribute("role", tipo === "erro" ? "alert" : "status");
  const mensagem = document.createElement("p");
  mensagem.textContent = texto;
  const fechar = document.createElement("button");
  fechar.type = "button";
  fechar.className = "toast-fechar";
  fechar.textContent = "Fechar";
  fechar.addEventListener("click", () => item.remove());
  item.append(mensagem, fechar);
  pilha.append(item);
  setTimeout(() => item.remove(), DURACAO_TOAST[tipo] ?? 5000);
}

// ---------- formatação ----------

const MOEDA = new Intl.NumberFormat("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

/** 1234.5 ou "1234.50" → "1.234,50". Vazio/nulo → "". */
export function formatarMoeda(valor) {
  if (valor === null || valor === undefined || valor === "") return "";
  const numero = Number(valor);
  return Number.isFinite(numero) ? MOEDA.format(numero) : "";
}

/** "1.234,56" (ou "R$ 1.234,56", "1234.56") → 1234.56. Vazio → null; inválido → NaN. */
export function lerMoeda(texto) {
  let t = String(texto ?? "").replace(/R\$/g, "").replace(/\s/g, "");
  if (!t) return null;
  if (t.includes(",")) t = t.replace(/\./g, "").replace(",", ".");
  else if (/^\d{1,3}(\.\d{3})+$/.test(t)) t = t.replace(/\./g, ""); // "1.234" = mil duzentos e trinta e quatro
  return /^\d+(\.\d+)?$/.test(t) ? Number(t) : NaN;
}

/** "2026-11-05" → "05/11/2026"; data e hora ISO → "05/11/2026 14:32". Vazio → "". */
export function formatarData(valor) {
  if (!valor) return "";
  const texto = String(valor);
  const soData = /^(\d{4})-(\d{2})-(\d{2})$/.exec(texto);
  if (soData) return `${soData[3]}/${soData[2]}/${soData[1]}`;
  const data = new Date(texto);
  if (Number.isNaN(data.getTime())) return texto;
  return data.toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** Data e hora ISO → "14:32" (hora local). */
export function formatarHora(iso) {
  const data = new Date(iso);
  return Number.isNaN(data.getTime()) ? "" : data.toLocaleTimeString("pt-BR", { hour: "2-digit", minute: "2-digit" });
}

/** Máscara de CNPJ enquanto se digita: "111111110001" → "11.111.111/0001". Só os 14 primeiros dígitos valem. */
export function mascararCnpj(valor) {
  return String(valor ?? "").replace(/\D/g, "").slice(0, 14)
    .replace(/^(\d{2})(\d)/, "$1.$2").replace(/^(\d{2})\.(\d{3})(\d)/, "$1.$2.$3")
    .replace(/\.(\d{3})(\d)/, ".$1/$2").replace(/(\d{4})(\d)/, "$1-$2");
}

/** CNPJ guardado (só dígitos) → "11.111.111/0001-11"; vazio → ""; se não tem 14 dígitos, o texto como veio. */
export const formatarCnpj = (valor) => (String(valor ?? "").replace(/\D/g, "").length === 14 ? mascararCnpj(valor) : String(valor ?? ""));

/** "2026-11" → "11/2026". */
export const rotuloCompetencia = (c) => `${c.slice(5, 7)}/${c.slice(0, 4)}`;

/** Chip colorido da situação exibida (inclui ATRASADO, calculado pela API). */
export function chipSituacao(situacaoExibida) {
  const info = SITUACOES[situacaoExibida] ?? { rotulo: situacaoExibida || "—", classe: "sem-movimento" };
  const chip = document.createElement("span");
  chip.className = `chip chip-${info.classe}`;
  chip.textContent = info.rotulo;
  return chip;
}

// Valor de um campo em texto legível (tela de conflito). nomeDoValor: ver mostrarConflito.
function textoDoCampo(campo, valor, nomeDoValor) {
  if (valor === null || valor === undefined || valor === "") return "(vazio)";
  const nome = nomeDoValor?.(campo, valor);
  if (nome) return nome;
  if (campo === "situacao") return SITUACOES[valor]?.rotulo ?? String(valor);
  if (campo === "canal") return CANAIS[valor] ?? String(valor);
  if (campo === "valor") return formatarMoeda(valor);
  if (campo.startsWith("data_") || campo === "competencia") return formatarData(valor);
  if (typeof valor === "boolean") return valor ? "Sim" : "Não";
  return String(valor);
}

// ---------- formulários ----------

/** Mostra (ou, com mensagem vazia, limpa) o erro de um campo: `<p id="erro-campo">` junto dele. */
export function mostrarErroCampo(form, campo, mensagem) {
  const entrada = form.elements[campo];
  const erro = form.querySelector(`#erro-${campo}`);
  entrada.setAttribute("aria-invalid", String(Boolean(mensagem)));
  erro.textContent = mensagem ?? "";
  erro.hidden = !mensagem;
}

// ---------- painel lateral ----------

let painel = null;
let focoAnterior = null;
let focoAoFechar = null;
let aoFechar = null;

function fecharComEsc(evento) {
  if (evento.key === "Escape" && !document.querySelector("dialog[open]")) fecharPainelLateral();
}

/**
 * Abre (ou troca o conteúdo de) o painel à direita da área de trabalho. Retorna o painel.
 * opcoes.focoAoFechar (opcional): () → elemento que recebe o foco ao fechar; sem ele (ou se ele
 * não devolver nada), o foco volta para onde estava quando o painel abriu.
 * opcoes.aoFechar (opcional): () → chamado quando o painel fecha (não ao trocar o conteúdo).
 */
export function abrirPainelLateral(conteudo, opcoes = {}) {
  focoAoFechar = opcoes.focoAoFechar ?? null;
  aoFechar = opcoes.aoFechar ?? null;
  if (!painel) {
    painel = document.createElement("aside");
    painel.className = "painel-lateral";
    painel.setAttribute("aria-label", "Detalhe");
    painel.tabIndex = -1;
    const fechar = document.createElement("button");
    fechar.type = "button";
    fechar.className = "botao botao-fantasma painel-lateral-fechar";
    fechar.textContent = "Fechar";
    fechar.addEventListener("click", fecharPainelLateral);
    const corpo = document.createElement("div");
    corpo.className = "painel-lateral-corpo";
    painel.append(fechar, corpo);
    document.body.append(painel);
    document.addEventListener("keydown", fecharComEsc);
    focoAnterior = document.activeElement;
  }
  painel.querySelector(".painel-lateral-corpo").replaceChildren(conteudo);
  painel.focus();
  return painel;
}

export function fecharPainelLateral() {
  if (!painel) return;
  painel.remove();
  painel = null;
  document.removeEventListener("keydown", fecharComEsc);
  const destino = focoAoFechar?.() ?? focoAnterior;
  if (destino?.isConnected) destino.focus();
  focoAnterior = null;
  focoAoFechar = null;
  const avisar = aoFechar;
  aoFechar = null;
  avisar?.();
}

// ---------- conflito de edição ----------

/**
 * Mostra, para cada campo em conflito, "seu valor × valor atual de Fulana (hh:mm)" com um botão por lado.
 * detail: corpo do 409 ({mensagem, campos, atual, atualizado_por, atualizado_em}).
 * meusValores: {campo: valor que a pessoa digitou}.
 * nomeDoValor (opcional): (campo, valor) → texto no lugar do valor cru (ex.: nome do responsável pelo id);
 * sem retorno, vale o texto padrão.
 * Resolve {campo: "meu" | "atual"} ao confirmar, ou null se cancelar.
 */
export function mostrarConflito(detail, meusValores, nomeDoValor) {
  return new Promise((resolver) => {
    const quem = detail.atualizado_por || "outra pessoa";
    const hora = formatarHora(detail.atualizado_em);
    const escolhas = {};

    const dialogo = document.createElement("dialog");
    dialogo.className = "dialogo-conflito";
    dialogo.setAttribute("aria-labelledby", "conflito-titulo");

    const titulo = document.createElement("h2");
    titulo.id = "conflito-titulo";
    titulo.textContent = "Outra pessoa alterou este registro";
    const explicacao = document.createElement("p");
    explicacao.textContent = `${detail.mensagem ?? ""} Escolha, para cada campo, qual valor deve ficar.`;

    const tabela = document.createElement("table");
    tabela.className = "tabela";
    const cabecalho = tabela.createTHead().insertRow();
    for (const texto of ["Campo", "Seu valor", `Valor atual de ${quem}${hora ? ` (${hora})` : ""}`]) {
      const th = document.createElement("th");
      th.scope = "col";
      th.textContent = texto;
      cabecalho.append(th);
    }

    const confirmar = document.createElement("button");
    confirmar.type = "button";
    confirmar.className = "botao botao-primario";
    confirmar.textContent = "Confirmar escolhas";
    confirmar.disabled = true;

    const corpo = tabela.createTBody();
    for (const campo of detail.campos) {
      const linha = corpo.insertRow();
      const nome = document.createElement("th");
      nome.scope = "row";
      nome.textContent = ROTULOS_CAMPOS[campo] ?? campo;
      linha.append(nome);
      const botoes = [];
      for (const [lado, valor, rotulo] of [["meu", meusValores?.[campo], "Manter o meu"],
                                           ["atual", detail.atual?.[campo], "Usar o atual"]]) {
        const celula = linha.insertCell();
        const texto = document.createElement("span");
        texto.className = "conflito-valor";
        texto.textContent = textoDoCampo(campo, valor, nomeDoValor);
        const botao = document.createElement("button");
        botao.type = "button";
        botao.className = "botao botao-pequeno";
        botao.textContent = rotulo;
        botao.setAttribute("aria-pressed", "false");
        botao.addEventListener("click", () => {
          escolhas[campo] = lado;
          for (const b of botoes) b.setAttribute("aria-pressed", String(b === botao));
          confirmar.disabled = detail.campos.some((c) => !(c in escolhas));
        });
        botoes.push(botao);
        celula.append(texto, botao);
      }
    }

    const cancelar = document.createElement("button");
    cancelar.type = "button";
    cancelar.className = "botao";
    cancelar.textContent = "Cancelar";

    const acoes = document.createElement("div");
    acoes.className = "acoes";
    acoes.append(cancelar, confirmar);
    dialogo.append(titulo, explicacao, tabela, acoes);
    document.body.append(dialogo);

    let resultado = null;
    cancelar.addEventListener("click", () => dialogo.close());
    confirmar.addEventListener("click", () => { resultado = { ...escolhas }; dialogo.close(); });
    dialogo.addEventListener("close", () => { dialogo.remove(); resolver(resultado); }); // Esc também fecha
    dialogo.showModal();
  });
}
