// Tempo real nas telas de lista (Lançamentos, Empresas, Obrigações, Painel): recarrega quando outra pessoa
// muda algo, sem apagar o que está digitado (quem recarrega só redesenha a lista) (módulo ES).
const ESPERA_MS = 150;

/**
 * Chama `recarregar` quando chega uma mudança que `relevante(evento)` aceita e depois de uma reconexão.
 * Vários avisos seguidos (ex.: abrir competência) viram uma chamada só.
 */
export function recarregarAoMudar(relevante, recarregar) {
  let agendada = null;
  const agendar = () => {
    clearTimeout(agendada);
    agendada = setTimeout(recarregar, ESPERA_MS);
  };
  window.addEventListener("mudanca", ({ detail }) => { if (relevante(detail)) agendar(); });
  window.addEventListener("recarregar", agendar);
}
