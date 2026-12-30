import json
import logging

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.db.models import Case, Count, Q, Sum, Value, When
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.defaultfilters import filesizeformat
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.http import urlencode

from . import instrucciones
from .carga import cargar_foto
from .formularios import CasillasCategorias, CategoriaForm, SelectorCategoria
from .imagenes import ERRORES_R2, explicar_error_r2
from .models import Abreviatura, Categoria, ClaveAPI, Producto, Sugerencia
from .templatetags.catalogo import icono
from .textos import en_mayusculas, normalizar

log = logging.getLogger(__name__)
ESPACIO_GRATIS = 10 * 1024 ** 3  # 10 GB de Cloudflare R2

admin.site.site_header = 'Catálogo de Productos'
admin.site.site_title = 'Catálogo de Productos'
admin.site.index_title = 'Panel'
admin.site.enable_nav_sidebar = False  # el menú está en templates/admin/base_site.html


def boton_menu(menu, nombre, **datos):
    """Los tres puntos de una tarjeta. Llevan los datos que usa el menú del clic derecho (static/menu.js)."""
    atributos = format_html_join('', ' data-{}="{}"', ({'nombre': nombre} | datos).items())
    return format_html('<button type="button" class="puntos-c" data-menu="{}" aria-label="Opciones de {}"{}>{}</button>',
                       menu, nombre, atributos, icono('puntos'))


class CategoriasFaciles:
    """Los campos de categoría del panel: principal y subcategoría, sin el botón + que abre otra ventana."""
    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.remote_field and db_field.remote_field.model is Categoria:
            if db_field.name == 'categoria':
                kwargs['widget'] = SelectorCategoria
            elif db_field.name == 'categorias':
                kwargs['widget'] = CasillasCategorias
                kwargs['help_text'] = 'Marca una categoría completa, como BEBIDAS, o solo algunas de adentro, como RON y AGUA.'
        campo = super().formfield_for_dbfield(db_field, request, **kwargs)
        if isinstance(getattr(campo, 'widget', None), admin.widgets.RelatedFieldWidgetWrapper):
            campo.widget = campo.widget.widget
        return campo


@admin.register(Categoria)
class CategoriaAdmin(CategoriasFaciles, admin.ModelAdmin):
    """La lista muestra cada categoría principal con sus subcategorías; se agregan, cambian y mueven en una ventanita."""
    form = CategoriaForm
    fields = ['nombre', 'padre', 'activa', 'slug']
    readonly_fields = ['slug']

    def changelist_view(self, request, extra_context=None):
        if not self.has_view_permission(request):
            raise PermissionDenied
        if request.method == 'POST':
            return self.guardar(request)
        categorias = list(Categoria.objects.annotate(total=Count('productos')))
        principales = [c for c in categorias if not c.padre_id]
        for p in principales:
            p.subcategorias = [c for c in categorias if c.padre_id == p.pk]
            p.total_completo = p.total + sum(c.total for c in p.subcategorias)
        return TemplateResponse(request, 'admin/catalogo/categoria/lista.html', {
            **self.admin_site.each_context(request), 'opts': self.opts, 'title': 'Categorías', 'principales': principales,
            'puede_agregar': self.has_add_permission(request), 'puede_cambiar': self.has_change_permission(request),
            'puede_borrar': self.has_delete_permission(request)})

    def guardar(self, request):
        """Lo que manda la ventanita: crear, o cambiar el nombre, el lugar o el estado."""
        ident = request.POST.get('id', '')
        categoria = get_object_or_404(Categoria, pk=int(ident) if ident.isdigit() else 0) if ident else None
        if not (self.has_change_permission(request, categoria) if categoria else self.has_add_permission(request)):
            raise PermissionDenied
        formulario = CategoriaForm(request.POST, instance=categoria)
        if not formulario.is_valid():
            return JsonResponse({'ok': False, 'mensaje': ' '.join(sum(formulario.errors.values(), []))}, status=400)
        obj = formulario.save()
        cambios = self.construct_change_message(request, formulario, [], add=not categoria)
        (self.log_change if categoria else self.log_addition)(request, obj, cambios)
        self.message_user(request, f'Se guardó {obj}.')
        return JsonResponse({'ok': True})


