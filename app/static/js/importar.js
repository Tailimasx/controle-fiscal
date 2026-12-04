// Tela Importar/Exportar: envio da planilha de referência (só o administrador) e resumo da importação.
import { api } from "./api.js";
import { avisarTelaCarregada } from "./eventos.js";
import { toast } from "./ui.js";

const secao = document.getElementById("importacao");
const mensagem = document.getElementById("importacao-mensagem");
const formulario = document.getElementById("form-envio");
const campoArquivo = document.getElementById("arquivo");
const botao = document.getElementById("botao-enviar");
const resumo = document.getElementById("importacao-resumo");
const ehAdmin = secao.dataset.admin === "sim";

let enviando = false;

/** Desenha a tela conforme o estado do servidor: { ja_importada, resumo_markdown }. */
function desenhar(estado) {
  // textContent: o resumo é texto puro (nunca HTML)
  resumo.textContent = estado.resumo_markdown ?? "";
  resumo.hidden = !estado.resumo_markdown;
  formulario.hidden = !(ehAdmin && !estado.ja_importada);
  if (estado.ja_importada) mensagem.textContent = "A planilha de referência já foi importada.";
  else if (ehAdmin) mensagem.textContent = "Escolha o arquivo da planilha de referência (.xlsx) e envie. Só é possível importar uma vez.";
  else mensagem.textContent = "A planilha ainda não foi importada. Peça ao administrador (Fiscal 1).";
  secao.setAttribute("aria-busy", "false");
}

async function carregar() {
  try {
    desenhar(await api("GET", "/api/importacao"));
  } catch {
    mensagem.textContent = "Não foi possível carregar o estado da importação. Recarregue a página.";
    secao.setAttribute("aria-busy", "false");
  }
}

formulario.addEventListener("submit", async (evento) => {
  evento.preventDefault();
  const arquivo = campoArquivo.files[0];
  if (!arquivo) {
    toast("aviso", "Escolha o arquivo .xlsx da planilha.");
    return;
  }
  enviando = true;
  botao.disabled = campoArquivo.disabled = true;
  mensagem.textContent = "Importando… isso pode levar até um minuto.";
  try {
    const dados = new FormData();
    dados.append("arquivo", arquivo);
    const resposta = await api("POST", "/api/importar", dados);
    toast("sucesso", `Planilha importada: ${resposta.empresas} empresas e ${resposta.atividades} lançamentos.`);
  } catch {
    // api.js já mostrou o motivo (arquivo inválido, já importada, sem permissão...)
  } finally {
    enviando = false;
    botao.disabled = campoArquivo.disabled = false;
    await carregar();
  }
});

// Outra pessoa importou, ou a conexão voltou: busca o estado de novo (não interrompe um envio em andamento).
window.addEventListener("mudanca", ({ detail }) => {
  if (detail.entidade === "importacao" && !enviando) carregar();
});
window.addEventListener("recarregar", () => { if (!enviando) carregar(); });

carregar().then(avisarTelaCarregada);
