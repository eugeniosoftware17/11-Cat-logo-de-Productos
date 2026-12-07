// Explorador del alojamiento. Nada recarga la página completa: se pide la página por detrás
// y solo se cambia lo que está dentro de #explorador.
(() => {
  const $ = (id) => document.getElementById(id);
  const zona = () => $('explorador');
  const csrf = () => document.querySelector('[name=csrfmiddlewaretoken]')?.value || '';
  const tamano = (n) => n < 1048576 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1048576).toFixed(1)} MB`;

  // ---------- avisos (los mismos de arriba a la derecha) ----------
  function aviso(texto, ok = true) {
    let lista = document.querySelector('ul.messagelist');
    if (!lista) {
      lista = document.createElement('ul');
      lista.className = 'messagelist';
      document.body.append(lista);
    }
    const li = document.createElement('li');
    li.className = ok ? 'success' : 'error';
    li.textContent = texto;
    const cerrar = () => { li.classList.add('saliendo'); setTimeout(() => li.remove(), 300); };
    const x = document.createElement('button');
    x.type = 'button'; x.className = 'cerrar-aviso'; x.setAttribute('aria-label', 'Cerrar aviso'); x.textContent = '×';
    x.onclick = cerrar;
    li.append(x);
    lista.append(li);
    setTimeout(cerrar, ok ? 5000 : 9000);
  }

  // ---------- cambiar solo la zona ----------
  let pedido = 0;
  async function cargar(url, guardarEnHistorial = true) {
    const este = ++pedido;
    zona().classList.add('cargando');
    try {
      const respuesta = await fetch(url, { headers: { 'X-Requested-With': 'fetch' } });
      const html = await respuesta.text();
      if (este !== pedido) return; // ya se pidió otra cosa
      const pagina = new DOMParser().parseFromString(html, 'text/html');
      const nueva = pagina.getElementById('explorador');
      if (!respuesta.ok || !nueva) { location.href = url; return; } // p. ej. la sesión se cerró
      const vieja = zona();
      const subio = vieja.getBoundingClientRect().top < 0;
      vieja.replaceWith(nueva);
      const titulo = nueva.dataset.titulo;
      const h1 = document.querySelector('#content h1');
      if (h1) h1.textContent = titulo;
      document.title = pagina.title;
      if (guardarEnHistorial && url !== location.href) history.pushState({}, '', url);
      if (subio) nueva.scrollIntoView({ block: 'start' });
    } catch {
      location.href = url;
    }
  }
  const recargar = () => cargar(location.href, false);
  addEventListener('popstate', () => cargar(location.href, false));

  // Enlaces dentro del explorador: carpetas, ruta, ordenar, filtros
  document.addEventListener('click', (e) => {
    const a = e.target.closest('#explorador a[href]');
    if (!a || a.target || a.hasAttribute('data-completa') || e.ctrlKey || e.metaKey || e.shiftKey || e.button !== 0) return;
    const url = new URL(a.href, location.href);
    if (url.origin !== location.origin || !/\/explorar\//.test(url.pathname)) return;
    e.preventDefault();
    cargar(url.href);
  });
  // Buscar
  document.addEventListener('submit', (e) => {
    if (!e.target.matches('#explorador form.buscador')) return;
    e.preventDefault();
    const url = new URL(location.pathname, location.href);
    url.search = new URLSearchParams(new FormData(e.target)).toString();
    cargar(url.href);
  });

  // ---------- mandar una acción al servidor ----------
  async function accion(datos, url = location.pathname) {
    const cuerpo = new FormData();
    cuerpo.append('csrfmiddlewaretoken', csrf());
    for (const [k, v] of Object.entries(datos)) for (const x of [].concat(v)) cuerpo.append(k, x);
    try {
      const r = await fetch(url, { method: 'POST', body: cuerpo, headers: { Accept: 'application/json' } });
      const json = await r.json();
      return { ok: r.ok && json.ok, mensaje: json.mensaje || 'No se pudo hacer.' };
    } catch {
      return { ok: false, mensaje: 'No se pudo conectar. Inténtalo otra vez.' };
    }
  }

  // ---------- copiar enlace ----------
  document.addEventListener('click', async (e) => {
    const boton = e.target.closest('.copiar');
    if (!boton) return;
    const url = new URL(boton.dataset.url, location.href).href;
    try {
      await navigator.clipboard.writeText(url);
      boton.textContent = 'Copiado';
    } catch {
      prompt('Copia el enlace:', url);
    }
    setTimeout(() => { boton.textContent = 'Copiar enlace'; }, 1500);
  });

  // ---------- nueva carpeta ----------
  const mostrarCarpeta = (si) => {
    const form = $('nueva-carpeta');
    if (!form) return;
    form.hidden = !si;
    $('abrir-carpeta').setAttribute('aria-expanded', si);
    if (si) form.nombre.focus();
  };
  document.addEventListener('click', (e) => {
    if (e.target.closest('#abrir-carpeta')) mostrarCarpeta($('nueva-carpeta').hidden);
    if (e.target.closest('#cancelar-carpeta')) mostrarCarpeta(false);
  });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && e.target.closest('#nueva-carpeta')) mostrarCarpeta(false); });
  document.addEventListener('submit', async (e) => {
    if (!e.target.matches('#nueva-carpeta')) return;
    e.preventDefault();
    const form = e.target;
    const boton = form.querySelector('[type=submit]');
    boton.disabled = true;
    const r = await accion({ accion: 'carpeta', nombre: form.nombre.value });
    boton.disabled = false;
    aviso(r.mensaje, r.ok);
    if (r.ok) await recargar();
    else form.nombre.focus();
  });

  // ---------- seleccionar varios ----------
  const marcadas = () => [...document.querySelectorAll('#explorador .marcar:checked')];
  function actualizarSeleccion() {
    const barra = $('seleccion');
    if (!barra) return;
    const todas = document.querySelectorAll('#explorador .marcar');
    const n = marcadas().length;
    barra.hidden = n === 0;
    $('n-seleccion').textContent = `${n} seleccionado${n === 1 ? '' : 's'}`;
    const todos = $('marcar-todos');
    todos.checked = n > 0 && n === todas.length;
    todos.indeterminate = n > 0 && n < todas.length;
    for (const c of todas) c.closest('tr').classList.toggle('marcada', c.checked);
  }
  document.addEventListener('change', (e) => {
    if (e.target.id === 'marcar-todos') {
      for (const c of document.querySelectorAll('#explorador .marcar')) c.checked = e.target.checked;
    }
    if (e.target.matches('#marcar-todos, .marcar')) actualizarSeleccion();
  });
  document.addEventListener('click', (e) => {
    if (!e.target.closest('#limpiar-seleccion')) return;
    for (const c of marcadas()) c.checked = false;
    actualizarSeleccion();
  });

  // ---------- ventanitas ----------
  function abrirVentana(ventana) {
    ventana.querySelector('.error-ventana').textContent = '';
    ventana.showModal();
    for (const b of ventana.querySelectorAll('[value=cancelar]')) b.onclick = () => ventana.close();
  }

  // Eliminar: uno (botón de la fila o de la carpeta abierta) o los seleccionados
  let porEliminar = null;
  document.addEventListener('click', (e) => {
    const uno = e.target.closest('[data-eliminar]');
    const varios = e.target.closest('#eliminar-seleccion');
    if (!uno && !varios) return;
    const elegidos = uno ? [{ tipo: uno.dataset.tipo, id: uno.dataset.id, nombre: uno.dataset.nombre }]
      : marcadas().map((c) => ({ tipo: c.dataset.tipo, id: c.value }));
    if (!elegidos.length) return;
    porEliminar = { elegidos, volver: uno?.dataset.volver };
    const carpetas = elegidos.filter((x) => x.tipo === 'carpeta').length;
    const archivos = elegidos.length - carpetas;
    const partes = [[carpetas, 'carpeta'], [archivos, 'archivo']].filter(([n]) => n).map(([n, p]) => `${n} ${p}${n === 1 ? '' : 's'}`);
    $('titulo-eliminar').textContent = uno ? `¿Eliminar «${uno.dataset.nombre}»?` : `¿Eliminar ${partes.join(' y ')}?`;
    $('texto-eliminar').textContent = carpetas ? 'Las carpetas se eliminan con todo lo que tienen adentro.' : '';
    abrirVentana($('ventana-eliminar'));
  });
  document.addEventListener('submit', async (e) => {
    if (!e.target.closest('#ventana-eliminar') || !porEliminar) return;
    e.preventDefault();
    const boton = e.target.querySelector('[type=submit]');
    boton.disabled = true;
    const { elegidos, volver } = porEliminar;
    const r = await accion({
      accion: 'eliminar',
      carpetas: elegidos.filter((x) => x.tipo === 'carpeta').map((x) => x.id),
      archivos: elegidos.filter((x) => x.tipo === 'archivo').map((x) => x.id),
    });
    boton.disabled = false;
    if (!r.ok) { $('error-eliminar').textContent = r.mensaje; return; }
    $('ventana-eliminar').close();
    porEliminar = null;
    aviso(r.mensaje);
    // Si se eliminó la carpeta abierta, se va a la de arriba
    await (volver ? cargar(new URL(volver, location.href).href) : recargar());
  });

  // Renombrar
  let porRenombrar = null;
  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-renombrar]');
    if (!b) return;
    porRenombrar = { tipo: b.dataset.tipo, id: b.dataset.id };
    $('titulo-renombrar').textContent = b.dataset.tipo === 'carpeta' ? 'Renombrar carpeta' : 'Renombrar archivo';
    const campo = $('nuevo-nombre');
    campo.value = b.dataset.nombre;
    abrirVentana($('ventana-renombrar'));
    // En un archivo se selecciona el nombre sin la extensión, como en Windows
    const punto = b.dataset.tipo === 'archivo' ? campo.value.lastIndexOf('.') : -1;
    campo.focus();
    campo.setSelectionRange(0, punto > 0 ? punto : campo.value.length);
  });
  document.addEventListener('submit', async (e) => {
    if (e.target.id !== 'form-renombrar' || !porRenombrar) return;
    e.preventDefault();
    const boton = e.target.querySelector('[type=submit]');
    boton.disabled = true;
    const r = await accion({ accion: 'renombrar', ...porRenombrar, nombre: $('nuevo-nombre').value });
    boton.disabled = false;
    if (!r.ok) { $('error-renombrar').textContent = r.mensaje; return; }
    $('ventana-renombrar').close();
    porRenombrar = null;
    aviso(r.mensaje);
    await recargar();
  });

  // ---------- subir con porcentaje ----------
  const imagenes = /\.(jpe?g|png|webp|gif|bmp|tiff?)$/i;
  let subiendo = false;

  document.addEventListener('keydown', (e) => {
    if (e.target.matches('#subida label.boton') && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); $('archivos').click(); }
  });
  document.addEventListener('change', (e) => { if (e.target.id === 'archivos') subir([...e.target.files]); });

  function fila(archivo) {
    const li = document.createElement('li');
    li.innerHTML = '<div class="subida-nombre"><span></span><b>0 %</b></div><div class="barra-progreso"><span></span></div><small></small>';
    li.querySelector('span').textContent = archivo.name;
    $('lista-subidas').append(li);
    return {
      poner(porcentaje, texto) {
        li.querySelector('b').textContent = `${porcentaje} %`;
        li.querySelector('.barra-progreso span').style.width = `${porcentaje}%`;
        if (texto !== undefined) li.querySelector('small').textContent = texto;
      },
      terminar(ok, texto) {
        li.classList.add(ok ? 'listo' : 'fallo');
        li.querySelector('b').textContent = ok ? '✓' : '✕';
        li.querySelector('.barra-progreso span').style.width = '100%';
        li.querySelector('small').textContent = texto;
      },
    };
  }

  // XMLHttpRequest porque fetch no dice cuánto lleva la subida
  function enviar(destino, archivo, alAvanzar) {
    return new Promise((resolver) => {
      const datos = new FormData();
      datos.append('csrfmiddlewaretoken', csrf());
      datos.append('accion', 'subir');
      datos.append('archivos', archivo);
      const xhr = new XMLHttpRequest();
      xhr.open('POST', destino);
      xhr.setRequestHeader('Accept', 'application/json');
      xhr.upload.onprogress = (e) => { if (e.lengthComputable) alAvanzar(e.loaded / e.total); };
      xhr.onload = () => {
        try { resolver(JSON.parse(xhr.responseText).resultados[0]); }
        catch { resolver({ ok: false, mensaje: 'No se pudo subir. Inténtalo otra vez.' }); }
      };
      xhr.onerror = () => resolver({ ok: false, mensaje: 'Se perdió la conexión. Inténtalo otra vez.' });
      xhr.send(datos);
    });
  }

  async function subir(archivos) {
    const form = $('subida');
    if (!archivos.length || subiendo || !form) return;
    subiendo = true;
    const destino = location.pathname; // aunque luego entres a otra carpeta, se sube aquí
    const pesoImagen = Number(form.dataset.pesoImagen);
    const pesoDocumento = Number(form.dataset.pesoDocumento);
    const panel = $('subidas');
    panel.hidden = false;
    $('cerrar-subidas').hidden = true;
    $('lista-subidas').replaceChildren();
    const total = archivos.reduce((s, a) => s + a.size, 0) || 1;
    let enviados = 0;
    let listos = 0;
    const ponerTotal = (extra) => {
      const p = Math.min(100, Math.round(((enviados + extra) / total) * 100));
      $('avance-total').textContent = `${p} %`;
      $('barra-total').style.width = `${p}%`;
    };
    ponerTotal(0);
    const filas = archivos.map(fila);
    for (const [i, archivo] of archivos.entries()) {
      $('avance').textContent = `Subiendo ${i + 1} de ${archivos.length}…`;
      const f = filas[i];
      const limite = imagenes.test(archivo.name) ? pesoImagen : pesoDocumento;
      let r;
      if (archivo.size > limite) {
        r = { ok: false, mensaje: `Pesa ${tamano(archivo.size)}; el máximo es ${tamano(limite)}.` };
      } else {
        f.poner(0, tamano(archivo.size));
        r = await enviar(destino, archivo, (parte) => {
          const p = Math.round(parte * 100);
          // Al llegar al 100 % el servidor todavía comprime y lo manda a Cloudflare
          f.poner(p, p < 100 ? `${tamano(archivo.size * parte)} de ${tamano(archivo.size)}` : 'Comprimiendo y guardando…');
          ponerTotal(archivo.size * parte);
        });
      }
      enviados += archivo.size;
      ponerTotal(0);
      if (r.ok) {
        listos++;
        const ahorro = r.peso_original > r.peso ? ` (antes ${tamano(r.peso_original)})` : '';
        f.terminar(true, `${r.mensaje}: ${tamano(r.peso)}${ahorro}`);
      } else {
        f.terminar(false, r.mensaje);
      }
      if (r.ok && location.pathname === destino) recargar(); // cada archivo aparece en la tabla al terminar
    }
    $('avance').textContent = `Listo: ${listos} de ${archivos.length} guardado${archivos.length === 1 ? '' : 's'}.`;
    $('cerrar-subidas').hidden = false;
    const entrada = $('archivos');
    if (entrada) entrada.value = '';
    subiendo = false;
    if (listos === archivos.length) setTimeout(() => { if (!subiendo) panel.hidden = true; }, 4000);
  }
  document.addEventListener('click', (e) => { if (e.target.closest('#cerrar-subidas')) $('subidas').hidden = true; });

  // ---------- arrastrar y soltar en cualquier parte ----------
  let dentro = 0;
  const conArchivos = (e) => $('subida') && [...e.dataTransfer.types].includes('Files');
  addEventListener('dragenter', (e) => {
    if (!conArchivos(e)) return;
    dentro++;
    $('soltar-destino').textContent = $('subida').dataset.destino;
    $('soltar').hidden = false;
  });
  addEventListener('dragleave', (e) => { if (conArchivos(e) && --dentro <= 0) { dentro = 0; $('soltar').hidden = true; } });
  addEventListener('dragover', (e) => { if (conArchivos(e)) e.preventDefault(); });
  addEventListener('drop', (e) => {
    if (!conArchivos(e)) return;
    e.preventDefault();
    dentro = 0;
    $('soltar').hidden = true;
    subir([...e.dataTransfer.files]);
  });
})();
