from io import BytesIO

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from PIL import Image

from apps.catalogo.models import Categoria, ClaveAPI
from apps.catalogo.tests import ConFotos, imagen

from .archivos import guardar, obtener_carpeta
from .models import Archivo, Carpeta, ClaveAlojamiento, Proyecto

PDF = b'%PDF-1.4\n' + b'x' * 2000


def pdf(nombre='Contrato.pdf', datos=PDF):
    return SimpleUploadedFile(nombre, datos)


class ConProyecto(ConFotos):
    def setUp(self):
        super().setUp()
        self.proyecto = Proyecto.objects.create(nombre='Bar Cloud')
        self.fotos_c = Carpeta.objects.create(proyecto=self.proyecto, nombre='Fotos')
        self.local = Carpeta.objects.create(proyecto=self.proyecto, padre=self.fotos_c, nombre='Local')

    def archivos_en_disco(self):
        return sorted(p.relative_to(self.media).as_posix() for p in self.media.rglob('*') if p.is_file())


class GuardarTests(ConProyecto):
    def test_imagen_pasa_a_webp_y_baja_de_peso(self):
        r = guardar(self.proyecto, self.fotos_c, imagen(3000, 2000, nombre='Local.png'))
        self.assertTrue(r['ok'], r)
        archivo = Archivo.objects.get()
        self.assertEqual((archivo.nombre, archivo.tipo), ('Local.webp', 'imagen'))
        self.assertLess(archivo.peso, archivo.peso_original)
        self.assertTrue(archivo.archivo.name.startswith('alojamiento/bar-cloud/'))
        with archivo.archivo.open() as f, Image.open(f) as foto:
            self.assertEqual((foto.format, foto.width), ('WEBP', 1920))

    def test_calidad_alta_y_original(self):
        """alta: hasta 2560 px; original: mismo tamaño y WebP sin pérdida."""
        guardar(self.proyecto, self.fotos_c, imagen(3000, 2000, nombre='Alta.png'), calidad='alta')
        guardar(self.proyecto, self.fotos_c, imagen(3000, 2000, nombre='Original.png'), calidad='original')
        alta, original = Archivo.objects.get(nombre='Alta.webp'), Archivo.objects.get(nombre='Original.webp')
        with alta.archivo.open() as f, Image.open(f) as foto:
            self.assertEqual(foto.width, 2560)
        with original.archivo.open() as f:
            datos = f.read()
        self.assertEqual(datos[12:16], b'VP8L')  # VP8L = WebP sin pérdida
        with Image.open(BytesIO(datos)) as foto:
            self.assertEqual(foto.width, 3000)

    def test_documento_va_tal_cual(self):
        self.assertTrue(guardar(self.proyecto, None, pdf())['ok'])
        archivo = Archivo.objects.get()
        self.assertEqual((archivo.tipo, archivo.peso, archivo.carpeta), ('documento', len(PDF), None))

    def test_rechaza_tipos_y_disfraces(self):
        for subido in (SimpleUploadedFile('virus.exe', b'MZ'), pdf('falso.pdf', b'hola'), SimpleUploadedFile('a.docx', b'nada'),
                       SimpleUploadedFile('vacio.txt', b''), SimpleUploadedFile('video.mp4', b'....')):
            self.assertFalse(guardar(self.proyecto, None, subido)['ok'], subido.name)
        self.assertFalse(Archivo.objects.exists())
        self.assertEqual(self.archivos_en_disco(), [])

    def test_mismo_nombre_reemplaza_y_borra_el_viejo(self):
        guardar(self.proyecto, None, pdf())
        viejo = Archivo.objects.get().archivo.name
        with self.captureOnCommitCallbacks(execute=True):
            r = guardar(self.proyecto, None, pdf('contrato.pdf', PDF + b'mas'))
        self.assertEqual(r['mensaje'], 'Reemplazado')
        self.assertEqual(Archivo.objects.count(), 1)
        self.assertNotIn(viejo, self.archivos_en_disco())
        self.assertEqual(len(self.archivos_en_disco()), 1)

    def test_borrar_carpeta_borra_sus_archivos_de_r2(self):
        guardar(self.proyecto, self.local, pdf())
        guardar(self.proyecto, self.fotos_c, imagen(nombre='a.jpg', formato='JPEG'))
        guardar(self.proyecto, None, pdf('fuera.pdf'))
        with self.captureOnCommitCallbacks(execute=True):
            self.fotos_c.delete()
        self.assertEqual(list(Archivo.objects.values_list('nombre', flat=True)), ['fuera.pdf'])
        self.assertEqual(len(self.archivos_en_disco()), 1)
        with self.captureOnCommitCallbacks(execute=True):
            self.proyecto.delete()
        self.assertEqual(self.archivos_en_disco(), [])

    def test_pesos_suman_las_subcarpetas(self):
        guardar(self.proyecto, self.local, pdf('a.pdf'))
        guardar(self.proyecto, self.fotos_c, pdf('b.pdf'))
        guardar(self.proyecto, None, pdf('c.pdf'))
        pesos = self.proyecto.pesos_por_carpeta()
        n = len(PDF)
        self.assertEqual(pesos[self.local.pk], (n, 1))
        self.assertEqual(pesos[self.fotos_c.pk], (2 * n, 2))
        self.assertEqual(pesos[None], (3 * n, 3))

    def test_obtener_carpeta_crea_las_que_faltan(self):
        self.assertEqual(obtener_carpeta(self.proyecto, 'fotos/LOCAL'), self.local)
        nueva = obtener_carpeta(self.proyecto, 'Fotos/2026/Enero', crear=True)
        self.assertEqual(nueva.ruta(), 'Fotos/2026/Enero')
        self.assertIsNone(obtener_carpeta(self.proyecto, ''))