class SelectorVarios(forms.ClearableFileInput):
    allow_multiple_selected = True


class SelectorFoto(admin.widgets.AdminFileWidget):
    initial_text = 'Foto guardada'
    input_text = 'Cambiar foto'
    clear_checkbox_label = 'Quitar foto'


class FormularioCarga(forms.Form):
    categoria = forms.ModelChoiceField(Categoria.objects.all(), label='Categoría', widget=SelectorCategoria)
    # Cada foto se revisa por separado en cargar_foto, para que una mala no detenga a las demás
    fotos = forms.Field(label='Fotos', required=False, widget=SelectorVarios(
        attrs={'multiple': True, 'accept': 'image/jpeg,image/png,image/webp,image/avif'}))


class FiltroGrupo(admin.SimpleListFilter):
    """Los productos de una categoría o, si es principal, también los de sus subcategorías. Con «-solo» al final, sin ellas."""
    title = 'categoría'
    parameter_name = 'grupo'

    def lookups(self, request, model_admin):
        return [(c.pk, str(c)) for c in Categoria.objects.all()]

    def queryset(self, request, queryset):
        valor, _, solo = (self.value() or '').partition('-')
        if valor.isdigit() and solo:
            return queryset.filter(categoria=valor)
        if valor.isdigit():
            return queryset.filter(Q(categoria=self.value()) | Q(categoria__padre=self.value()))
        return queryset


class AvisaSiFallaR2:
    """Si Cloudflare no recibe la foto, lo dice en el panel en vez de mostrar un error 500. No se guarda nada."""
    def changeform_view(self, request, *args, **kwargs):
        con_porcentaje = request.method == 'POST' and 'X-Subida' in request.headers  # lo manda static/fotos.js
        try:
            respuesta = super().changeform_view(request, *args, **kwargs)
            if not con_porcentaje:
                return respuesta
            if respuesta.status_code == 302:
                return JsonResponse({'ok': True, 'url': respuesta.url})
            contexto = getattr(respuesta, 'context_data', None) or {}
            formulario = contexto['adminform'].form if 'adminform' in contexto else None
            textos = [f'{formulario.fields[campo].label}: {texto}' if campo in formulario.fields else texto
                      for campo, lista in formulario.errors.items() for texto in lista] if formulario else []
            return JsonResponse({'ok': False, 'mensaje': ' '.join(textos) or 'No se pudo guardar.'}, status=400)
        except ERRORES_R2 as error:
            log.exception('Cloudflare R2 no recibió la foto')
            if con_porcentaje:
                return JsonResponse({'ok': False, 'mensaje': explicar_error_r2(error)}, status=502)
            self.message_user(request, explicar_error_r2(error), messages.ERROR)
            return redirect(request.get_full_path())


