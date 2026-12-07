from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db import models
from django.db.models import Count, F, Sum
from django.db.models.functions import Lower
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.template.defaultfilters import filesizeformat
from django.urls import path, reverse
from django.utils.html import format_html

from apps.catalogo import instrucciones
from apps.catalogo.admin import ESPACIO_GRATIS
from apps.catalogo.models import Producto

from .archivos import ACEPTADOS, PESO_DOCUMENTO, PESO_IMAGEN, extension, guardar
from .models import Archivo, Carpeta, ClaveAlojamiento, Proyecto
from .tabla import Orden


def url_explorar(proyecto_id, carpeta_id=None):
    if carpeta_id:
        return reverse('admin:alojamiento_proyecto_carpeta', args=[proyecto_id, carpeta_id])
    return reverse('admin:alojamiento_proyecto_explorar', args=[proyecto_id])


def porcentaje(peso):
    valor = peso * 100 / ESPACIO_GRATIS
    return f'{valor:.3f}' if valor < 1 else f'{valor:.1f}'


@admin.register(Proyecto)
class ProyectoAdmin(admin.ModelAdmin):
    fields = ['nombre', 'slug']
    readonly_fields = ['slug']

    def changelist_view(self, request, extra_context=None):
        if not self.has_view_permission(request):
            raise PermissionDenied
        proyectos = Proyecto.objects.annotate(peso_total=Sum('archivos__peso'), total=Count('archivos', distinct=True))
        # Las carpetas se cuentan aparte: en la misma consulta se multiplicarían con los archivos
        carpetas = dict(Carpeta.objects.values('proyecto').annotate(n=Count('pk')).values_list('proyecto', 'n'))
        proyectos = [p for p in proyectos]
        for p in proyectos:
            p.peso_total, p.carpetas_total = p.peso_total or 0, carpetas.get(p.pk, 0)
        alojamiento = sum(p.peso_total for p in proyectos)
        orden = Orden(request, [('nombre', 'Proyecto'), ('carpetas', 'Carpetas'), ('archivos', 'Archivos'), ('peso', 'Peso')])
        buscar = request.GET.get('q', '').strip()
        if buscar:
            proyectos = [p for p in proyectos if buscar.lower() in p.nombre.lower()]
        proyectos = orden.ordenar(proyectos, {'nombre': lambda p: p.nombre.lower(), 'carpetas': lambda p: p.carpetas_total,
                                              'archivos': lambda p: p.total, 'peso': lambda p: p.peso_total})
        catalogo = Producto.objects.aggregate(peso=Sum('foto_peso'))['peso'] or 0
        return TemplateResponse(request, 'admin/alojamiento/proyectos.html', {
            **self.admin_site.each_context(request), 'opts': self.opts, 'title': 'Alojamiento',
            'proyectos': proyectos, 'orden': orden, 'buscar': buscar, 'alojamiento': alojamiento, 'catalogo': catalogo,
            'usado': alojamiento + catalogo, 'porcentaje': porcentaje(alojamiento + catalogo)})

    def response_add(self, request, obj, post_url_continue=None):
        return redirect(url_explorar(obj.pk))

    def response_change(self, request, obj):
        self.message_user(request, f'Se guardó {obj}.')
        return redirect(url_explorar(obj.pk))

    def get_urls(self):
        vista = self.admin_site.admin_view
        return [
            path('<int:pk>/explorar/', vista(self.explorar), name='alojamiento_proyecto_explorar'),
            path('<int:pk>/explorar/<int:carpeta>/', vista(self.explorar), name='alojamiento_proyecto_carpeta'),
        ] + super().get_urls()

    def explorar(self, request, pk, carpeta=None):
        if not self.has_view_permission(request):
            raise PermissionDenied
        proyecto = get_object_or_404(Proyecto, pk=pk)
        actual = get_object_or_404(Carpeta.objects.select_related('padre'), pk=carpeta, proyecto=proyecto) if carpeta else None
        if request.method == 'POST':
            return self.accion(request, proyecto, actual)

        pesos = proyecto.pesos_por_carpeta()
        orden = Orden(request, [('nombre', 'Nombre'), ('peso', 'Peso'), ('fecha', 'Fecha')])
        buscar = request.GET.get('q', '').strip()[:80]
        tipo = request.GET.get('tipo') if request.GET.get('tipo') in (Archivo.IMAGEN, Archivo.DOCUMENTO) else ''
        if buscar:  # en todo el proyecto, no solo en esta carpeta
            subcarpetas = Carpeta.objects.filter(proyecto=proyecto, nombre__icontains=buscar).select_related('padre__padre__padre')
            archivos = Archivo.objects.filter(proyecto=proyecto, nombre__icontains=buscar).select_related('carpeta__padre__padre')
        else:
            subcarpetas = Carpeta.objects.filter(proyecto=proyecto, padre=actual)
            archivos = Archivo.objects.filter(proyecto=proyecto, carpeta=actual)
        subcarpetas = [] if tipo else list(subcarpetas)
        if tipo:
            archivos = archivos.filter(tipo=tipo)
        for c in subcarpetas:
            c.peso_total, c.total = pesos.get(c.pk, (0, 0))
        subcarpetas = orden.ordenar(subcarpetas, {'nombre': lambda c: c.nombre.lower(), 'peso': lambda c: c.peso_total,
                                                  'fecha': lambda c: c.creada})
        campo = {'nombre': Lower('nombre'), 'peso': F('peso'), 'fecha': F('creado')}[orden.campo]
        archivos = archivos.order_by(campo.desc() if orden.descendente else campo.asc(), 'pk')
        peso, total = pesos[actual.pk if actual else None]
        return TemplateResponse(request, 'admin/alojamiento/explorar.html', {
            **self.admin_site.each_context(request), 'opts': self.opts, 'title': actual.nombre if actual else proyecto.nombre,
            'proyecto': proyecto, 'actual': actual, 'camino': actual.camino() if actual else [],
            'subcarpetas': subcarpetas, 'archivos': archivos, 'peso': peso, 'total': total,
            'orden': orden, 'buscar': buscar, 'tipo': tipo,
            'filtros': [{'texto': t, 'url': orden.url_con(tipo=v), 'activo': tipo == v}
                        for v, t in (('', 'Todo'), (Archivo.IMAGEN, 'Imágenes'), (Archivo.DOCUMENTO, 'Documentos'))],
            'peso_proyecto': pesos[None][0], 'aceptados': ACEPTADOS, 'puede_cambiar': self.has_change_permission(request, proyecto),
            'peso_imagen': PESO_IMAGEN, 'peso_documento': PESO_DOCUMENTO})


    def accion(self, request, proyecto, actual):
        """Lo que se hace desde el explorador. La página lo pide con fetch y solo actualiza la tabla.

        Sin JavaScript también funciona: vuelve a la misma página con el aviso.
        """
        if not self.has_change_permission(request, proyecto):
            raise PermissionDenied
        accion = request.POST.get('accion')
        if accion == 'subir':
            resultados = [guardar(proyecto, actual, f) for f in request.FILES.getlist('archivos')]
            return JsonResponse({'resultados': resultados}, status=200 if resultados else 400)
        try:
            if accion == 'eliminar':
                mensaje = self.eliminar(request, proyecto)
            elif accion == 'renombrar':
                mensaje = self.renombrar(request, proyecto)
            else:
                mensaje = self.crear_carpeta(request, proyecto, actual)
        except ValidationError as error:
            textos = sum(error.message_dict.values(), []) if hasattr(error, 'error_dict') else error.messages
            return self.responder(request, False, ' '.join(textos))
        return self.responder(request, True, mensaje)

    def responder(self, request, ok, mensaje):
        if request.headers.get('Accept') == 'application/json':
            return JsonResponse({'ok': ok, 'mensaje': mensaje}, status=200 if ok else 400)
        self.message_user(request, mensaje, messages.SUCCESS if ok else messages.ERROR)
        return redirect(request.get_full_path())

    def crear_carpeta(self, request, proyecto, actual):
        nueva = Carpeta(proyecto=proyecto, padre=actual, nombre=request.POST.get('nombre', ''))
        nueva.full_clean()
        nueva.save()
        return f'Se creó la carpeta {nueva.nombre}.'

    def eliminar(self, request, proyecto):
        """Borra las carpetas (con todo lo de adentro) y los archivos marcados. R2 se limpia al terminar."""
        ids = lambda campo: [int(v) for v in request.POST.getlist(campo) if v.isdigit()]
        carpetas = Carpeta.objects.filter(proyecto=proyecto, pk__in=ids('carpetas'))
        archivos = Archivo.objects.filter(proyecto=proyecto, pk__in=ids('archivos'))
        if not (carpetas.exists() or archivos.exists()):
            raise ValidationError('No marcaste nada para eliminar.')
        sitio = self.admin_site
        if carpetas.exists() and not sitio._registry[Carpeta].has_delete_permission(request) or                 archivos.exists() and not sitio._registry[Archivo].has_delete_permission(request):
            raise PermissionDenied
        n_carpetas, n_archivos = carpetas.count(), archivos.count()
        with transaction.atomic():
            archivos.delete()
            carpetas.delete()  # se llevan sus subcarpetas y archivos
        partes = [f'{n} {p}{"s" if n != 1 else ""}' for n, p in ((n_carpetas, 'carpeta'), (n_archivos, 'archivo')) if n]
        return f'Se eliminó {" y ".join(partes)}.' if n_carpetas + n_archivos == 1 else f'Se eliminaron {" y ".join(partes)}.'

    def renombrar(self, request, proyecto):
        modelo = Carpeta if request.POST.get('tipo') == 'carpeta' else Archivo
        ident = request.POST.get('id', '')
        obj = get_object_or_404(modelo, pk=int(ident) if ident.isdigit() else 0, proyecto=proyecto)
        anterior = obj.nombre
        if modelo is Archivo:
            form = ArchivoForm({'nombre': request.POST.get('nombre', '')}, instance=obj)
            if not form.is_valid():
                raise ValidationError(form.errors['nombre'])
            form.save()
        else:
            obj.nombre = request.POST.get('nombre', '')
            obj.full_clean()
            obj.save()
        return f'«{anterior}» ahora se llama «{obj.nombre}».'


