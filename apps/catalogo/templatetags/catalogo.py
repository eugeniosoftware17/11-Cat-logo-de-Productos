from django import template

from ..models import Sugerencia

register = template.Library()


@register.simple_tag(takes_context=True)
def fotos_por_revisar(context):
    """Se usa en el título y en el menú: se cuenta una sola vez por página."""
    request = context['request']
    if not hasattr(request, 'fotos_por_revisar'):
        request.fotos_por_revisar = Sugerencia.objects.count()
    return request.fotos_por_revisar
