import base64
import io
import tempfile
from pathlib import Path
from unittest.mock import patch

from botocore.exceptions import ClientError
from django.contrib.auth.models import Permission, User
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from apps.api.seguridad import LimitePorClave

from .imagenes import procesar_imagen
from .models import Categoria, ClaveAPI, Producto, Sugerencia
from .textos import nombre_desde_archivo


def imagen(ancho=1600, alto=1200, modo='RGB', color='red', formato='PNG', nombre='FOTO.png', **extra):
    salida = io.BytesIO()
    Image.new(modo, (ancho, alto), color).save(salida, formato, **extra)
    return SimpleUploadedFile(nombre, salida.getvalue())


class ProcesarImagenTests(SimpleTestCase):
    def abrir(self, archivo):
        return Image.open(io.BytesIO(procesar_imagen(archivo).read()))

    def test_reduce_a_800_y_convierte_a_webp(self):
        foto = self.abrir(imagen())
        self.assertEqual((foto.format, foto.size), ('WEBP', (800, 600)))

    def test_no_agranda_las_pequenas(self):
        self.assertEqual(self.abrir(imagen(300, 200)).size, (300, 200))

    def test_conserva_transparencia(self):
        foto = self.abrir(imagen(50, 50, 'RGBA', (255, 0, 0, 0)))
        self.assertEqual(foto.mode, 'RGBA')
        self.assertEqual(foto.getpixel((10, 10))[3], 0)

    def test_transparencia_en_png_de_paleta(self):
        self.assertEqual(self.abrir(imagen(50, 50, 'P', 0, transparency=0)).mode, 'RGBA')

    def test_endereza_segun_exif_y_quita_los_datos(self):
        exif = Image.Exif()
        exif[0x0112] = 6
        foto = self.abrir(imagen(400, 200, formato='JPEG', exif=exif))
        self.assertEqual(foto.size, (200, 400))
        self.assertFalse(foto.getexif())

    def test_cmyk(self):
        self.assertEqual(self.abrir(imagen(50, 50, 'CMYK', 0, 'JPEG')).mode, 'RGB')

    def test_rechaza_lo_que_no_es_imagen(self):
        for datos in (b'hola', b'', b'<svg xmlns="http://www.w3.org/2000/svg"/>', imagen().read()[:60]):
            with self.subTest(datos=datos[:10]), self.assertRaises(ValidationError):
                procesar_imagen(ContentFile(datos))

    def test_rechaza_mas_de_10_mb(self):
        with self.assertRaisesMessage(ValidationError, '10 MB'):
            procesar_imagen(ContentFile(b'0' * (10 * 1024 * 1024 + 1)))

    def test_avif_aunque_se_llame_jpg(self):
        self.assertEqual(self.abrir(imagen(formato='AVIF', nombre='BAJADA.jpg')).size, (800, 600))

    def test_heic_dice_que_hacer(self):
        with self.assertRaisesMessage(ValidationError, 'HEIC'):
            procesar_imagen(ContentFile(b'\x00\x00\x00\x18ftypheic' + b'\x00' * 50))

    def test_jpg_grande_acostado(self):
        exif = Image.Exif()
        exif[0x0112] = 6
        self.assertEqual(self.abrir(imagen(4000, 3000, formato='JPEG', exif=exif)).size, (800, 1067))

    def test_nombre_desde_archivo(self):
        self.assertEqual(nombre_desde_archivo('corona-PN.png', {'PN': 'PEQUEÑA'}), 'CORONA PEQUEÑA')
        self.assertEqual(nombre_desde_archivo('iphone_15 pro.v2.jpg'), 'IPHONE 15 PRO.V2')


