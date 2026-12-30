(() => {
  // ---------- elegir la principal (BEBIDAS) y después la subcategoría (RON) ----------
  function separar(select) {
    const todas = [...select.options].filter((o) => o.value).map((o) => ({ id: o.value, nombre: o.dataset.nombre, padre: o.dataset.padre }));
    if (!todas.length) return;
    const elegida = todas.find((c) => c.id === select.value);
    const pedida = new URLSearchParams(location.search).get('principal');
    const etiqueta = document.querySelector(`label[for="${select.id}"]`);

    const principal = document.createElement('select');
    principal.id = `${select.id}_principal`;
    principal.required = select.required;
    principal.add(new Option('Elige la categoría', ''));
    for (const c of todas) if (!c.padre) principal.add(new Option(c.nombre, c.id));
    principal.value = elegida ? elegida.padre || elegida.id : pedida || '';
    if (principal.selectedIndex < 0) principal.value = '';
    if (etiqueta) etiqueta.htmlFor = principal.id;

    const caja = document.createElement('div');
    caja.className = 'subcategoria';
    const titulo = document.createElement('label');
    titulo.htmlFor = select.id;
    titulo.textContent = 'Subcategoría (opcional)';
    select.before(principal, caja);
    caja.append(titulo, select);

    function llenar(valor = '') {
      const dentro = todas.filter((c) => principal.value && c.padre === principal.value);
      select.replaceChildren();
      if (dentro.length) {
        select.add(new Option('Sin subcategoría', principal.value)); // si no elige ninguna, se guarda en la principal
        for (const c of dentro) select.add(new Option(c.nombre, c.id));
      } else {
        select.add(new Option('', principal.value)); // la principal no tiene subcategorías: va en ella
      }
      select.value = dentro.length && valor ? valor : principal.value;
      caja.hidden = !dentro.length;
    }
    principal.addEventListener('change', () => { llenar(); if (!caja.hidden) select.focus(); });
    llenar(elegida?.id);
  }

  // ---------- qué ve cada sistema: la principal marcada incluye a todas las suyas ----------
  function agrupar(grupo) {
    const [principal, ...dentro] = grupo.querySelectorAll('input[type=checkbox]');
    const antes = new Map(dentro.map((c) => [c, c.checked]));
    const poner = () => {
      for (const c of dentro) {
        c.checked = principal.checked || antes.get(c);
        c.disabled = principal.checked;
      }
    };
    for (const c of dentro) c.addEventListener('change', () => antes.set(c, c.checked));
    principal.addEventListener('change', poner);
    poner();
  }

  function empezar() {
    document.querySelectorAll('select.elige-categoria').forEach(separar);
    document.querySelectorAll('.casillas-grupo').forEach(agrupar);
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', empezar); else empezar();
})();
