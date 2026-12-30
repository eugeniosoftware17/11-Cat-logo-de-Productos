// Formulario del producto: si se eligió una foto, se guarda mostrando el porcentaje
(() => {
  const form = document.getElementById('producto_form');
  const campo = form?.querySelector('input[type=file][name=foto]');
  if (!campo) return;
  let guardando = false;
  form.addEventListener('submit', async (e) => {
    const [foto] = campo.files;
    if (guardando) { e.preventDefault(); return; }
    if (!foto || e.defaultPrevented) return;
    e.preventDefault();
    guardando = true;
    const datos = new FormData(form);
    if (e.submitter?.name) datos.append(e.submitter.name, e.submitter.value);
    const cuadro = fotos.cuadro([foto]);
    cuadro.titulo('Subiendo la foto');
    const { json } = await fotos.subir(foto, cuadro.filas[0], location.href, datos, 'foto');
    if (json.ok) { cuadro.filas[0].terminar(true, 'Guardada'); location.href = json.url; return; }
    cuadro.filas[0].terminar(false, json.mensaje);
    cuadro.titulo('No se guardó');
    cuadro.terminar();
    guardando = false;
  });
})();
