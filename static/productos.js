// Lo que hace el menú del clic derecho en Productos: nombre, foto, categoría, activar y propiedades
(() => {
  const $ = (id) => document.getElementById(id);
  const { mandar } = window.menuDerecho;
  const cambiar = async (d, campos) => { const error = await mandar(d.cambiar, campos); if (error) avisar(error, false); };
  let actual;

  document.addEventListener('menu', ({ detail: { hace, valor, datos } }) => {
    actual = datos;
    if (hace === 'foto') $('menu-foto').click();
    if (hace === 'mover' && valor !== datos.lugar) cambiar(datos, { categoria: valor });
    if (hace === 'activar') cambiar(datos, { activo: '1' });
    if (hace === 'desactivar') cambiar(datos, { activo: '' });
  });

  $('menu-foto')?.addEventListener('change', (e) => {
    const [foto] = e.target.files;
    e.target.value = '';
    if (!foto) return;
    avisar(`Subiendo la foto de ${actual.nombre}…`);
    cambiar(actual, { foto });
  });

  const nombre = $('dNombre');
  nombre?.addEventListener('preparar', ({ detail }) => {
    actual = detail;
    $('menu-nombre').value = detail.nombre;
    $('error-nombre').textContent = '';
  });
  nombre?.querySelector('form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const boton = e.target.querySelector('[type=submit]');
    boton.disabled = true;
    $('error-nombre').textContent = await mandar(actual.cambiar, { nombre: $('menu-nombre').value });
    boton.disabled = false;
  });

  $('dPropiedades').addEventListener('preparar', ({ detail }) => {
    $('titulo-propiedades').textContent = detail.nombre;
    $('lista-propiedades').replaceChildren(...JSON.parse(detail.propiedades).flatMap(([titulo, valor]) =>
      [Object.assign(document.createElement('dt'), { textContent: titulo }), Object.assign(document.createElement('dd'), { textContent: valor })]));
  });
})();