class PanelTests(ConProyecto):
    def setUp(self):
        super().setUp()
        self.client.force_login(User.objects.create_superuser('admin', 'a@a.com', 'x'))
        self.url = reverse('admin:alojamiento_proyecto_carpeta', args=[self.proyecto.pk, self.fotos_c.pk])

    def test_lista_de_proyectos_y_explorador(self):
        guardar(self.proyecto, self.local, pdf())
        respuesta = self.client.get(reverse('admin:alojamiento_proyecto_changelist'))
        self.assertContains(respuesta, 'Bar Cloud')
        respuesta = self.client.get(self.url)
        self.assertContains(respuesta, 'Local')
        self.assertContains(respuesta, '1 archivo')

    def test_crear_carpeta_y_no_repetirla(self):
        self.client.post(self.url, {'nombre': 'Menú'})
        self.client.post(self.url, {'nombre': 'menú'})
        self.assertEqual(Carpeta.objects.filter(padre=self.fotos_c).count(), 2)  # Local y Menú

    def test_subir_desde_el_panel(self):
        respuesta = self.client.post(self.url, {'accion': 'subir', 'archivos': [pdf(), imagen(nombre='x.png')]}, headers={'accept': 'application/json'})
        self.assertEqual([r['ok'] for r in respuesta.json()['resultados']], [True, True])
        self.assertEqual(self.fotos_c.archivos.count(), 2)

    def test_borrar_archivo_vuelve_a_su_carpeta(self):
        guardar(self.proyecto, self.fotos_c, pdf())
        archivo = Archivo.objects.get()
        respuesta = self.client.post(reverse('admin:alojamiento_archivo_delete', args=[archivo.pk]), {'post': 'yes'})
        self.assertRedirects(respuesta, self.url)

    def test_renombrar_respeta_la_extension(self):
        guardar(self.proyecto, None, pdf())
        archivo = Archivo.objects.get()
        url = reverse('admin:alojamiento_archivo_change', args=[archivo.pk])
        self.assertContains(self.client.post(url, {'nombre': 'otro.docx'}), 'extensión')
        self.client.post(url, {'nombre': 'Contrato firmado.pdf'})
        archivo.refresh_from_db()
        self.assertEqual(archivo.nombre, 'Contrato firmado.pdf')


