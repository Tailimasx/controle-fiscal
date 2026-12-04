// Gravação de um registro editável (lançamento ou empresa) pelo painel lateral: salva só os campos alterados,
// junta o que outra pessoa mudou e resolve conflitos (módulo ES). Cada tela descreve o registro num `esquema`:
//   nome        como aparece nas mensagens ("lançamento", "cadastro")
//   campos      campos editáveis, na ordem da API
//   url         rota da API do registro ("/api/atividades"); PUT e GET em `${url}/${id}`
//   normalizar  (campo, valor da API) → valor no formato de `ler`
//   ler         (form) → {campo: valor} no formato da API
//   preencher   (form, valores) → coloca os valores no formulário
import { api } from "./api.js";
import { mostrarConflito, ROTULOS_CAMPOS, toast } from "./ui.js";

/** O formulário está igual ao registro `base`? (valor inválido, NaN, conta como diferença) */
export const semAlteracoes = (esquema, valores, base) =>
  esquema.campos.every((c) => valores[c] === esquema.normalizar(c, base[c]));

/** Guarda o registro como foi carregado (para "de"/"vistos" ao salvar) também num campo oculto, que sobrevive ao login. */
export function carregar(ctx, registro) {
  ctx.registro = registro;
  ctx.form.elements._carregado.value = registro ? JSON.stringify(registro) : "";
}

// Envia só os campos alterados: "de" = valor como foi carregado, "para" = valor do formulário.
function montarEdicao(esquema, carregado, valores) {
  const alteracoes = {};
  for (const campo of esquema.campos) {
    if (valores[campo] !== esquema.normalizar(campo, carregado[campo])) {
      alteracoes[campo] = { de: carregado[campo] ?? null, para: valores[campo] };
    }
  }
  if (!Object.keys(alteracoes).length) return null;
  const vistos = Object.fromEntries(esquema.campos.map((c) => [c, carregado[c] ?? null]));
  return { version: carregado.version, alteracoes, vistos };
}

/**
 * Grava a edição de `ctx` ({registro, form}). `ganchos` liga o fluxo à tela:
 *   esquema        ver acima
 *   ativo(ctx)     o painel de `ctx` ainda é o que está na tela? (depois de cada await só mexe no formulário se sim)
 *   atualizar()    busca os dados da tela de novo
 *   aoSumir(ctx)   404: outra pessoa excluiu o registro
 *   aoGravar(ctx)  (opcional) gravou, antes de o formulário receber o registro novo
 *   nomeDoValor    (opcional) ver mostrarConflito
 */
export async function enviarEdicao(ctx, valores, ganchos) {
  const { esquema } = ganchos;
  const corpo = montarEdicao(esquema, ctx.registro, valores);
  if (!corpo) {
    toast("info", `Nada mudou desde que o ${esquema.nome} foi aberto.`);
    return;
  }
  let resposta;
  try {
    resposta = await api("PUT", `${esquema.url}/${ctx.registro.id}`, corpo);
  } catch (erro) {
    if (erro?.conflito && ganchos.ativo(ctx)) await resolverConflito(ctx, erro.conflito, valores, ganchos);
    else if (erro?.conflito) {
      toast("aviso", `${erro.conflito.mensagem} Nada foi gravado.`);
      await ganchos.atualizar();
    } else if (erro?.status === 404) await ganchos.aoSumir(ctx);
    return;
  }
  const { registro, mesclados } = resposta;
  if (ganchos.ativo(ctx)) {
    ganchos.aoGravar?.(ctx);
    carregar(ctx, registro);
    esquema.preencher(ctx.form, registro);  // inclui o que outra pessoa mudou (mesclados)
  }
  toast("sucesso", "Salvo.");
  if (mesclados.length) {
    const campos = mesclados.map((c) => ROTULOS_CAMPOS[c] ?? c).join(", ");
    toast("info", `Outra pessoa atualizou ${campos} enquanto você editava. Os valores novos já estão no formulário.`);
  }
  await ganchos.atualizar();
}

/**
 * Conflito (409): outra pessoa mudou um campo que esta pessoa também mudou, e nada foi gravado.
 * Ela escolhe, por campo em conflito, o próprio valor ou o atual. Depois o formulário passa a partir do
 * registro atual (nova version): fica o que ela digitou nos campos em que mudou algo e escolheu "meu"
 * (ou que não estavam em conflito), e o valor atual no resto. Salvar de novo então manda "de" = valor atual.
 */
async function resolverConflito(ctx, detail, digitado, ganchos) {
  const { esquema } = ganchos;
  const escolhas = await mostrarConflito(detail, digitado, ganchos.nomeDoValor);
  if (!escolhas) {
    toast("aviso", "Nada foi gravado. O que você digitou continua no formulário.");
    return;
  }
  const anterior = ctx.registro;
  const atual = { ...anterior, ...detail.atual };  // detail.atual: campos editáveis + id + version
  const final = {};
  for (const campo of esquema.campos) {
    const mudou = digitado[campo] !== esquema.normalizar(campo, anterior[campo]);
    final[campo] = mudou && escolhas[campo] !== "atual" ? digitado[campo] : atual[campo];
  }
  carregar(ctx, atual);
  esquema.preencher(ctx.form, final);
  const valores = esquema.ler(ctx.form);
  if (semAlteracoes(esquema, valores, atual)) {
    // Ficou tudo como está no servidor: só atualiza a tela.
    toast("info", "Mantidos os valores atuais. Nada mais a gravar.");
    try {
      const registro = await api("GET", `${esquema.url}/${atual.id}`);
      if (ganchos.ativo(ctx)) carregar(ctx, registro);
    } catch { /* api.js já avisou */ }
    await ganchos.atualizar();
    return;
  }
  await enviarEdicao(ctx, valores, ganchos);  // pode dar novo conflito, se alguém gravou de novo nesse meio-tempo
}
