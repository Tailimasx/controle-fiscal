// Chamadas à API com tratamento padrão de erros (módulo ES).
import { ROTULOS_CAMPOS, toast } from "./ui.js";

const CHAVE_FORMULARIO = "formulario-pendente";

/** Erro já avisado ao usuário (toast) ou que levou ao login; quem chamou só precisa liberar a tela. */
export class ErroApi extends Error {
  constructor(status, mensagem) {
    super(mensagem);
    this.status = status;
  }
}

// Mensagens em inglês do Pydantic mais comuns → pt-BR.
const TRADUCOES = [
  [/^Field required/, () => "Campo obrigatório."],
  [/^Input should be a valid integer/, () => "Informe um número inteiro."],
  [/^Input should be a valid (number|decimal)/, () => "Informe um número."],
  [/^Input should be a valid date/, () => "Data inválida."],
  [/^Input should be a valid boolean/, () => "Informe sim ou não."],
  [/^Input should be greater than or equal to (\S+)/, (m) => `Use um valor a partir de ${m[1]}.`],
  [/^Input should be less than or equal to (\S+)/, (m) => `Use um valor até ${m[1]}.`],
  [/^String should have at most (\d+) characters?/, (m) => `Use no máximo ${m[1]} caracteres.`],
  [/^Input should be '/, () => "Opção inválida."],
  [/^(JSON decode error|Input should be a valid dictionary)/, () => "Dados enviados em formato inválido."],
];

function traduzir(texto) {
  const limpo = String(texto ?? "").replace(/^Value error, /, "");
  for (const [padrao, mensagem] of TRADUCOES) {
    const achado = padrao.exec(limpo);
    if (achado) return mensagem(achado);
  }
  return limpo || "Dado inválido.";
}

// Mensagem do Pydantic: as nossas (ValueError, "Value error, ...") já são pt-BR; outra sem tradução
// conhecida ficaria em inglês na tela, então vira um texto genérico.
function traduzirPydantic(texto) {
  const original = String(texto ?? "");
  const traduzido = traduzir(original);
  return traduzido !== original || original.startsWith("Value error, ") ? traduzido : "Dado inválido.";
}

// Respostas padrão do FastAPI/Starlette (detail = frase HTTP em inglês, ex.: "Not Found") → pt-BR.
const MENSAGENS_STATUS = {
  400: "Pedido inválido.",
  401: "Sessão expirada. Entre novamente.",
  403: "Você não tem permissão para esta operação.",
  404: "Registro não encontrado.",
  405: "Operação não permitida.",
  409: "O registro mudou. Recarregue e tente de novo.",
  413: "Arquivo grande demais.",
  422: "Dados inválidos.",
  429: "Muitas tentativas. Aguarde um pouco e tente de novo.",
};
const FRASES_HTTP = new Set(["Bad Request", "Unauthorized", "Forbidden", "Not Found", "Method Not Allowed",
  "Conflict", "Payload Too Large", "Content Too Large", "Unprocessable Entity", "Unprocessable Content",
  "Too Many Requests", "Internal Server Error"]);

// O 422 vem em dois formatos: das rotas ({campo, mensagem} ou texto) e do Pydantic ({loc, msg, ...}).
function mensagensDe422(detail) {
  if (!Array.isArray(detail)) return [traduzir(detail)];
  return detail.map((item) => {
    const campo = item.campo ?? [...(item.loc ?? [])].reverse().find((parte) => typeof parte === "string");
    const rotulo = ROTULOS_CAMPOS[String(campo ?? "").split(".")[0]];
    const mensagem = item.mensagem !== undefined ? traduzir(item.mensagem) : traduzirPydantic(item.msg);
    return rotulo ? `${rotulo}: ${mensagem}` : mensagem;
  });
}

// Guarda os campos dos formulários marcados com data-preservar, para recuperar depois do novo login.
function guardarFormularios() {
  const formularios = [...document.querySelectorAll("form[data-preservar][id]")].map((form) => ({
    id: form.id,
    campos: Object.fromEntries(new FormData(form)),
  }));
  if (formularios.length) {
    sessionStorage.setItem(CHAVE_FORMULARIO, JSON.stringify({ pagina: location.pathname, formularios }));
  }
}

/** Campos guardados do formulário `id` desta página (uma vez só; depois some). Sem nada → null. */
export function formularioGuardado(id) {
  let guardado;
  try {
    guardado = JSON.parse(sessionStorage.getItem(CHAVE_FORMULARIO) || "null");
  } catch {
    sessionStorage.removeItem(CHAVE_FORMULARIO);  // valor corrompido: descarta
    return null;
  }
  if (!guardado || guardado.pagina !== location.pathname) return null;
  const achado = guardado.formularios.find((f) => f.id === id);
  if (achado) {
    guardado.formularios = guardado.formularios.filter((f) => f !== achado);
    sessionStorage.setItem(CHAVE_FORMULARIO, JSON.stringify(guardado));
  }
  return achado ? achado.campos : null;
}

/**
 * Chama a API e devolve o JSON da resposta.
 * Erros: 401 → guarda formulários e vai ao login; 409 com objeto → rejeita {conflito: detail};
 * demais (404, 422, 409 em texto, 5xx, rede) → toast com a mensagem e rejeita ErroApi.
 */
export async function api(metodo, url, corpo) {
  const opcoes = { method: metodo, headers: { Accept: "application/json" } };
  if (corpo instanceof FormData) {
    opcoes.body = corpo;  // upload: o navegador define o Content-Type (multipart) sozinho
  } else if (corpo !== undefined) {
    opcoes.headers["Content-Type"] = "application/json";
    opcoes.body = JSON.stringify(corpo);
  }

  let resposta;
  try {
    resposta = await fetch(url, opcoes);
  } catch {
    toast("erro", "Sem conexão com o servidor. Confira a rede e tente de novo.");
    throw new ErroApi(0, "Sem conexão.");
  }

  const texto = await resposta.text();
  let dados = null;
  try { dados = texto ? JSON.parse(texto) : null; } catch { dados = null; }
  if (resposta.ok) return dados;

  const detail = dados?.detail;
  const status = resposta.status;
  if (status === 401) {
    guardarFormularios();
    location.href = "/login?volta=" + encodeURIComponent(location.pathname + location.search);
    throw new ErroApi(401, "Sessão expirada.");
  }
  if (status === 409 && detail && typeof detail === "object") {
    throw { conflito: detail };
  }

  const padraoHttp = typeof detail === "string" && (FRASES_HTTP.has(detail) || detail === resposta.statusText);
  let mensagens;
  if (status === 422 && !padraoHttp) mensagens = mensagensDe422(detail);
  else if (typeof detail === "string" && status < 500 && !padraoHttp) mensagens = [detail];
  else if (status < 500) mensagens = [MENSAGENS_STATUS[status] ?? `Pedido recusado pelo servidor (código ${status}).`];
  else mensagens = [`Erro no servidor (código ${status}). Tente de novo; se continuar, avise o suporte.`];
  const mensagem = mensagens.join("\n");
  toast(status === 409 ? "aviso" : "erro", mensagem);
  throw new ErroApi(status, mensagem);
}
