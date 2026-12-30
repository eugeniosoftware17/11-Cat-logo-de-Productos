// Subir fotos: van de tres en tres, cada una con su porcentaje
(() => {
  const A_LA_VEZ = 3;
  const productos = document.currentScript.dataset.productos;
  const form = document.getElementById('carga');
  const boton = form.querySelector('[type=submit]');
  const salirAsi = (e) => e.preventDefault(); // avisa si cierran la página a mitad de la subida

  form.addEventListener('submit', async (evento) => {
    const elegidas = [...form.fotos.files];
    if (!elegidas.length) return; // el servidor muestra el aviso
    evento.preventDefault();
    boton.disabled = true;
    addEventListener('beforeunload', salirAsi);
    const base = [...new FormData(form)].filter(([campo]) => campo !== 'fotos');
    const cuadro = fotos.cuadro(elegidas, document.getElementById('avance'));
    document.getElementById('avance').scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    let siguiente = 0, terminadas = 0, guardadas = 0;
    const titulo = () => cuadro.titulo(`Subiendo fotos: ${terminadas} de ${elegidas.length}`);
    titulo();

    async function turno() {
      while (siguiente < elegidas.length) {
        const i = siguiente++, fila = cuadro.filas[i];
        const intentar = () => {
          const datos = new FormData();
          for (const [campo, valor] of base) datos.append(campo, valor);
          return fotos.subir(elegidas[i], fila, location.href, datos, 'fotos');
        };
        let r = await intentar();
        if (r.repetir) r = await intentar(); // un corte de un momento; repetirla no la duplica
        const una = r.json.resultados?.[0] || { ok: false, mensaje: r.json.mensaje || 'No se pudo subir. Inténtalo otra vez.' };
        fila.terminar(una.ok, una.nombre && una.ok ? `${una.nombre}: ${una.mensaje}` : una.mensaje, una.id ? `${productos}${una.id}/change/` : '');
        terminadas++;
        if (una.ok) guardadas++;
        titulo();
      }
    }
    await Promise.all(Array.from({ length: A_LA_VEZ }, turno));
    cuadro.titulo(`Listo: ${guardadas} de ${elegidas.length} ${elegidas.length === 1 ? 'foto guardada' : 'fotos guardadas'}`);
    cuadro.terminar();
    removeEventListener('beforeunload', salirAsi);
    form.fotos.value = '';
    boton.disabled = false;
  });
})();