@admin.register(Producto)
class ProductoAdmin(CategoriasFaciles, AvisaSiFallaR2, admin.ModelAdmin):
    list_display = ['miniatura', 'nombre', 'detalle']
    list_display_links = ['miniatura', 'nombre']
    actions = ['activar', 'desactivar']
    formfield_overrides = {models.ImageField: {'widget': SelectorFoto}}
    list_filter = [FiltroGrupo, 'activo', ('foto', admin.EmptyFieldListFilter)]
    list_select_related = ['categoria']
    list_per_page = 50
    show_full_result_count = False  # el total ya sale en las pestañas
    search_fields = ['nombre_busqueda', '=codigo', 'marca', 'modelo']
    search_help_text = 'Busca por nombre, código, marca o modelo.'
    fields = ['nombre', 'categoria', 'marca', 'modelo', 'foto', 'activo']
    readonly_fields = ['miniatura', 'codigo', 'creado', 'actualizado']

    def get_fields(self, request, obj=None):
        return self.fields + self.readonly_fields if obj else self.fields

    def changelist_view(self, request, extra_context=None):
        busqueda = {'q': request.GET['q']} if request.GET.get('q') else {}
        totales = Producto.objects.aggregate(
            peso=Sum('foto_peso'), todos=Count('pk'), sin_foto=Count('pk', filter=Q(foto='')), apagados=Count('pk', filter=Q(activo=False)))
        puestos = {k: v for k, v in request.GET.items() if k not in ('q', 'p', 'o')}

        def pestana(texto, filtro, total, activa=None):
            return {'texto': texto, 'total': total, 'url': '?' + urlencode(filtro | busqueda),
                    'activa': filtro == puestos if activa is None else activa}

        categorias = list(Categoria.objects.annotate(total=Count('productos')).order_by('nombre'))
        lugares = [(p, [c for c in categorias if c.padre_id == p.pk]) for p in categorias if not p.padre_id]  # Mover a…
        pestanas, dentro, elegida = [pestana('Todos', {}, totales['todos'])], [], ''
        for grupo in (c for c in categorias if not c.padre_id):
            hijas = [c for c in categorias if c.padre_id == grupo.pk]
            total = grupo.total + sum(c.total for c in hijas)
            valor = puestos.get('grupo', '')
            abierto = valor.partition('-')[0] in {str(c.pk) for c in [grupo, *hijas]}
            pestanas.append(pestana(grupo.nombre, {'grupo': str(grupo.pk)}, total, abierto))
            if abierto:
                if hijas:
                    dentro = [pestana('Todas', {'grupo': str(grupo.pk)}, total)]
                    dentro += [pestana(c.nombre, {'grupo': str(c.pk)}, c.total) for c in hijas]
                    if grupo.total:
                        dentro.append(pestana('Sin subcategoría', {'grupo': f'{grupo.pk}-solo'}, grupo.total))
                # Al agregar un producto o subir fotos desde aquí, la categoría ya sale puesta
                es_principal = valor.partition('-')[0] == str(grupo.pk)
                elegida = '?' + urlencode({'principal' if es_principal and hijas else 'categoria': valor.partition('-')[0]})
        if totales['sin_foto']:
            pestanas.append(pestana('Sin foto', {'foto__isempty': '1'}, totales['sin_foto']))
        if totales['apagados']:
            pestanas.append(pestana('Desactivados', {'activo__exact': '0'}, totales['apagados']))
        peso = totales['peso'] or 0
        porcentaje = peso * 100 / ESPACIO_GRATIS
        return super().changelist_view(request, {'pestanas': pestanas, 'dentro': dentro, 'lugares': lugares, 'elegida': elegida, 'peso': peso,
            # Con poco espacio usado hacen falta más decimales para que no salga 0 %
            'porcentaje': f'{porcentaje:.3f}' if porcentaje < 1 else f'{porcentaje:.1f}'} | (extra_context or {}))

    @admin.action(description='Activar los seleccionados', permissions=['change'])
    def activar(self, request, queryset):
        self.message_user(request, f'Productos activados: {queryset.update(activo=True)}')

    @admin.action(description='Desactivar los seleccionados', permissions=['change'])
    def desactivar(self, request, queryset):
        self.message_user(request, f'Productos desactivados: {queryset.update(activo=False)}')

    @admin.display(description='detalle')
    def detalle(self, producto):
        partes = [producto.categoria.nombre, f'{producto.marca} {producto.modelo}'.strip(), '' if producto.activo else 'Desactivado']
        fecha = lambda f: timezone.localtime(f).strftime('%d/%m/%Y')
        propiedades = [
            ('Código', producto.codigo), ('Categoría', str(producto.categoria)), ('Marca', producto.marca), ('Modelo', producto.modelo),
            ('Foto', filesizeformat(producto.foto_peso) if producto.foto else 'Sin foto'), ('Estado', 'Activo' if producto.activo else 'Desactivado'),
            ('Creado', fecha(producto.creado)), ('Último cambio', fecha(producto.actualizado))]
        return format_html('{}{}', ', '.join(p for p in partes if p), boton_menu(
            'menuProducto', producto.nombre, abrir=reverse('admin:catalogo_producto_change', args=[producto.pk]),
            cambiar=reverse('admin:catalogo_producto_cambiar', args=[producto.pk]),
            eliminar=reverse('admin:catalogo_producto_delete', args=[producto.pk]), foto=producto.foto_url or '',
            lugar=producto.categoria_id, activo='1' if producto.activo else '',
            pierde='Se borra también su foto y deja de salir en los sistemas. No se puede deshacer.',
            propiedades=json.dumps([p for p in propiedades if p[1]])))

    def get_search_results(self, request, queryset, search_term):
        texto = normalizar(search_term)
        queryset, repetidos = super().get_search_results(request, queryset, texto)
        if texto:  # primero los que empiezan con esas letras
            empieza = Case(When(nombre_busqueda__startswith=texto, then=Value(0)), default=Value(1))
            queryset = queryset.order_by(empieza, 'nombre')
        return queryset, repetidos

    @admin.display(description='vista')
    def miniatura(self, producto):
        if not producto.foto:
            return 'Sin foto'
        return format_html('<img src="{}" alt="" class="miniatura" loading="lazy" decoding="async">', producto.foto_url)

    def get_urls(self):
        return [path('carga-masiva/', self.admin_site.admin_view(self.carga_masiva),
                     name='catalogo_producto_carga'),
                path('<int:pk>/cambiar/', self.admin_site.admin_view(self.cambiar),
                     name='catalogo_producto_cambiar')] + super().get_urls()

    def cambiar(self, request, pk):
        """El menú del clic derecho: cambia solo lo que llega (nombre, categoría, foto o si está activo)."""
        producto = get_object_or_404(Producto, pk=pk)
        if request.method != 'POST' or not self.has_change_permission(request, producto):
            raise PermissionDenied
        cambios = []
        if 'nombre' in request.POST:
            producto.nombre = en_mayusculas(request.POST['nombre'])
            cambios.append('nombre')
        if 'categoria' in request.POST:
            valor = request.POST['categoria']
            producto.categoria = get_object_or_404(Categoria, pk=int(valor) if valor.isdigit() else 0)
            cambios.append('categoria')
        if 'activo' in request.POST:
            producto.activo = bool(request.POST['activo'])
            cambios.append('activo')
        if 'foto' in request.FILES:
            producto.foto = request.FILES['foto']
            cambios.append('foto')
        try:
            if not cambios:
                raise ValidationError('No llegó ningún cambio.')
            producto.full_clean()
            with transaction.atomic():
                producto.save()
        except ValidationError as error:
            return JsonResponse({'ok': False, 'mensaje': ' '.join(error.messages)}, status=400)
        except ERRORES_R2 as error:
            log.exception('Cloudflare R2 no recibió la foto')
            return JsonResponse({'ok': False, 'mensaje': explicar_error_r2(error)}, status=502)
        self.log_change(request, producto, [{'changed': {'fields': [str(Producto._meta.get_field(c).verbose_name) for c in cambios]}}])
        self.message_user(request, f'Se guardó {producto}.')
        return JsonResponse({'ok': True})

    def carga_masiva(self, request):
        if not (self.has_add_permission(request) and self.has_change_permission(request)):
            raise PermissionDenied
        formulario = FormularioCarga(request.POST or None, initial={'categoria': request.GET.get('categoria')})
        resultados = []
        if request.method == 'POST' and formulario.is_valid():
            fotos = request.FILES.getlist('fotos')
            categoria = formulario.cleaned_data['categoria']
            if not fotos:
                formulario.add_error('fotos', 'Elige al menos una foto.')
            resultados = [cargar_foto(categoria, foto) for foto in fotos]
        # La página manda las fotos de una en una, para que el servidor no corte por tiempo
        if request.headers.get('Accept') == 'application/json':
            mensaje = ' '.join(t for e in formulario.errors.values() for t in e)
            return JsonResponse({'resultados': resultados, 'mensaje': mensaje}, status=200 if resultados else 400)
        return TemplateResponse(request, 'admin/catalogo/producto/carga_masiva.html', {
            **self.admin_site.each_context(request), 'opts': self.opts, 'title': 'Subir fotos', 'es_carga': True,
            'form': formulario, 'resultados': resultados})