class ConFotos(TestCase):
    """Las fotos de las pruebas van a una carpeta temporal, nunca a R2 ni a media/."""

    def setUp(self):
        carpeta = tempfile.TemporaryDirectory()
        self.addCleanup(carpeta.cleanup)
        self.media = Path(carpeta.name)
        ajustes = override_settings(MEDIA_ROOT=carpeta.name, STORAGES={
            'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage', 'OPTIONS': {'allow_overwrite': True}},
            'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'}})
        ajustes.enable()
        self.addCleanup(ajustes.disable)
        cache.clear()
        self.cervezas = Categoria.objects.create(nombre='cervezas')
        self.celulares = Categoria.objects.create(nombre='Celulares')

    def fotos(self):
        return sorted(p.relative_to(self.media).as_posix() for p in self.media.rglob('*.webp'))


class ProductoTests(ConFotos):
    def crear(self, **datos):
        return Producto.objects.create(**{'nombre': 'corona pequeña', 'categoria': self.cervezas, 'foto': imagen()} | datos)

    def test_mayusculas_y_ruta(self):
        p = self.crear()
        self.assertEqual(p.nombre, 'CORONA PEQUEÑA')
        self.assertEqual(self.fotos(), [f'productos/cervezas/{p.codigo}.webp'])

    def test_reemplazar_foto(self):
        p = self.crear()
        url = p.foto_url
        with self.captureOnCommitCallbacks(execute=True):
            p.foto = imagen(100, 100)
            p.save()
        self.assertEqual(len(self.fotos()), 1)
        with Image.open(self.media / p.foto.name) as foto:
            self.assertEqual(foto.size, (100, 100))
        self.assertNotEqual(p.foto_url, url)

    def test_peso_de_la_foto(self):
        p = self.crear()
        self.assertEqual(p.foto_peso, (self.media / p.foto.name).stat().st_size)
        p.foto = ''
        p.save()
        self.assertEqual(p.foto_peso, 0)

    def test_guardar_sin_tocar_la_foto_no_la_cambia(self):
        p = Producto.objects.get(pk=self.crear().pk)
        url = p.foto_url
        p.marca = 'Modelo'
        p.save()
        self.assertEqual(p.foto_url, url)

    def test_la_direccion_de_la_foto_no_cambia(self):
        """Los otros sistemas la tienen guardada."""
        p = Producto.objects.get(pk=self.crear().pk)
        ruta, url = p.foto.name, p.foto_url
        with self.captureOnCommitCallbacks(execute=True):
            p.categoria = self.celulares
            p.save()
            self.assertEqual(p.foto_url, url)
            p.foto = imagen(100, 100)
            p.save()
        self.assertEqual(self.fotos(), [ruta])
        self.assertEqual(Producto.objects.get().foto.name, ruta)

    def test_quitar_foto_la_borra(self):
        p = self.crear()
        with self.captureOnCommitCallbacks(execute=True):
            p.foto = ''
            p.save()
        self.assertEqual(self.fotos(), [])

    def test_borrar_producto_borra_la_foto(self):
        p = self.crear()
        with self.captureOnCommitCallbacks(execute=True):
            p.delete()
        self.assertEqual(self.fotos(), [])


