import logging

from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.db import models
from django.db.models import Case, Count, Q, Sum, Value, When
from django.http import JsonResponse
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path
from django.utils.html import format_html
from django.utils.http import urlencode

from . import instrucciones
from .carga import cargar_foto
from .imagenes import ERRORES_R2, explicar_error_r2
from .models import Abreviatura, Categoria, ClaveAPI, Producto, Sugerencia
from .textos import en_mayusculas, normalizar

log = logging.getLogger(__name__)
ESPACIO_GRATIS = 10 * 1024 ** 3  # 10 GB de Cloudflare R2

admin.site.site_header = 'Catálogo de Productos'
admin.site.site_title = 'Catálogo de Productos'
admin.site.index_title = 'Panel'
admin.site.enable_nav_sidebar = False  # el menú está en templates/admin/base_site.html


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ['nombre', 'grupo', 'slug', 'activa']
    list_editable = ['activa']
    fields = ['nombre', 'padre', 'activa', 'slug']
    search_fields = ['nombre']
    readonly_fields = ['slug']

    @admin.display(description='grupo')
    def grupo(self, categoria):
        return categoria.padre.nombre if categoria.padre else 'Es un grupo'


class SelectorVarios(forms.ClearableFileInput):
    allow_multiple_selected = True


class SelectorFoto(admin.widgets.AdminFileWidget):
    initial_text = 'Foto guardada'
    input_text = 'Cambiar foto'
    clear_checkbox_label = 'Quitar foto'


class FormularioCarga(forms.Form):
    categoria = forms.ModelChoiceField(Categoria.objects.all(), label='Categoría')
    # Cada foto se revisa por separado en cargar_foto, para que una mala no detenga a las demás
    fotos = forms.Field(label='Fotos', required=False, widget=SelectorVarios(
        attrs={'multiple': True, 'accept': 'image/jpeg,image/png,image/webp'}))


class FiltroGrupo(admin.SimpleListFilter):
    """Los productos de una categoría o, si es un grupo, los de todas las suyas."""
    title = 'categoría'
    parameter_name = 'grupo'

    def lookups(self, request, model_admin):
        return [(c.pk, str(c)) for c in Categoria.objects.all()]

    def queryset(self, request, queryset):
        if self.value() and self.value().isdigit():
            return queryset.filter(Q(categoria=self.value()) | Q(categoria__padre=self.value()))
        return queryset


class AvisaSiFallaR2:
    """Si Cloudflare no recibe la foto, lo dice en el panel en vez de mostrar un error 500. No se guarda nada."""
    def changeform_view(self, request, *args, **kwargs):
        try:
            return super().changeform_view(request, *args, **kwargs)
        except ERRORES_R2 as error:
            log.exception('Cloudflare R2 no recibió la foto')
            self.message_user(request, explicar_error_r2(error), messages.ERROR)
            return redirect(request.get_full_path())


@admin.register(Producto)
class ProductoAdmin(AvisaSiFallaR2, admin.ModelAdmin):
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
        pestanas, dentro = [pestana('Todos', {}, totales['todos'])], []
        for grupo in (c for c in categorias if not c.padre_id):
            hijas = [c for c in categorias if c.padre_id == grupo.pk]
            total = grupo.total + sum(c.total for c in hijas)
            abierto = puestos.get('grupo') in {str(c.pk) for c in [grupo, *hijas]}
            pestanas.append(pestana(grupo.nombre, {'grupo': str(grupo.pk)}, total, abierto))
            if abierto:
                dentro = [pestana(c.nombre, {'grupo': str(c.pk)}, c.total) for c in hijas]
        if totales['sin_foto']:
            pestanas.append(pestana('Sin foto', {'foto__isempty': '1'}, totales['sin_foto']))
        if totales['apagados']:
            pestanas.append(pestana('Desactivados', {'activo__exact': '0'}, totales['apagados']))
        peso = totales['peso'] or 0
        porcentaje = peso * 100 / ESPACIO_GRATIS
        return super().changelist_view(request, {'pestanas': pestanas, 'dentro': dentro, 'peso': peso,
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
        return ', '.join(p for p in partes if p)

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
        return format_html('<img src="{}" alt="" class="miniatura" loading="lazy">', producto.foto_url)

    def get_urls(self):
        return [path('carga-masiva/', self.admin_site.admin_view(self.carga_masiva),
                     name='catalogo_producto_carga')] + super().get_urls()

    def carga_masiva(self, request):
        if not (self.has_add_permission(request) and self.has_change_permission(request)):
            raise PermissionDenied
        formulario = FormularioCarga(request.POST or None)
        resultados = []
        if request.method == 'POST' and formulario.is_valid():
            fotos = request.FILES.getlist('fotos')
            categoria = formulario.cleaned_data['categoria']
            if not fotos:
                formulario.add_error('fotos', 'Elige al menos una foto.')
            resultados = [cargar_foto(categoria, foto) for foto in fotos]
        # La página manda las fotos de una en una, para que el servidor no corte por tiempo
        if request.headers.get('Accept') == 'application/json':
            return JsonResponse({'resultados': resultados}, status=200 if resultados else 400)
        return TemplateResponse(request, 'admin/catalogo/producto/carga_masiva.html', {
            **self.admin_site.each_context(request), 'opts': self.opts, 'title': 'Subir fotos', 'es_carga': True,
            'form': formulario, 'resultados': resultados})


@admin.register(Abreviatura)
class AbreviaturaAdmin(admin.ModelAdmin):
    list_display = ['corta', 'completa']


@admin.register(ClaveAPI)
class ClaveAPIAdmin(admin.ModelAdmin):
    list_display = ['sistema', 'clave_corta', 'activa', 'permitidas', 'creada']
    list_filter = ['activa']
    formfield_overrides = {models.ManyToManyField: {'widget': forms.CheckboxSelectMultiple}}
    fields = ['sistema', 'categorias', 'activa']
    actions = ['generar_otra']

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('categorias')

    @admin.display(description='clave')
    def clave_corta(self, clave):
        return clave.inicio + '…'

    @admin.display(description='categorías permitidas')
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
class SugerenciaAdmin(AvisaSiFallaR2, admin.ModelAdmin):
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
        return f'{sugerencia.negocio or "Sin nombre"}, {sugerencia.clave}'

    def response_change(self, request, obj):
        producto = obj.agregar_al_catalogo()
        self.message_user(request, f'{producto} se agregó al catálogo.')
        return redirect('admin:catalogo_sugerencia_changelist')