@admin.register(Abreviatura)
class AbreviaturaAdmin(admin.ModelAdmin):
    list_display = ['corta', 'completa']


@admin.register(ClaveAPI)
class ClaveAPIAdmin(CategoriasFaciles, admin.ModelAdmin):
    list_display = ['sistema', 'clave_corta', 'activa', 'permitidas', 'creada']
    list_filter = ['activa']
    fields = ['sistema', 'categorias', 'activa']
    actions = ['generar_otra']

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('categorias')

    @admin.display(description='clave')
    def clave_corta(self, clave):
        return clave.inicio + '…'

    @admin.display(description='qué puede ver')
    def permitidas(self, clave):
        return ', '.join(c.nombre for c in clave.categorias.all()) or 'Ninguna'

    def save_model(self, request, obj, form, change):
        if not change:
            request.clave_nueva = obj.generar()
        super().save_model(request, obj, form, change)

    def _mostrar(self, request, obj, clave):
        # Se muestra en la misma respuesta: así la clave nunca queda en una cookie ni en la sesión
        return TemplateResponse(request, 'admin/catalogo/clave_creada.html', {
            **self.admin_site.each_context(request), 'opts': self.opts,
            'title': f'Clave de {obj.sistema}', 'clave': clave,
            'bloques': instrucciones.para_catalogo(request, clave, obj.categorias.all())})

    def response_add(self, request, obj, post_url_continue=None):
        return self._mostrar(request, obj, request.clave_nueva)

    @admin.action(description='Generar una clave nueva (la anterior deja de servir)', permissions=['change'])
    def generar_otra(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(request, 'Elige una sola clave.', messages.WARNING)
            return None
        obj = queryset.get()
        clave = obj.generar()
        obj.save()
        self.log_change(request, obj, 'Se generó una clave nueva.')
        return self._mostrar(request, obj, clave)


class SugerenciaForm(forms.ModelForm):
    def clean(self):
        datos = super().clean()
        datos['nombre'] = en_mayusculas(datos.get('nombre', ''))
        if Producto.objects.filter(nombre=datos['nombre'], categoria=datos.get('categoria')).exists():
            self.add_error('nombre', 'Ya tienes un producto con ese nombre en esa categoría. Cambia el nombre o descarta la foto.')
        return datos


@admin.register(Sugerencia)
class SugerenciaAdmin(CategoriasFaciles, AvisaSiFallaR2, admin.ModelAdmin):
    form = SugerenciaForm
    list_display = ['miniatura', 'nombre', 'detalle']
    list_display_links = ['miniatura', 'nombre']
    fields = ['nombre', 'categoria', 'miniatura', 'clave', 'negocio', 'creada']
    readonly_fields = ['miniatura', 'clave', 'negocio', 'creada']

    def has_add_permission(self, request):
        return False

    @admin.display(description='vista')
    def miniatura(self, sugerencia):
        return format_html('<img src="{}" alt="" class="miniatura" loading="lazy">', sugerencia.foto.url)

    @admin.display(description='detalle')
    def detalle(self, sugerencia):
        return format_html('{}, {}{}', sugerencia.negocio or 'Sin nombre', sugerencia.clave, boton_menu(
            'menuSugerencia', sugerencia.nombre, abrir=reverse('admin:catalogo_sugerencia_change', args=[sugerencia.pk]),
            eliminar=reverse('admin:catalogo_sugerencia_delete', args=[sugerencia.pk]), foto=sugerencia.foto.url,
            pierde='La foto se borra y no se agrega al catálogo. No se puede deshacer.'))

    def response_change(self, request, obj):
        producto = obj.agregar_al_catalogo()
        self.message_user(request, f'{producto} se agregó al catálogo.')
        return redirect('admin:catalogo_sugerencia_changelist')
