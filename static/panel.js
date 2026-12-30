// Lo común del panel: tema, menú, avisos, fecha y tablas en el celular
(() => {
  const $ = (id) => document.getElementById(id);
  const raiz = document.documentElement;
  const guardar = (k, v) => { try { localStorage.setItem(k, v); } catch { /* sin almacenamiento */ } };

  // Tema blanco o negro
  const tema = $('btnTema');
  if (tema) {
    const nombrar = () => { tema.textContent = raiz.classList.contains('negro') ? 'Tema blanco' : 'Tema negro'; };
    tema.onclick = () => {
      const negro = raiz.classList.toggle('negro');
      raiz.dataset.theme = negro ? 'dark' : 'light';
      guardar('theme', raiz.dataset.theme);
      nombrar();
    };
    nombrar();
  }

  // Menú de la persona: se cierra al tocar fuera o con Escape
  const persona = $('btnUsuario');
  if (persona) {
    document.addEventListener('click', (e) => { if (persona.open && !persona.contains(e.target)) persona.open = false; });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && persona.open) { persona.open = false; persona.querySelector('summary').focus(); } });
  }

  // En el celular el menú se desliza; en la PC el mismo botón lo deja solo con íconos (se recuerda)
  const boton = $('btnMenu');
  if (boton) {
    const pc = matchMedia('(min-width:821px)');
    const abrir = (si) => { raiz.classList.toggle('menu-abierto', si); boton.setAttribute('aria-expanded', si); };
    const nombrar = () => {
      const chico = raiz.classList.contains('chico') && pc.matches;
      boton.setAttribute('aria-label', !pc.matches ? 'Abrir menú' : chico ? 'Mostrar el menú completo' : 'Dejar solo los íconos');
      boton.setAttribute('aria-expanded', pc.matches ? !chico : raiz.classList.contains('menu-abierto'));
      for (const a of document.querySelectorAll('.lateral .menu > a')) { if (chico) a.title = a.querySelector('.mt').textContent; else a.removeAttribute('title'); }
    };
    nombrar();
    pc.addEventListener('change', () => { raiz.classList.remove('menu-abierto'); nombrar(); });
    boton.onclick = () => {
      if (!pc.matches) return abrir(!raiz.classList.contains('menu-abierto'));
      guardar('menu_chico', raiz.classList.toggle('chico') ? '1' : '');
      nombrar();
    };
    $('fondoMenu').onclick = () => abrir(false);
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && raiz.classList.contains('menu-abierto')) abrir(false); });
  }

  for (const e of document.querySelectorAll('[data-fecha]')) e.textContent = new Date().toLocaleDateString('es-DO', { day: '2-digit', month: 'long', year: 'numeric' });

  // En el celular cada fila es una tarjeta: cada celda lleva el nombre de su columna
  function etiquetar() {
    for (const tabla of document.querySelectorAll('#content table')) {
      const titulos = [...tabla.querySelectorAll('thead th')].map((th) => (th.querySelector('.text') || th).textContent.replace(/[↕↑↓]/g, '').trim());
      if (titulos.length) for (const fila of tabla.tBodies[0]?.rows || []) [...fila.cells].forEach((c, i) => { if (!c.dataset.label) c.dataset.label = titulos[i] || ''; });
    }
  }
  etiquetar();
  new MutationObserver((cambios) => { if (cambios.some((c) => [...c.addedNodes].some((n) => n.nodeType === 1 && (n.matches('tr') || n.querySelector('tr'))))) etiquetar(); })
    .observe($('content') || document.body, { childList: true, subtree: true });

  // Cada aviso se cierra solo; los errores duran más para alcanzar a leerlos
  function cierraSolo(aviso, i = 0) {
    const cerrar = () => { aviso.classList.add('saliendo'); setTimeout(() => aviso.remove(), 300); };
    const x = document.createElement('button');
    x.type = 'button'; x.className = 'cerrar-aviso'; x.setAttribute('aria-label', 'Cerrar aviso'); x.textContent = '×';
    x.onclick = cerrar;
    aviso.append(x);
    setTimeout(cerrar, (aviso.classList.contains('error') ? 9000 : 5000) + i * 600);
  }
  document.querySelectorAll('ul.messagelist li').forEach(cierraSolo);

  // Un aviso sin recargar la página
  window.avisar = (texto, ok = true) => {
    let lista = document.querySelector('ul.messagelist');
    if (!lista) document.body.append(lista = Object.assign(document.createElement('ul'), { className: 'messagelist' }));
    const li = Object.assign(document.createElement('li'), { className: ok ? 'success' : 'error', textContent: texto });
    cierraSolo(li);
    lista.append(li);
  };
})();

// Al pasar el cursor por una foto, se muestra más grande al lado. Solo con ratón: en el celular no hay cursor.
(() => {
  if (!matchMedia('(hover:hover) and (pointer:fine)').matches) return;
  const FOTOS = '#content img.miniatura, #content a.archivo img';
  const caja = document.createElement('div');
  caja.className = 'foto-grande';
  caja.hidden = true;
  caja.setAttribute('aria-hidden', 'true');
  const grande = caja.appendChild(document.createElement('img'));
  grande.alt = '';
  document.body.append(caja);
  let espera, actual;

  const quitar = () => { clearTimeout(espera); actual = null; caja.hidden = true; };
  function mostrar(foto) {
    const r = foto.getBoundingClientRect(), aire = 16;
    const derecha = innerWidth - r.right - aire * 2, izquierda = r.left - aire * 2;
    const lado = Math.min(440, innerHeight - aire * 2, Math.max(derecha, izquierda));
    if (lado <= Math.max(r.width, r.height)) return; // no hay espacio para verla más grande
    caja.style.width = caja.style.height = `${lado}px`;
    caja.style.left = `${derecha >= lado || derecha >= izquierda ? r.right + aire : r.left - aire - lado}px`;
    caja.style.top = `${Math.min(Math.max(aire, r.top + r.height / 2 - lado / 2), innerHeight - lado - aire)}px`;
    grande.src = foto.currentSrc || foto.src;
    caja.hidden = false;
  }
  document.addEventListener('mouseover', (e) => {
    const foto = e.target.closest('.field-miniatura a')?.querySelector('img') || e.target.closest(FOTOS);
    if (foto === actual) return;
    quitar();
    if (!foto || document.querySelector('.menu-c:not([hidden])')) return; // con el menú abierto no estorba
    actual = foto;
    espera = setTimeout(() => { if (foto.isConnected) mostrar(foto); }, 150);
  });
  document.documentElement.addEventListener('mouseleave', quitar);
  for (const evento of ['scroll', 'click', 'contextmenu', 'keydown']) addEventListener(evento, quitar, { capture: true, passive: true });
})();
