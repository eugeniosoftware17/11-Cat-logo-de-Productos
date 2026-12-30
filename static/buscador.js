// Busca con cada letra, sin recargar la página: solo cambia la lista. Sin JavaScript se busca con Enter.
(() => {
  const form = document.getElementById('changelist-search'), campo = document.getElementById('searchbar');
  let espera, pedido;
  async function buscar() {
    pedido?.abort();
    const actual = pedido = new AbortController();
    const url = '?' + new URLSearchParams(new FormData(form));
    try {
      const respuesta = await fetch(url, { signal: actual.signal });
      const pagina = new DOMParser().parseFromString(await respuesta.text(), 'text/html');
      const nueva = pagina.getElementById('changelist');
      if (!nueva) return location.reload();  // se cerró la sesión
      if (actual.signal.aborted) return;
      document.getElementById('changelist').replaceWith(nueva);
      history.replaceState(null, '', url);
      const casillas = document.querySelectorAll('#result_list input.action-select');
      if (casillas.length && window.Actions) window.Actions(casillas);
    } catch (error) {
      if (error.name !== 'AbortError') form.submit();
    }
  }
  campo.addEventListener('input', () => { clearTimeout(espera); pedido?.abort(); espera = setTimeout(buscar, 200); });
})();
