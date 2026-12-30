from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from ..iconos import ICONOS, RELLENOS, TRAZOS
from ..models import Sugerencia

register = template.Library()


@register.simple_tag(takes_context=True)
def fotos_por_revisar(context):
    """Se usa en el título y en el menú: se cuenta una sola vez por página."""
    request = context['request']
    if not hasattr(request, 'fotos_por_revisar'):
        request.fotos_por_revisar = Sugerencia.objects.count()
    return request.fotos_por_revisar


@register.simple_tag
def icono(nombre, relleno=False):
    """Ícono decorativo: el texto o el aria-label va aparte. relleno: la opción del menú que está abierta."""
    if nombre in TRAZOS:
        return format_html('<svg class="t{}" viewBox="0 0 24 24" aria-hidden="true">{}</svg>', ' lleno' if relleno else '', mark_safe(TRAZOS[nombre]))
    trazo = (relleno and RELLENOS.get(nombre)) or ICONOS[nombre]
    return format_html('<svg class="g" viewBox="0 -960 960 960" aria-hidden="true"><path d="{}"/></svg>', mark_safe(trazo))


@register.filter
def iniciales(user):
    partes = (user.get_full_name() or user.get_username()).replace('@', ' ').split()
    return ''.join(p[0] for p in partes[:2]).upper() or '?'
