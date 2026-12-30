/* Menú del clic derecho, el mismo de Proyect Cloud. También sale con los tres puntos o dejando el dedo puesto.
   La fila lleva data-menu (el id de su menú) y sus datos. Cada opción del menú dice qué hace:
   data-enlace="abrir"  va a la dirección que la fila tiene en data-abrir (sin ella, no sale)
   data-copia="foto"    copia esa dirección
   data-pulsa=".marcar" toca ese botón de la misma fila (si no lo tiene, no sale)
   data-abre="dNombre"  abre esa ventana; data-borra elimina después de preguntar
   data-hace="mover"    avisa con el evento «menu»; lo atiende el archivo de cada pantalla
   data-si / data-no    sale solo si la fila tiene (o no) ese dato */
(() => {
  const menus = [...document.querySelectorAll('.menu-c')];
  if (!menus.length) return;
  let menu = menus[0], datos = null, fila = null, origen = null, x = 0, y = 0;

  const poner = () => { // siempre completo dentro de la pantalla
    menu.style.left = `${Math.max(8, Math.min(x, document.documentElement.clientWidth - menu.offsetWidth - 8))}px`;
    menu.style.top = `${Math.max(8, Math.min(y, innerHeight - menu.offsetHeight - 8))}px`;
  };
  function cerrar(foco) {
    if (menu.hidden) return;
    menu.hidden = true;
    fila.classList.remove('con-menu');
    if (foco) origen?.focus();
  }
  function buscarFila(e) {
    const f = e.target.closest('#content :is(tr,li,header)');
    const con = f && (f.matches('[data-menu]') ? f : f.querySelector('[data-menu]'));
    return con && document.getElementById(con.dataset.menu) ? [f, con] : [];
  }
  function abrir(f, con, px, py, de) {
    cerrar();
    menu = document.getElementById(con.dataset.menu);
    [fila, datos, origen, x, y] = [f, con.dataset, de, px, py];
    for (const o of menu.querySelectorAll('[data-enlace],[data-copia],[data-pulsa],[data-borra],[data-si],[data-no]')) {
      const d = o.dataset;
      if (d.enlace && datos[d.enlace]) o.href = datos[d.enlace];
      o.hidden = !!((d.enlace && !datos[d.enlace]) || (d.copia && !datos[d.copia]) || (d.pulsa && !fila.querySelector(d.pulsa))
        || ('borra' in d && !datos.eliminar) || (d.si && !datos[d.si]) || (d.no && datos[d.no]));
    }
    for (const b of menu.querySelectorAll('[data-hace=mover]')) b.toggleAttribute('aria-current', b.value === datos.lugar);
    for (const n of menu.querySelectorAll('details')) n.open = false;
    fila.classList.add('con-menu');
    menu.hidden = false;
    menu.scrollTop = 0;
    poner();
    menu.focus();
  }

  document.addEventListener('contextmenu', (e) => {
    if (e.shiftKey) return; // con Mayús sale el menú del navegador
    const [f, con] = buscarFila(e);
    if (!con) return;
    e.preventDefault();
    const r = f.getBoundingClientRect(), tecla = !e.clientX && !e.clientY;
    abrir(f, con, tecla ? r.left + 20 : e.clientX, tecla ? r.top + 40 : e.clientY, f.querySelector('a'));
  });
  document.addEventListener('click', (e) => {
    const puntos = e.target.closest('.puntos-c');
    if (puntos) {
      const r = puntos.getBoundingClientRect(), [f, con] = buscarFila(e);
      if (!menu.hidden && origen === puntos) cerrar(true); else if (con) abrir(f, con, r.left, r.bottom + 2, puntos);
    } else if (!menu.contains(e.target)) cerrar();
  });
  document.addEventListener('scroll', (e) => { if (!menu.contains(e.target)) cerrar(); }, true);
  addEventListener('resize', () => cerrar());
  addEventListener('pageshow', () => cerrar());

  // ---------- ventanas ----------
  function ventana(v) {
    for (const b of v.querySelectorAll('[value=cancelar]')) b.onclick = () => v.close();
    v.onclick = (e) => { if (e.target === v) v.close(); };
    v.onclose = () => origen?.focus();
    v.showModal();
  }
  /** Pregunta antes de hacer algo delicado. */
  function preguntar(titulo, texto, boton) {
    const v = document.createElement('dialog');
    v.className = 'ventana';
    v.setAttribute('aria-labelledby', 'titulo-pregunta');
    v.innerHTML = '<form method="dialog"><h2 id="titulo-pregunta"></h2><p></p><div class="botones-ventana"><button type="button" class="boton" value="cancelar">Cancelar</button><button type="submit" class="boton peligro-lleno" value="si"></button></div></form>';
    v.querySelector('h2').textContent = titulo;
    v.querySelector('p').textContent = texto;
    v.querySelector('[value=si]').textContent = boton;
    document.body.append(v);
    ventana(v);
    return new Promise((r) => { v.onclose = () => { v.remove(); origen?.focus(); r(v.returnValue === 'si'); }; });
  }
  const csrf = () => document.querySelector('[name=csrfmiddlewaretoken]')?.value || '';
  /** Manda el cambio al servidor. Si sale bien, recarga la lista con el aviso; si no, devuelve por qué. */
  async function mandar(url, campos) {
    const cuerpo = new FormData();
    cuerpo.append('csrfmiddlewaretoken', csrf());
    for (const [k, v] of Object.entries(campos)) cuerpo.append(k, v);
    try {
      const r = await fetch(url, { method: 'POST', body: cuerpo, headers: { Accept: 'application/json' } });
      const json = await r.json();
      if (!json.ok) return json.mensaje;
      location.reload();
      return '';
    } catch {
      return 'No se pudo guardar. Inténtalo otra vez.';
    }
  }
  async function borrar(d) {
    if (!await preguntar(`¿Eliminar ${d.nombre}?`, d.pierde || 'No se puede deshacer.', 'Sí, eliminar')) return;
    const form = document.createElement('form');
    form.method = 'post';
    form.action = d.eliminar + (location.search ? '?' + new URLSearchParams({ _changelist_filters: location.search.slice(1) }) : '');
    for (const [k, v] of [['csrfmiddlewaretoken', csrf()], ['post', 'yes']]) form.append(Object.assign(document.createElement('input'), { type: 'hidden', name: k, value: v }));
    document.body.append(form);
    form.submit();
  }
  async function copiar(url) {
    const enlace = new URL(url, location.href).href;
    try { await navigator.clipboard.writeText(enlace); avisar('Enlace copiado'); } catch { prompt('Copia el enlace con Ctrl + C:', enlace); }
  }

  for (const m of menus) {
    m.addEventListener('click', (e) => {
      const o = e.target.closest('a,button');
      if (!o) return;
      const d = o.dataset, suyos = { ...datos }, f = fila;
      cerrar(!d.abre);
      if (d.pulsa) f.querySelector(d.pulsa).click();
      if (d.copia) copiar(suyos[d.copia]);
      if ('borra' in d) borrar(suyos);
      if (d.abre) {
        const v = document.getElementById(d.abre);
        v.dispatchEvent(new CustomEvent('preparar', { detail: suyos }));
        ventana(v);
        v.querySelector('input[type=text]')?.select();
      }
      if (d.hace) document.dispatchEvent(new CustomEvent('menu', { detail: { hace: d.hace, valor: o.value, datos: suyos } }));
    });
    m.addEventListener('toggle', (e) => { // una lista abierta a la vez
      if (e.target.open) for (const n of m.querySelectorAll('details')) if (n !== e.target) n.open = false;
      if (e.target.open) e.target.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest' });
      poner();
    }, true);
    m.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { e.stopPropagation(); cerrar(true); }
      if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
      e.preventDefault();
      const lista = [...m.querySelectorAll('a,button,summary')].filter((n) => n.offsetParent && (n.tagName === 'SUMMARY' || !n.closest('details:not([open])')));
      const i = lista.indexOf(document.activeElement);
      lista[e.key === 'ArrowDown' ? (i + 1) % lista.length : (i <= 0 ? lista.length : i) - 1].focus();
    });
  }
  window.menuDerecho = { mandar, preguntar };
})();
