"""Elegir categorías en el panel: primero la principal (BEBIDAS) y después la subcategoría (RON)."""
from django import forms
from django.template.loader import render_to_string

from .models import Categoria


class SelectorCategoria(forms.Select):
    """Una sola lista para el servidor; static/categorias.js la separa en principal y subcategoría."""
    class Media:
        js = ['categorias.js']

    def __init__(self, attrs=None, choices=()):
        super().__init__({'class': 'elige-categoria'} | (attrs or {}), choices)

    def create_option(self, name, value, label, *args, **kwargs):
        opcion = super().create_option(name, value, label, *args, **kwargs)
        categoria = getattr(value, 'instance', None)
        if categoria:
            opcion['attrs'] |= {'data-nombre': categoria.nombre + ('' if categoria.activa else ' (desactivada)'),
                                'data-padre': categoria.padre_id or ''}
        return opcion


class CasillasCategorias(forms.CheckboxSelectMultiple):
    """Cada categoría principal con sus subcategorías debajo. Si se marca la principal, van todas."""
    class Media:
        js = ['categorias.js']

    def render(self, name, value, attrs=None, renderer=None):
        marcadas = {str(v) for v in value or []}
        grupos = {}
        for c in Categoria.objects.all():  # vienen ordenadas: cada principal y, debajo, las suyas
            c.marcada = str(c.pk) in marcadas
            if c.padre_id:
                grupos[c.padre_id].subcategorias.append(c)
            else:
                c.subcategorias = []
                grupos[c.pk] = c
        return render_to_string('admin/catalogo/casillas_categorias.html', {'name': name, 'grupos': grupos.values()})


class CategoriaForm(forms.ModelForm):
    class Meta:
        model = Categoria
        fields = ['nombre', 'padre', 'activa']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        textos = {
            'padre': ('Va dentro de', 'Ej.: RON va dentro de BEBIDAS.'),
            'activa': ('Activa', 'Si la apagas, los sistemas dejan de ver sus productos. Una principal apaga también sus subcategorías.'),
        }
        for nombre, (titulo, ayuda) in textos.items():
            if nombre in self.fields:
                self.fields[nombre].label, self.fields[nombre].help_text = titulo, ayuda
        if 'padre' in self.fields:
            self.fields['padre'].empty_label = 'Nada: es una categoría principal'
