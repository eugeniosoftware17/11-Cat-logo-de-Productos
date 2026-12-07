from django import template

from ..models import Proyecto

register = template.Library()


@register.simple_tag
def proyectos_menu():
    """Los proyectos que salen en el menú, debajo de Alojamiento."""
    return list(Proyecto.objects.only('pk', 'nombre'))
