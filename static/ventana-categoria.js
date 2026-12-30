// Agregar, editar o mover una categoría sin salir de la lista. Sin JavaScript, los botones abren el formulario de siempre.
(() => {
  const $ = (id) => document.getElementById(id);
  const ventana = $('ventana-categoria'), form = $('form-categoria');

  document.addEventListener('click', (e) => {
    const b = e.target.closest('[data-categoria]');
    if (!b || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    const d = b.dataset, nueva = !d.id;
    $('titulo-categoria').textContent = !nueva ? `Editar ${d.nombre}` : d.padre ? 'Nueva subcategoría' : 'Nueva categoría';
    form.elements.id.value = d.id || '';
    form.elements.nombre.value = d.nombre || '';
    for (const o of $('cat-padre').options) o.hidden = o.disabled = o.value !== '' && o.value === d.id; // no va dentro de ella misma
    form.elements.padre.value = d.padre;
    form.elements.activa.checked = nueva || !!d.activa;
    $('cat-lugar').hidden = 'conDentro' in d; // con subcategorías adentro no puede ir dentro de otra
    $('cat-estado').hidden = nueva;
    $('cat-tambien').hidden = !('conDentro' in d);
    $('cat-borrar').hidden = !d.borrar;
    $('cat-borrar').href = d.borrar || '#';
    $('error-categoria').textContent = '';
    ventana.showModal();
    form.elements.nombre.focus();
  });
  form.querySelector('[value=cancelar]').onclick = () => ventana.close();

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const boton = form.querySelector('[type=submit]');
    boton.disabled = true;
    try {
      const r = await fetch(location.pathname, { method: 'POST', body: new FormData(form), headers: { Accept: 'application/json' } });
      const datos = await r.json();
      if (datos.ok) return location.reload();
      $('error-categoria').textContent = datos.mensaje;
    } catch {
      $('error-categoria').textContent = 'No se pudo guardar. Inténtalo otra vez.';
    }
    boton.disabled = false;
  });
})();