class VuelveAlExplorador:
    """Carpetas y archivos se ven en el explorador del proyecto: al guardar o borrar se vuelve ahí."""
    def has_module_permission(self, request):
        return False

    def changelist_view(self, request, extra_context=None):
        return redirect('admin:alojamiento_proyecto_changelist')

    def volver(self, obj):
        return url_explorar(obj.proyecto_id, self.carpeta_de(obj))

    def response_change(self, request, obj):
        self.message_user(request, f'Se guardó {obj.nombre}.')
        return redirect(self.volver(obj))

    def delete_model(self, request, obj):
        request.volver = self.volver(obj)
        super().delete_model(request, obj)

    def response_delete(self, request, obj_display, obj_id):
        self.message_user(request, f'Se borró {obj_display}.')
        return redirect(request.volver)


@admin.register(Carpeta)
class CarpetaAdmin(VuelveAlExplorador, admin.ModelAdmin):
    fields = ['nombre']

    def carpeta_de(self, carpeta):
        return carpeta.padre_id

    def has_add_permission(self, request):
        return False  # se crean desde el explorador


class ArchivoForm(forms.ModelForm):
    class Meta:
        model = Archivo
        fields = ['nombre']

    def clean_nombre(self):
        nombre = ' '.join(self.cleaned_data['nombre'].replace('/', ' ').split())
        if extension(nombre) != extension(self.instance.nombre):
            raise ValidationError(f'Deja la extensión .{extension(self.instance.nombre)} al final.')
        repetido = Archivo.objects.filter(proyecto=self.instance.proyecto_id, carpeta=self.instance.carpeta_id, nombre__iexact=nombre)
        if repetido.exclude(pk=self.instance.pk).exists():
            raise ValidationError('Ya hay un archivo con ese nombre en esta carpeta.')
        return nombre