class ApiTests(ConProyecto):
    def setUp(self):
        super().setUp()
        self.clave = ClaveAlojamiento(sistema='Bar Cloud')
        self.texto = self.clave.generar()
        self.clave.save()
        self.clave.proyectos.add(self.proyecto)
        self.ajeno = Proyecto.objects.create(nombre='Otro')
        self.h = {'x-api-key': self.texto}

    def subir(self, **datos):
        return self.client.post('/api/alojamiento/archivos/', datos, headers=self.h)

    def test_subir_crea_carpetas_y_devuelve_el_enlace(self):
        r = self.subir(proyecto='bar-cloud', carpeta='Facturas/2026', archivo=pdf())
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual((r.json()['carpeta'], r.json()['estado']), ('Facturas/2026', 'guardado'))
        self.assertTrue(r.json()['url'].startswith('http'))
        self.assertEqual(Archivo.objects.get().subido_por, self.clave)
        self.assertEqual(self.subir(proyecto='bar-cloud', carpeta='Facturas/2026', archivo=pdf()).status_code, 200)

    def test_no_puede_tocar_otro_proyecto(self):
        self.assertEqual(self.subir(proyecto='otro', archivo=pdf()).status_code, 404)
        guardar(self.ajeno, None, pdf())
        ajeno = Archivo.objects.get()
        self.assertEqual(self.client.get(f'/api/alojamiento/archivos/{ajeno.pk}/', headers=self.h).status_code, 404)
        self.assertEqual(self.client.delete(f'/api/alojamiento/archivos/{ajeno.pk}/', headers=self.h).status_code, 404)

    def test_subir_con_calidad(self):
        r = self.subir(proyecto='bar-cloud', archivo=imagen(3000, 2000, nombre='a.png'), calidad='original')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(self.subir(proyecto='bar-cloud', archivo=pdf(), calidad='maxima').status_code, 400)

    def test_archivo_malo(self):
        r = self.subir(proyecto='bar-cloud', archivo=SimpleUploadedFile('a.exe', b'MZ'))
        self.assertEqual(r.status_code, 400)

    def test_listar_proyectos_con_pesos_y_borrar(self):
        self.subir(proyecto='bar-cloud', carpeta='Fotos/Local', archivo=pdf())
        datos = self.client.get('/api/alojamiento/proyectos/', headers=self.h).json()
        self.assertEqual([p['slug'] for p in datos], ['bar-cloud'])
        self.assertEqual(datos[0]['peso'], len(PDF))
        self.assertEqual({c['ruta']: c['peso'] for c in datos[0]['carpetas']}, {'Fotos': len(PDF), 'Fotos/Local': len(PDF)})
        lista = self.client.get('/api/alojamiento/archivos/', {'proyecto': 'bar-cloud', 'carpeta': 'Fotos'}, headers=self.h).json()
        self.assertEqual(lista['count'], 0)  # solo lo que está directo en Fotos
        lista = self.client.get('/api/alojamiento/archivos/', {'proyecto': 'bar-cloud'}, headers=self.h).json()
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.delete(f"/api/alojamiento/archivos/{lista['results'][0]['id']}/", headers=self.h)
        self.assertEqual(r.status_code, 204)
        self.assertEqual(self.archivos_en_disco(), [])

    def test_las_claves_no_se_cruzan(self):
        catalogo = ClaveAPI(sistema='Buscador')
        texto_catalogo = catalogo.generar()
        catalogo.save()
        catalogo.categorias.add(Categoria.objects.first())
        # la clave del catálogo no entra al alojamiento
        self.assertEqual(self.client.get('/api/alojamiento/proyectos/', headers={'x-api-key': texto_catalogo}).status_code, 401)
        # y la del alojamiento no sirve para buscar productos
        self.assertEqual(self.client.get('/api/productos/', headers=self.h).status_code, 401)
        self.assertEqual(self.client.get('/api/productos/', headers={'x-api-key': texto_catalogo}).status_code, 200)

    def test_crear_clave_en_el_panel(self):
        self.client.force_login(User.objects.create_superuser('admin', 'a@a.com', 'x'))
        respuesta = self.client.post(reverse('admin:alojamiento_clavealojamiento_add'),
                                     {'sistema': 'Tienda', 'proyectos': [self.proyecto.pk], 'activa': 'on'})
        self.assertContains(respuesta, 'aloj_')
        self.assertContains(respuesta, '/api/alojamiento/')

    def test_sin_clave(self):
        self.assertEqual(self.client.get('/api/alojamiento/proyectos/').status_code, 401)


