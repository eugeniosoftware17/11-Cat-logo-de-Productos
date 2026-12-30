// Subir fotos rápido y con porcentaje. Lo usan Subir fotos, el menú del clic derecho y el formulario del producto.
// Antes de subirla, la foto se reduce aquí mismo: una de 8 MB del celular viaja en unos 300 KB.
(() => {
  const ANCHO = 1600; // el servidor la deja en 800; así llega con calidad de sobra
  const LIVIANA = 400 * 1024;
  const CONOCIDAS = ['image/jpeg', 'image/png', 'image/webp'];

  const aBlob = (lienzo, tipo) => new Promise((listo) => lienzo.toBlob(listo, tipo, 0.92));

  async function preparar(foto) {
    const conocida = CONOCIDAS.includes(foto.type);
    if (conocida && foto.size <= LIVIANA) return foto;
    try {
      const imagen = await createImageBitmap(foto);
      const escala = Math.min(1, ANCHO / imagen.width);
      const lienzo = document.createElement('canvas');
      lienzo.width = Math.max(1, Math.round(imagen.width * escala));
      lienzo.height = Math.max(1, Math.round(imagen.height * escala));
      const dibujo = lienzo.getContext('2d');
      dibujo.imageSmoothingQuality = 'high';
      dibujo.drawImage(imagen, 0, 0, lienzo.width, lienzo.height);
      imagen.close();
      let chica = await aBlob(lienzo, 'image/webp');
      // Safari no hace WebP y devuelve PNG, que pesa mucho: si no puede tener transparencia, va en JPG
      if (chica && chica.type !== 'image/webp' && !['image/png', 'image/webp', 'image/avif'].includes(foto.type)) chica = await aBlob(lienzo, 'image/jpeg');
      if (!chica || conocida && chica.size >= foto.size) return foto;
      return new File([chica], foto.name.replace(/\.[^.]+$/, '') + '.' + chica.type.split('/')[1], { type: chica.type });
    } catch {
      return foto; // este navegador no la abre: la revisa el servidor, que dice por qué no sirve
    }
  }

  // Por qué no se pudo, según lo que contestó el servidor
  function motivo(xhr) {
    if (!xhr.status) return 'Se perdió la conexión. Inténtalo otra vez.';
    if (xhr.status === 403 || /\/login\//.test(xhr.responseURL)) return 'La sesión se cerró. Recarga la página, entra otra vez y sube la foto.';
    if (xhr.status === 413) return 'El servidor no acepta una foto tan pesada.';
    return `El servidor falló (error ${xhr.status}). Inténtalo otra vez.`;
  }

  // XMLHttpRequest porque fetch no dice cuánto lleva la subida
  const mandar = (url, datos, alAvanzar) => new Promise((resolver) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', url);
    xhr.setRequestHeader('Accept', 'application/json');
    xhr.setRequestHeader('X-Subida', '1');
    xhr.upload.onprogress = (e) => { if (e.lengthComputable) alAvanzar(e.loaded / e.total); };
    xhr.onloadend = () => {
      let json = null;
      try { json = JSON.parse(xhr.responseText); } catch { /* no es del panel */ }
      const repetir = !xhr.status || xhr.status >= 502 && !json;
      resolver(json && typeof json === 'object' ? { json } : { json: { ok: false, mensaje: motivo(xhr) }, repetir });
    };
    xhr.send(datos);
  });

  // El cuadro con la barra de cada foto y, si son varias, la del total. Sin «lugar», flota abajo a la derecha.
  function cuadro(fotos, lugar) {
    document.querySelector('.subidas')?.remove();
    const caja = document.createElement('section');
    caja.className = lugar ? 'subidas' : 'subidas flota';
    caja.innerHTML = '<header><strong role="status"></strong><span></span><button type="button" class="cerrar-subidas" aria-label="Cerrar" hidden>×</button></header>'
      + '<div class="barra-progreso total" role="progressbar" aria-label="Total" aria-valuemin="0" aria-valuemax="100"><span></span></div><ul></ul>';
    const [titulo, numero, cerrar] = caja.querySelectorAll('header > *');
    const barra = caja.querySelector('.total');
    barra.hidden = numero.hidden = fotos.length < 2;
    cerrar.onclick = () => caja.remove();
    const partes = fotos.map(() => 0);
    const total = () => {
      const p = Math.floor(partes.reduce((a, b) => a + b, 0) / fotos.length);
      numero.textContent = `${p} %`;
      barra.firstChild.style.width = `${p}%`;
      barra.setAttribute('aria-valuenow', p);
    };
    const filas = fotos.map((foto, i) => {
      const li = document.createElement('li');
      li.innerHTML = '<div class="subida-nombre"><span></span><b>0 %</b></div><div class="barra-progreso"><span></span></div><small>En espera</small>';
      const [nombre, cuanto, color, texto] = li.querySelectorAll('.subida-nombre span, b, .barra-progreso span, small');
      nombre.textContent = foto.name;
      caja.querySelector('ul').append(li);
      const poner = (p, dice) => { partes[i] = p; cuanto.textContent = `${p} %`; color.style.width = `${p}%`; texto.textContent = dice; total(); };
      return {
        poner,
        terminar(ok, dice, enlace) {
          poner(100, dice);
          cuanto.textContent = ok ? '✓' : '✕';
          li.classList.add(ok ? 'listo' : 'fallo');
          if (enlace) texto.replaceChildren(Object.assign(document.createElement('a'), { href: enlace, textContent: dice }));
        },
      };
    });
    total();
    if (lugar) lugar.replaceChildren(caja); else document.body.append(caja);
    return { filas, titulo: (t) => { titulo.textContent = t; }, terminar: () => { cerrar.hidden = false; }, quitar: () => caja.remove() };
  }

  // Prepara y manda una foto. El 100 % sale cuando ya está guardada, no cuando termina de viajar.
  async function subir(foto, fila, url, datos, campo) {
    fila.poner(0, 'Preparando…');
    const lista = await preparar(foto);
    datos.set(campo, lista, lista.name);
    return mandar(url, datos, (parte) => {
      const p = Math.round(parte * 90);
      fila.poner(p, p < 90 ? 'Subiendo…' : 'Guardando…');
    });
  }

  window.fotos = { cuadro, subir };
})();