class PanelTests(ConFotos):
    def setUp(self):
        super().setUp()
        self.client.force_login(User.objects.create_superuser('admin'))
        self.url_carga = reverse('admin:catalogo_producto_carga')

    def datos(self, **extra):
        return {'nombre': 'presidente', 'categoria': self.cervezas.pk, 'marca': '', 'modelo': '', 'activo': 'on'} | extra

    def test_paginas_abren(self):
        p = Producto.objects.create(nombre='A', categoria=self.cervezas, foto=imagen())
        urls = [reverse(f'admin:catalogo_{m}_{v}') for m in ('categoria', 'producto', 'claveapi', 'abreviatura') for v in ('changelist', 'add')]
        for url in urls + [self.url_carga, reverse('admin:catalogo_producto_change', args=[p.pk])]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_crear_con_foto_y_no_repetir_nombre(self):
        url = reverse('admin:catalogo_producto_add')
        self.assertEqual(self.client.post(url, self.datos(foto=imagen())).status_code, 302)
        self.assertEqual(len(self.fotos()), 1)
        self.assertContains(self.client.post(url, self.datos()), 'Ya existe un producto con ese nombre')
        self.assertContains(self.client.post(url, self.datos(nombre='x', foto=SimpleUploadedFile('a.png', b'no'))), 'errorlist')
        self.assertEqual(Producto.objects.count(), 1)

    def test_buscar_sin_acentos(self):
        Producto.objects.create(nombre='corona pequeña', categoria=self.cervezas)
        for texto in ('pequena', 'PEQUEÑA'):
            self.assertContains(self.client.get(reverse('admin:catalogo_producto_changelist'), {'q': texto}), 'CORONA PEQUEÑA')

    def test_filtro_por_grupo(self):
        bebidas = Categoria.objects.create(nombre='bebidas')
        Categoria.objects.filter(pk=self.cervezas.pk).update(padre=bebidas)
        Producto.objects.create(nombre='corona', categoria=self.cervezas)
        Producto.objects.create(nombre='iphone', categoria=self.celulares)
        r = self.client.get(reverse('admin:catalogo_producto_changelist'), {'grupo': bebidas.pk})
        self.assertContains(r, 'CORONA')
        self.assertNotContains(r, 'IPHONE')
        self.assertEqual([p['texto'] for p in r.context_data['dentro']], ['Todas', 'CERVEZAS'])

    def test_productos_sueltos_en_la_principal(self):
        bebidas = Categoria.objects.create(nombre='bebidas')
        Categoria.objects.filter(pk=self.cervezas.pk).update(padre=bebidas)
        Producto.objects.create(nombre='corona', categoria=self.cervezas)
        Producto.objects.create(nombre='hielo', categoria=bebidas)
        r = self.client.get(reverse('admin:catalogo_producto_changelist'), {'grupo': f'{bebidas.pk}-solo'})
        self.assertEqual([p.nombre for p in r.context['cl'].result_list], ['HIELO'])
        self.assertEqual([(p['texto'], p['total']) for p in r.context['dentro']], [('Todas', 2), ('CERVEZAS', 1), ('Sin subcategoría', 1)])

    def test_lista_de_categorias_crear_mover_y_errores(self):
        url = reverse('admin:catalogo_categoria_changelist')
        guardar = lambda **datos: self.client.post(url, {'activa': 'on'} | datos)
        self.assertEqual(guardar(nombre='bebidas').json(), {'ok': True})
        bebidas = Categoria.objects.get(nombre='BEBIDAS')
        self.assertEqual(guardar(nombre='ron', padre=bebidas.pk).status_code, 200)
        self.assertEqual(guardar(id=self.cervezas.pk, nombre='cervezas', padre=bebidas.pk).status_code, 200)
        self.assertEqual([c.nombre for c in bebidas.hijas.all()], ['CERVEZAS', 'RON'])
        self.cervezas.refresh_from_db()
        self.assertEqual(self.cervezas.slug, 'cervezas')
        r = guardar(nombre='Ron', padre=self.celulares.pk)
        self.assertEqual((r.status_code, r.json()['ok']), (400, False))
        self.assertIn('subcategorías', guardar(id=bebidas.pk, nombre='bebidas', padre=self.celulares.pk).json()['mensaje'])
        self.assertEqual(guardar(id=99999, nombre='x').status_code, 404)
        self.assertContains(self.client.get(url), 'Agregar subcategoría')

    def test_categorias_sin_permiso(self):
        self.client.force_login(User.objects.create_user('otro', is_staff=True))
        url = reverse('admin:catalogo_categoria_changelist')
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(url, {'nombre': 'x'}).status_code, 403)
        self.assertFalse(Categoria.objects.filter(nombre='X').exists())

    def test_casillas_agrupadas_en_la_clave(self):
        Categoria.objects.filter(pk=self.cervezas.pk).update(padre=self.celulares)
        clave = ClaveAPI(sistema='Bar')
        clave.generar()
        clave.save()
        clave.categorias.set([self.cervezas])
        r = self.client.get(reverse('admin:catalogo_claveapi_change', args=[clave.pk]))
        self.assertContains(r, f'name="categorias" value="{self.cervezas.pk}" checked')
        self.assertContains(r, f'name="categorias" value="{self.celulares.pk}">')

    def test_login_y_salir(self):
        self.client.logout()
        self.assertContains(self.client.get(reverse('admin:login')), 'Entra al catálogo')
        self.assertContains(self.client.post(reverse('admin:login'), {'username': 'x', 'password': 'y'}), 'nota-error')

    def test_un_grupo_no_va_dentro_de_otro(self):
        self.cervezas.padre = self.celulares
        self.cervezas.full_clean()
        self.cervezas.save()
        self.celulares.padre = Categoria.objects.create(nombre='x')
        with self.assertRaises(ValidationError):
            self.celulares.full_clean()

    def test_carga_masiva(self):
        Producto.objects.create(nombre='PRESIDENTE', categoria=self.cervezas)
        respuesta = self.client.post(self.url_carga, {'categoria': self.cervezas.pk, 'fotos': [
            imagen(nombre='CORONA-PN.png'), imagen(nombre='presidente.png'), SimpleUploadedFile('mala.png', b'no')]})
        self.assertContains(respuesta, 'no es una imagen válida')
        self.assertEqual(list(Producto.objects.values_list('nombre', flat=True)), ['CORONA PEQUEÑA', 'PRESIDENTE'])
        self.assertEqual(len(self.fotos()), 2)

    def test_carga_de_una_en_una(self):
        r = self.client.post(self.url_carga, {'categoria': self.cervezas.pk, 'fotos': imagen(nombre='BRUGAL.png')},
                             headers={'accept': 'application/json'})
        self.assertTrue(r.json()['resultados'][0]['ok'])

    def test_dos_fotos_del_mismo_producto_a_la_vez(self):
        from .carga import cargar_foto
        Producto.objects.create(nombre='BRUGAL', categoria=self.cervezas)
        buscar = Producto.objects.filter
        for revisa in (True, False):  # la otra terminó antes de revisar el nombre, o justo después
            primera = [True]

            def aun_no_existe(*args, **filtro):
                if primera:
                    primera.clear()
                    return Producto.objects.none()
                return buscar(*args, **filtro)
            limpiar = Producto.full_clean if revisa else lambda producto: None
            with patch.object(Producto.objects, 'filter', side_effect=aun_no_existe), patch.object(Producto, 'full_clean', limpiar):
                r = cargar_foto(self.cervezas, imagen(nombre='BRUGAL.png'))
            self.assertEqual((r['ok'], r['mensaje']), (True, 'Ya existía: foto actualizada'))
        self.assertTrue(Producto.objects.get(nombre='BRUGAL').foto)

    def test_carga_sin_categoria_dice_por_que(self):
        r = self.client.post(self.url_carga, {'categoria': '', 'fotos': imagen()}, headers={'accept': 'application/json'})
        self.assertEqual(r.status_code, 400)
        self.assertTrue(r.json()['mensaje'])

    def test_formulario_con_porcentaje(self):
        url, mandar = reverse('admin:catalogo_producto_add'), {'x-subida': '1'}
        datos = {'nombre': 'Malta', 'categoria': self.cervezas.pk, 'activo': 'on'}
        r = self.client.post(url, datos | {'foto': imagen()}, headers=mandar)
        self.assertEqual(r.json(), {'ok': True, 'url': reverse('admin:catalogo_producto_changelist')})
        r = self.client.post(url, datos | {'foto': imagen()}, headers=mandar)
        self.assertEqual(r.status_code, 400)
        self.assertIn('Ya existe', r.json()['mensaje'])
        self.assertEqual(Producto.objects.filter(nombre='MALTA').count(), 1)
        r = self.client.post(url, datos | {'categoria': '', 'foto': imagen()}, headers=mandar)
        self.assertIn('Categoría: ', r.json()['mensaje'])
        error = ClientError({'Error': {'Code': 'AccessDenied'}}, 'PutObject')
        with patch.object(Producto._meta.get_field('foto').storage, 'save', side_effect=error), self.assertLogs('apps.catalogo.admin'):
            r = self.client.post(url, datos | {'nombre': 'Otra', 'foto': imagen()}, headers=mandar)
        self.assertEqual(r.status_code, 502)
        self.assertIn('AccessDenied', r.json()['mensaje'])

    def test_carga_exige_entrar(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url_carga).status_code, 302)

    def test_clave_se_muestra_una_vez_y_no_se_guarda(self):
        r = self.client.post(reverse('admin:catalogo_claveapi_add'), {'sistema': 'Bar Cloud', 'activa': 'on', 'categorias': [self.cervezas.pk]})
        clave = r.context_data['clave']
        self.assertContains(r, clave)
        guardada = ClaveAPI.objects.get()
        self.assertNotIn(clave, str(vars(guardada)))
        self.assertEqual(self.client.get('/api/categorias/', headers={'x-api-key': clave}).json(), [{'nombre': 'CERVEZAS', 'slug': 'cervezas', 'grupo': None}])
        # Al generar otra, la anterior deja de servir
        r = self.client.post(reverse('admin:catalogo_claveapi_changelist'), {'action': 'generar_otra', '_selected_action': guardada.pk})
        self.assertEqual(self.client.get('/api/categorias/', headers={'x-api-key': clave}).status_code, 401)
        self.assertEqual(self.client.get('/api/categorias/', headers={'x-api-key': r.context_data['clave']}).status_code, 200)


