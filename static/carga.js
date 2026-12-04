// Sube las fotos de una en una y va mostrando el resultado de cada una
(() => {
  const productos = document.currentScript.dataset.productos;
  const form = document.getElementById('carga');
  const boton = form.querySelector('[type=submit]');
  const avance = document.getElementById('avance');
  const tabla = document.getElementById('tabla');

  function agregarFila(r) {
    const fila = tabla.tBodies[0].insertRow();
    fila.insertCell().textContent = r.archivo;
    const nombre = fila.insertCell();
    if (r.id) {
      const enlace = document.createElement('a');
      enlace.href = `${productos}${r.id}/change/`;
      enlace.textContent = r.nombre;
      nombre.append(enlace);
    } else {
      nombre.textContent = r.nombre;
    }
    const mensaje = fila.insertCell();
    mensaje.textContent = r.mensaje;
    if (!r.ok) mensaje.className = 'carga-error';
  }

  form.addEventListener('submit', async (evento) => {
    const fotos = [...form.fotos.files];
    if (!fotos.length) return; // el servidor muestra el aviso
    evento.preventDefault();
    boton.disabled = true;
    tabla.hidden = false;
    tabla.tBodies[0].replaceChildren();
    const datos = new FormData(form);
    let listas = 0;
    for (const [i, foto] of fotos.entries()) {
      avance.textContent = `Subiendo ${i + 1} de ${fotos.length}…`;
      let r = { archivo: foto.name, nombre: '', ok: false, mensaje: 'No se pudo subir. Inténtalo otra vez.' };
      if (foto.size > 10 * 1024 * 1024) {
        r.mensaje = 'La foto pesa más de 10 MB.';
      } else {
        datos.set('fotos', foto);
        try {
          const respuesta = await fetch(location.href, { method: 'POST', body: datos, headers: { Accept: 'application/json' } });
          if (respuesta.ok) r = (await respuesta.json()).resultados[0];
        } catch { /* queda el mensaje de error */ }
      }
      if (r.ok) listas++;
      agregarFila(r);
    }
    avance.textContent = `Listo: ${listas} de ${fotos.length} fotos guardadas.`;
    form.fotos.value = '';
    boton.disabled = false;
  });
})();