class CarpetaPanelTests(ConProyecto):
    def setUp(self):
        super().setUp()
        self.client.force_login(User.objects.create_superuser('admin', 'a@a.com', 'x'))

    def test_renombrar_carpeta(self):
        url = reverse('admin:alojamiento_carpeta_change', args=[self.local.pk])
        respuesta = self.client.post(url, {'nombre': 'Barra'})
        self.assertRedirects(respuesta, reverse('admin:alojamiento_proyecto_carpeta', args=[self.proyecto.pk, self.fotos_c.pk]))
        self.local.refresh_from_db()
        self.assertEqual(self.local.nombre, 'Barra')

    def test_no_renombrar_igual_que_otra(self):
        Carpeta.objects.create(proyecto=self.proyecto, padre=self.fotos_c, nombre='Barra')
        respuesta = self.client.post(reverse('admin:alojamiento_carpeta_change', args=[self.local.pk]), {'nombre': 'barra'})
        self.assertContains(respuesta, 'Ya hay una carpeta con ese nombre')

    def test_eliminar_carpeta_vuelve_a_la_de_arriba(self):
        guardar(self.proyecto, self.local, pdf())
        with self.captureOnCommitCallbacks(execute=True):
            respuesta = self.client.post(reverse('admin:alojamiento_carpeta_delete', args=[self.fotos_c.pk]), {'post': 'yes'})
        self.assertRedirects(respuesta, reverse('admin:alojamiento_proyecto_explorar', args=[self.proyecto.pk]))
        self.assertFalse(Carpeta.objects.exists())
        self.assertEqual(self.archivos_en_disco(), [])

    def test_menu_muestra_la_seccion_correcta(self):
        respuesta = self.client.get(reverse('admin:alojamiento_proyecto_explorar', args=[self.proyecto.pk]))
        self.assertContains(respuesta, 'id="menu-alojamiento"')
        self.assertContains(respuesta, 'Renombrar')
        respuesta = self.client.get(reverse('admin:catalogo_producto_changelist'))
        self.assertNotContains(respuesta, 'id="menu-alojamiento"')  # sus proyectos salen solo dentro de Alojamiento


class BuscarYOrdenarTests(ConProyecto):
    def setUp(self):
        super().setUp()
        self.client.force_login(User.objects.create_superuser('admin', 'a@a.com', 'x'))
        guardar(self.proyecto, None, pdf('b-mediano.pdf', PDF * 2))
        guardar(self.proyecto, None, pdf('a-grande.pdf', PDF * 5))
        guardar(self.proyecto, None, pdf('c-chico.pdf'))
        guardar(self.proyecto, self.local, pdf('factura enero.pdf'))
        guardar(self.proyecto, None, imagen(nombre='foto factura.png'))
        self.url = reverse('admin:alojamiento_proyecto_explorar', args=[self.proyecto.pk])

    def nombres(self, **datos):
        return [a.nombre for a in self.client.get(self.url, datos).context['archivos']]

    def test_ordena_por_nombre_y_por_peso(self):
        self.assertEqual(self.nombres(tipo='documento'), ['a-grande.pdf', 'b-mediano.pdf', 'c-chico.pdf'])
        self.assertEqual(self.nombres(tipo='documento', orden='-nombre'), ['c-chico.pdf', 'b-mediano.pdf', 'a-grande.pdf'])
        self.assertEqual(self.nombres(tipo='documento', orden='-peso'), ['a-grande.pdf', 'b-mediano.pdf', 'c-chico.pdf'])
        self.assertEqual(self.nombres(tipo='documento', orden='peso'), ['c-chico.pdf', 'b-mediano.pdf', 'a-grande.pdf'])
        self.assertEqual(self.nombres(orden='inventado')[0], 'a-grande.pdf')  # orden raro: por nombre

    def test_carpetas_por_peso(self):
        Carpeta.objects.create(proyecto=self.proyecto, nombre='Vacia')
        carpetas = self.client.get(self.url, {'orden': '-peso'}).context['subcarpetas']
        self.assertEqual([c.nombre for c in carpetas], ['Fotos', 'Vacia'])

    def test_busca_en_todo_el_proyecto(self):
        respuesta = self.client.get(self.url, {'q': 'factura'})
        self.assertEqual(sorted(a.nombre for a in respuesta.context['archivos']), ['factura enero.pdf', 'foto factura.webp'])
        self.assertContains(respuesta, 'En Fotos/Local')
        self.assertEqual(self.nombres(q='factura', tipo='imagen'), ['foto factura.webp'])
        self.assertContains(self.client.get(self.url, {'q': 'nada'}), 'No se encontró nada')

    def test_el_titulo_cambia_el_sentido(self):
        respuesta = self.client.get(self.url, {'orden': '-peso', 'q': 'pdf'})
        peso = next(c for c in respuesta.context['orden'].columnas if c['texto'] == 'Peso')
        self.assertEqual((peso['flecha'], peso['url']), ('↓', '?q=pdf&orden=peso'))

    def test_ordenar_y_buscar_proyectos(self):
        otro = Proyecto.objects.create(nombre='Aaa vacio')
        url = reverse('admin:alojamiento_proyecto_changelist')
        nombres = lambda **d: [p.nombre for p in self.client.get(url, d).context['proyectos']]
        self.assertEqual(nombres(), ['Aaa vacio', 'Bar Cloud'])
        self.assertEqual(nombres(orden='-peso'), ['Bar Cloud', 'Aaa vacio'])
        self.assertEqual(nombres(q='bar'), ['Bar Cloud'])
        self.assertTrue(otro.pk)