class ApiTests(ConFotos):
    def setUp(self):
        super().setUp()
        self.corona = Producto.objects.create(nombre='corona pequeña', categoria=self.cervezas, foto=imagen())
        self.iphone = Producto.objects.create(nombre='iphone 15', categoria=self.celulares)
        self.clave = ClaveAPI(sistema='Bar Cloud')
        self.texto = self.clave.generar()
        self.clave.save()
        self.clave.categorias.add(self.cervezas)

    def pedir(self, ruta, **datos):
        return self.client.get('/api/' + ruta, datos, headers={'x-api-key': self.texto})

    def nombres(self, **datos):
        return [p['nombre'] for p in self.pedir('productos/', **datos).json()['results']]

    def test_sin_clave_o_desactivada(self):
        self.assertEqual(self.client.get('/api/productos/').status_code, 401)
        self.assertEqual(self.client.get('/api/productos/', headers={'x-api-key': 'mala'}).status_code, 401)
        ClaveAPI.objects.update(activa=False)
        self.assertEqual(self.pedir('productos/').status_code, 401)

    def test_el_panel_no_da_acceso_a_la_api(self):
        self.client.force_login(User.objects.create_superuser('admin'))
        self.assertEqual(self.client.get('/api/productos/').status_code, 401)

    def test_solo_ve_sus_categorias(self):
        self.assertEqual([c['slug'] for c in self.pedir('categorias/').json()], ['cervezas'])
        self.assertEqual(self.nombres(), ['CORONA PEQUEÑA'])
        self.assertEqual(self.nombres(categoria='celulares'), [])
        self.assertEqual(self.nombres(buscar='iphone'), [])
        self.assertEqual(self.pedir(f'productos/{self.iphone.codigo}/').status_code, 404)

    def test_un_grupo_incluye_sus_categorias(self):
        bebidas = Categoria.objects.create(nombre='bebidas')
        Categoria.objects.filter(pk=self.cervezas.pk).update(padre=bebidas)
        self.clave.categorias.set([bebidas])
        self.assertEqual([(c['slug'], c['grupo']) for c in self.pedir('categorias/').json()], [('bebidas', None), ('cervezas', 'bebidas')])
        for categoria in ('bebidas', 'cervezas'):
            self.assertEqual(self.nombres(categoria=categoria), ['CORONA PEQUEÑA'])
        self.assertEqual(self.pedir(f'productos/{self.iphone.codigo}/').status_code, 404)
        Categoria.objects.filter(pk=bebidas.pk).update(activa=False)
        self.assertEqual(self.nombres(), [])

    def test_permiso_de_una_categoria_no_abre_todo_el_grupo(self):
        bebidas = Categoria.objects.create(nombre='bebidas')
        Categoria.objects.update(padre=bebidas)
        Categoria.objects.filter(pk=bebidas.pk).update(padre=None)
        self.assertEqual(self.nombres(categoria='bebidas'), ['CORONA PEQUEÑA'])

    def test_detalle(self):
        self.assertEqual(self.pedir(f'productos/{self.corona.codigo}/').json(), {
            'codigo': self.corona.codigo, 'nombre': 'CORONA PEQUEÑA', 'categoria': 'cervezas', 'grupo': None, 'marca': '', 'modelo': '',
            'foto_url': f'http://testserver/media/productos/cervezas/{self.corona.codigo}.webp?v=1'})

    def test_buscar(self):
        self.assertEqual(self.nombres(buscar='Pequena corona'), ['CORONA PEQUEÑA'])

    def test_inactivos_no_salen(self):
        Producto.objects.update(activo=False)
        self.assertEqual(self.nombres(), [])

    def test_solo_lectura(self):
        self.assertEqual(self.client.post('/api/productos/', {}, headers={'x-api-key': self.texto}).status_code, 405)

    def test_limite_de_peticiones(self):
        with patch.object(LimitePorClave, 'THROTTLE_RATES', {'clave': '2/min'}):
            self.assertEqual([self.pedir('categorias/').status_code for _ in range(3)], [200, 200, 429])

    def sugerir(self, **datos):
        datos = {'nombre': 'mangú', 'negocio': 'Doña María', 'categoria': 'cervezas',
                 'foto': base64.b64encode(imagen().read()).decode()} | datos
        return self.client.post('/api/sugerencias/', datos, 'application/json', headers={'x-api-key': self.texto})

    def test_foto_de_un_negocio_se_revisa_y_se_agrega(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.sugerir().status_code, 201)
            self.assertEqual(self.sugerir().status_code, 201)  # la misma otra vez: no se repite
        s = Sugerencia.objects.get()
        self.assertEqual(self.nombres(buscar='mangu'), [])
        self.client.force_login(User.objects.create_superuser('admin'))
        lista = reverse('admin:catalogo_sugerencia_changelist')
        self.assertContains(self.client.get(lista), 'Doña María')
        url = reverse('admin:catalogo_sugerencia_change', args=[s.pk])
        self.assertContains(self.client.get(url), 'Agregar al catálogo')
        self.assertContains(self.client.post(url, {'nombre': 'corona pequeña', 'categoria': self.cervezas.pk}), 'Ya tienes un producto')
        with self.captureOnCommitCallbacks(execute=True):
            self.assertRedirects(self.client.post(url, {'nombre': 'mangú', 'categoria': self.cervezas.pk}), lista)
        self.assertEqual(self.nombres(buscar='mangu'), ['MANGÚ'])
        self.assertFalse(Sugerencia.objects.exists())
        self.assertEqual(len(self.fotos()), 2)

    def test_el_panel_muestra_primero_los_que_empiezan_con_esas_letras(self):
        for nombre in ('AGUA ZETA', 'ZUMO'):
            Producto.objects.create(nombre=nombre, categoria=self.cervezas)
        self.client.force_login(User.objects.create_superuser('admin'))
        r = self.client.get(reverse('admin:catalogo_producto_changelist'), {'q': 'z'})
        self.assertEqual([p.nombre for p in r.context['cl'].result_list], ['ZUMO', 'AGUA ZETA'])

    def test_si_cloudflare_falla_se_avisa_y_no_se_guarda(self):
        producto = Producto.objects.get(nombre='CORONA PEQUEÑA')
        self.client.force_login(User.objects.create_superuser('admin'))
        url = reverse('admin:catalogo_producto_change', args=[producto.pk])
        error = ClientError({'Error': {'Code': 'InvalidAccessKeyId'}}, 'PutObject')
        with patch.object(Producto._meta.get_field('foto').storage, 'save', side_effect=error), self.assertLogs('apps.catalogo.admin'):
            r = self.client.post(url, {'nombre': 'OTRO', 'categoria': producto.categoria_id, 'foto': imagen()}, follow=True)
        self.assertContains(r, 'Cloudflare no recibió la foto (InvalidAccessKeyId)')
        with patch.object(Producto._meta.get_field('foto').storage, 'save', side_effect=error), self.assertLogs('apps.catalogo.carga'):
            r = self.client.post(reverse('admin:catalogo_producto_carga'), {'categoria': producto.categoria_id, 'fotos': imagen()})
        self.assertContains(r, 'InvalidAccessKeyId')
        producto.refresh_from_db()
        self.assertEqual(producto.nombre, 'CORONA PEQUEÑA')

    def test_sugerencias_que_no_se_guardan(self):
        self.assertEqual(self.sugerir(nombre='Corona pequena').status_code, 200)  # ya está en el catálogo
        self.assertEqual(self.sugerir(foto='???').status_code, 400)
        self.assertEqual(self.sugerir(foto=base64.b64encode(b'no').decode()).status_code, 400)
        self.assertEqual(self.client.post('/api/sugerencias/', {}, 'application/json').status_code, 401)
        self.assertFalse(Sugerencia.objects.exists())