@admin.register(Archivo)
class ArchivoAdmin(VuelveAlExplorador, admin.ModelAdmin):
    form = ArchivoForm
    readonly_fields = ['enlace', 'tipo', 'pesa', 'subido_por', 'creado']

    def carpeta_de(self, archivo):
        return archivo.carpeta_id

    def has_add_permission(self, request):
        return False  # se suben desde el explorador

    @admin.display(description='enlace')
    def enlace(self, archivo):
        return format_html('<a href="{0}" target="_blank" rel="noopener">{0}</a>', archivo.url)

    @admin.display(description='peso')
    def pesa(self, archivo):
        texto = filesizeformat(archivo.peso)
        if archivo.peso_original > archivo.peso:
            texto += f' (antes {filesizeformat(archivo.peso_original)})'
        return texto


@admin.register(ClaveAlojamiento)
class ClaveAlojamientoAdmin(admin.ModelAdmin):
    """Igual que las claves del catálogo, pero solo para /api/alojamiento/."""
    list_display = ['sistema', 'clave_corta', 'activa', 'permitidos', 'creada']
    list_filter = ['activa']
    formfield_overrides = {models.ManyToManyField: {'widget': forms.CheckboxSelectMultiple}}
    fields = ['sistema', 'proyectos', 'activa']
    actions = ['generar_otra']

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('proyectos')

    @admin.display(description='clave')
    def clave_corta(self, clave):
        return clave.inicio + '…'

    @admin.display(description='proyectos permitidos')
    def permitidos(self, clave):
        return ', '.join(p.nombre for p in clave.proyectos.all()) or 'Ninguno'

    def save_model(self, request, obj, form, change):
        if not change:
            request.clave_nueva = obj.generar()
        super().save_model(request, obj, form, change)

    def _mostrar(self, request, obj, clave):
        # Se muestra en la misma respuesta: así la clave nunca queda en una cookie ni en la sesión
        return TemplateResponse(request, 'admin/catalogo/clave_creada.html', {
            **self.admin_site.each_context(request), 'opts': self.opts,
            'title': f'Clave de {obj.sistema}', 'clave': clave, 'api': '/api/alojamiento/',
            'bloques': instrucciones.para_alojamiento(request, clave, obj.proyectos.all())})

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