class AccionesSinRecargarTests(ConProyecto):
    def setUp(self):
        super().setUp()
        self.client.force_login(User.objects.create_superuser('admin', 'a@a.com', 'x'))
        self.url = reverse('admin:alojamiento_proyecto_explorar', args=[self.proyecto.pk])
        guardar(self.proyecto, None, pdf('uno.pdf'))
        guardar(self.proyecto, None, pdf('dos.pdf'))
        guardar(self.proyecto, self.local, pdf('adentro.pdf'))

    def post(self, **datos):
        return self.client.post(self.url, datos, headers={'accept': 'application/json'})

    def test_eliminar_varios_con_carpetas(self):
        uno = Archivo.objects.get(nombre='uno.pdf')
        with self.captureOnCommitCallbacks(execute=True):
            r = self.post(accion='eliminar', archivos=[uno.pk], carpetas=[self.fotos_c.pk])
        self.assertEqual(r.json(), {'ok': True, 'mensaje': 'Se eliminaron 1 carpeta y 1 archivo.'})
        self.assertEqual(list(Archivo.objects.values_list('nombre', flat=True)), ['dos.pdf'])
        self.assertFalse(Carpeta.objects.exists())
        self.assertEqual(len(self.archivos_en_disco()), 1)

    def test_no_elimina_de_otro_proyecto(self):
        otro = Proyecto.objects.create(nombre='Otro')
        guardar(otro, None, pdf('ajeno.pdf'))
        r = self.post(accion='eliminar', archivos=[Archivo.objects.get(nombre='ajeno.pdf').pk])
        self.assertEqual(r.status_code, 400)
        self.assertTrue(Archivo.objects.filter(nombre='ajeno.pdf').exists())

    def test_renombrar_por_ajax(self):
        a = Archivo.objects.get(nombre='uno.pdf')
        self.assertFalse(self.post(accion='renombrar', tipo='archivo', id=a.pk, nombre='dos.pdf').json()['ok'])
        r = self.post(accion='renombrar', tipo='archivo', id=a.pk, nombre='Menú.pdf')
        self.assertEqual(r.json()['mensaje'], '«uno.pdf» ahora se llama «Menú.pdf».')
        self.assertTrue(self.post(accion='renombrar', tipo='carpeta', id=self.local.pk, nombre='Barra').json()['ok'])
        self.local.refresh_from_db()
        self.assertEqual(self.local.nombre, 'Barra')

    def test_crear_carpeta_por_ajax(self):
        self.assertTrue(self.post(accion='carpeta', nombre='Nueva').json()['ok'])
        self.assertFalse(self.post(accion='carpeta', nombre='nueva').json()['ok'])

    def test_clave_nueva_trae_todo_para_copiar(self):
        r = self.client.post(reverse('admin:alojamiento_clavealojamiento_add'),
                             {'sistema': 'Tienda', 'proyectos': [self.proyecto.pk], 'activa': 'on'})
        self.assertContains(r, 'ALOJAMIENTO_URL=http://testserver/api/alojamiento/')
        self.assertContains(r, 'ALOJAMIENTO_PROYECTO=bar-cloud')
        self.assertContains(r, 'ALOJAMIENTO_CLAVE=aloj_')
        self.assertContains(r, 'def subir(')