class MenuDelClicDerechoTests(TestCase):
    """Cambiar el nombre, la categoría o el estado de un producto desde la lista (static/menu.js)."""
    def setUp(self):
        self.bebidas = Categoria.objects.create(nombre='BEBIDAS')
        self.ron = Categoria.objects.create(nombre='RON', padre=self.bebidas)
        self.producto = Producto.objects.create(nombre='BRUGAL', categoria=self.bebidas, marca='BRUGAL')
        self.url = reverse('admin:catalogo_producto_cambiar', args=[self.producto.pk])
        self.client.force_login(User.objects.create_superuser('admin'))

    def test_cambia_solo_lo_que_llega(self):
        for datos in ({'nombre': 'brugal añejo'}, {'categoria': self.ron.pk}, {'activo': ''}):
            self.assertEqual(self.client.post(self.url, datos).json(), {'ok': True})
        self.producto.refresh_from_db()
        p = self.producto
        self.assertEqual((p.nombre, p.nombre_busqueda, p.categoria, p.activo, p.marca), ('BRUGAL AÑEJO', 'brugal anejo', self.ron, False, 'BRUGAL'))
        self.client.post(self.url, {'activo': '1'})
        self.producto.refresh_from_db()
        self.assertTrue(self.producto.activo)

    def test_dice_por_que_no_se_pudo(self):
        Producto.objects.create(nombre='BRUGAL', categoria=self.ron)
        r = self.client.post(self.url, {'categoria': self.ron.pk})
        self.assertEqual(r.status_code, 400)
        self.assertIn('Ya existe un producto con ese nombre', r.json()['mensaje'])
        for datos in ({'nombre': ' '}, {'nombre': 'X' * 121}, {}, {'foto': SimpleUploadedFile('x.png', b'no es una foto')}):
            self.assertEqual(self.client.post(self.url, datos).status_code, 400, datos)
        self.producto.refresh_from_db()
        self.assertEqual((self.producto.nombre, self.producto.categoria), ('BRUGAL', self.bebidas))
        self.assertEqual(self.client.post(self.url, {'categoria': 999}).status_code, 404)

    def test_solo_quien_puede_cambiar(self):
        self.assertEqual(self.client.get(self.url).status_code, 403)
        mira = User.objects.create_user('mira', is_staff=True)
        mira.user_permissions.add(Permission.objects.get(codename='view_producto'))
        self.client.force_login(mira)
        self.assertEqual(self.client.post(self.url, {'nombre': 'OTRO'}).status_code, 403)
        lista = self.client.get(reverse('admin:catalogo_producto_changelist'))
        self.assertNotContains(lista, 'Mover a')
        self.assertNotContains(lista, 'data-borra>')
        self.assertContains(lista, 'Propiedades')

    def test_el_menu_escapa_los_nombres(self):
        Producto.objects.filter(pk=self.producto.pk).update(nombre='"><img src=x onerror=alert(1)>')
        self.assertNotContains(self.client.get(reverse('admin:catalogo_producto_changelist')), '<img src=x')
