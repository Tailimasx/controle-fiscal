// Formulário do lançamento (vem de _form_lancamento.html) e exclusão, compartilhados pelo Controle mensal
// e pela tela Lançamentos (módulo ES). A gravação (salvar só o que mudou, conflito) está em edicao.js.
import { api } from "./api.js";
import { formatarMoeda, lerMoeda, mostrarErroCampo, toast } from "./ui.js";

export const CAMPOS = ["situacao", "data_conclusao", "valor", "data_envio", "canal", "responsavel_id", "observacao"];

// ---------- formulário ----------

/** Valores do formulário no formato da API (vazio → null; valor → número, NaN se inválido). */
export function valoresDoFormulario(form) {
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

/**
 * Registro da API no mesmo formato de valoresDoFormulario (o valor vem como texto "1234.50").
 * Observação importada pode ter "\r\n"; o <textarea> sempre devolve "\n".
 */
export function normalizarCampo(campo, valor) {
  if (valor === undefined || valor === null || valor === "") return null;
  if (campo === "valor") return Number(valor);
  return campo === "observacao" ? valor.replace(/\r\n/g, "\n") : valor;
}

export function preencherFormulario(form, valores) {
  const el = form.elements;
  el.situacao.value = valores.situacao ?? "PENDENTE";
  el.data_conclusao.value = valores.data_conclusao ?? "";
  el.valor.value = formatarMoeda(valores.valor);
  el.data_envio.value = valores.data_envio ?? "";
  el.canal.value = valores.canal ?? "";
  el.responsavel_id.value = valores.responsavel_id ? String(valores.responsavel_id) : "";
  el.observacao.value = valores.observacao ?? "";
}

/** Opções do select Responsável: usuários ativos, mais o responsável atual se estiver inativo. */
export function preencherResponsavelDoForm(form, registro, usuarios, nomes) {
  const select = form.elements.responsavel_id;
  select.replaceChildren(new Option("(sem responsável)", ""), ...usuarios.map((u) => new Option(u.nome, String(u.id))));
  const id = registro?.responsavel_id;
  if (id && !usuarios.some((u) => u.id === id)) {
    select.append(new Option(`${nomes.get(id) ?? `Usuário ${id}`} (inativo)`, String(id)));
  }
}

/** Valida os campos que o navegador não valida; mostra o erro junto do campo e põe o foco no primeiro. */
export function validar(form, valores) {
  const erros = {
    valor: Number.isNaN(valores.valor) ? "Valor inválido. Use um número positivo no formato 1.234,56." : null,
    canal: valores.data_envio && !valores.canal ? "Informe o canal: há data de envio." : null,
  };
  for (const [campo, mensagem] of Object.entries(erros)) mostrarErroCampo(form, campo, mensagem);
  const primeiro = Object.keys(erros).find((c) => erros[c]);
  if (primeiro) form.elements[primeiro].focus();
  return !primeiro;
}

/** Linha "Lançado por Fulana · origem Planilha!B2" do painel (escondida se não houver nada a dizer). */
export function mostrarOrigem(conteudo, atividade) {
  const origem = conteudo.querySelector(".lancamento-origem");
  if (atividade && (atividade.responsavel_nome || atividade.origem_celula)) {
    origem.textContent = [atividade.responsavel_nome && `Lançado por ${atividade.responsavel_nome}`,
                          atividade.origem_celula && `origem ${atividade.origem_celula}`].filter(Boolean).join(" · ");
    origem.hidden = false;
  }
}

/** Liga o envio do formulário e o botão "Excluir" com a confirmação em duas etapas. */
export function ligarFormulario(form, { aoSalvar, aoExcluir }) {
  form.addEventListener("submit", (evento) => { evento.preventDefault(); aoSalvar(); });
  const confirmacao = form.querySelector(".confirmar-exclusao");
  form.querySelector('[data-acao="excluir"]').addEventListener("click", () => {
    confirmacao.hidden = false;
    confirmacao.querySelector('[data-acao="cancelar-exclusao"]').focus();
  });
  confirmacao.querySelector('[data-acao="cancelar-exclusao"]').addEventListener("click", () => { confirmacao.hidden = true; });
  confirmacao.querySelector('[data-acao="confirmar-exclusao"]').addEventListener("click", aoExcluir);
}

/** Nome mostrado na tela de conflito no lugar do valor cru (responsável pelo id). */
export const nomeParaConflito = (nomes) => (campo, valor) =>
  campo === "responsavel_id" ? (nomes.get(Number(valor)) ?? `Usuário ${valor}`) : undefined;

/** Como o fluxo de edição (edicao.js) lê e grava um lançamento. */
export const ESQUEMA_LANCAMENTO = {
  nome: "lançamento",
  campos: CAMPOS,
  url: "/api/atividades",
  normalizar: normalizarCampo,
  ler: valoresDoFormulario,
  preencher: preencherFormulario,
};

/**
 * Exclui o lançamento (com a version carregada). Devolve "excluido", "sumiu" (404: outra pessoa já excluiu),
 * "conflito" (alguém alterou depois que abriu; já avisou, nada foi excluído) ou "erro" (api.js já avisou).
 */
export async function excluirAtividade(atividade) {
  try {
    await api("DELETE", `/api/atividades/${atividade.id}?version=${atividade.version}`);
  } catch (erro) {
    if (erro?.status === 404) return "sumiu";
    if (erro?.conflito) {
      toast("aviso", `${erro.conflito.mensagem} Nada foi excluído; confira os dados atuais.`);
      return "conflito";
    }
    return "erro";
  }
  toast("sucesso", "Lançamento excluído.");
  return "excluido";
}
