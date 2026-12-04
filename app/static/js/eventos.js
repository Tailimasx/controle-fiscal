// Tempo real (SSE): mantém a conexão com o servidor, mostra o estado no topo e repassa os avisos às telas
// (módulo ES, carregado por todas as páginas). As telas escutam em `window`:
//   "mudanca"    detail = evento do servidor + `proprio` (true se veio da pessoa logada, em qualquer aba);
//   "recarregar" depois de uma reconexão, ou na primeira conexão se a tela já carregou os dados (eventos
//                podem ter sido perdidos): a tela deve buscar tudo de novo.
// Cada tela chama avisarTelaCarregada() quando termina a primeira carga.
import { api } from "./api.js";

const FALHAS_ATE_SEM_CONEXAO = 3;
const ESPERA_RECONEXAO_MS = 3000;
const USUARIO_ID = Number(document.body.dataset.usuarioId);

// Filtros lembrados por aba do navegador (sessionStorage não é dividido entre abas, então uma não mexe na
// outra): ao voltar a uma tela pelo menu (endereço sem filtros), reaproveita os últimos usados nela.
// Roda antes do script da tela, que lê os filtros do endereço.
const CHAVE_FILTROS = `filtros:${location.pathname}`;
const filtrosGuardados = sessionStorage.getItem(CHAVE_FILTROS);
if (!location.search && filtrosGuardados) history.replaceState(history.state, "", location.pathname + filtrosGuardados);
window.addEventListener("pagehide", () => sessionStorage.setItem(CHAVE_FILTROS, location.search));

const indicador = document.getElementById("indicador-conexao");
const texto = indicador.querySelector(".indicador-texto");
const hora = indicador.querySelector(".indicador-hora");

let fonte = null;
let falhas = 0;
let perdeuConexao = false;
let primeiraConexao = true;
let telaCarregada = false;

/** A tela já buscou os dados: se o servidor ainda não estava conectado nessa hora, a conexão pede o recarregamento. */
export function avisarTelaCarregada() {
  telaCarregada = true;
}

function mostrarEstado(estado, rotulo) {
  indicador.dataset.estado = estado;
  texto.textContent = rotulo;
}

function marcarAtualizacao() {
  hora.textContent = `Atualizado às ${new Date().toLocaleTimeString("pt-BR")}`;
}

function conectar() {
  fonte = new EventSource("/api/eventos");
  fonte.addEventListener("open", () => {
    falhas = 0;
    mostrarEstado("conectado", "Conectado");
    marcarAtualizacao();
    // entre o primeiro GET da tela e a abertura do fluxo pode ter passado uma mudança
    if (perdeuConexao || (primeiraConexao && telaCarregada)) window.dispatchEvent(new Event("recarregar"));
    perdeuConexao = false;
    primeiraConexao = false;
  });
  // O servidor manda "ping" a cada 15 s: com o sistema parado, o "Atualizado às" mostra que a conexão está viva.
  fonte.addEventListener("ping", marcarAtualizacao);
  fonte.addEventListener("mudanca", (mensagem) => {
    let evento;
    try { evento = JSON.parse(mensagem.data); } catch { return; }
    evento.proprio = (evento.por_id ?? evento.usuario?.id) === USUARIO_ID;
    marcarAtualizacao();
    window.dispatchEvent(new CustomEvent("mudanca", { detail: evento }));
  });
  // O navegador tenta reconectar sozinho (a cada 3 s, "retry" do servidor) e avisa "error" a cada tentativa.
  fonte.addEventListener("error", () => {
    perdeuConexao = true;
    falhas += 1;
    if (falhas >= FALHAS_ATE_SEM_CONEXAO) mostrarEstado("desconectado", "Sem conexão");
    else mostrarEstado("reconectando", "Reconectando…");
    if (fonte.readyState === EventSource.CLOSED) {
      // Desistiu (resposta que não é o fluxo, ex.: 401 ou 502): tentamos de novo por conta própria.
      setTimeout(verificarSessaoEConectar, ESPERA_RECONEXAO_MS);
    }
  });
}

async function verificarSessaoEConectar() {
  try {
    const resposta = await fetch("/api/me", { headers: { Accept: "application/json" } });
    if (resposta.status === 401) {
      // Sessão expirou: api.js guarda o que foi digitado e leva ao login.
      await api("GET", "/api/me").catch(() => {});
      return;
    }
  } catch { /* servidor fora do ar: o EventSource segue tentando */ }
  conectar();
}

// Volta pelo botão "voltar" de uma página guardada em cache: a conexão antiga foi fechada.
window.addEventListener("pageshow", (evento) => {
  if (evento.persisted && fonte?.readyState === EventSource.CLOSED) {
    perdeuConexao = true;
    conectar();
  }
});

conectar();
