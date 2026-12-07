"""Carga masiva: el nombre de cada archivo es el nombre del producto."""
import logging

from django.core.exceptions import ValidationError
from django.db import transaction

from .imagenes import ERRORES_R2, explicar_error_r2
from .models import Abreviatura, Producto
from .textos import nombre_desde_archivo

log = logging.getLogger(__name__)


def cargar_foto(categoria, archivo):
    """Crea el producto, o le cambia la foto si ya existe. Devuelve un resumen para mostrarlo."""
    abreviaturas = dict(Abreviatura.objects.values_list('corta', 'completa'))
    nombre = nombre_desde_archivo(archivo.name, abreviaturas)
    resumen = {'archivo': archivo.name, 'nombre': nombre, 'ok': False, 'id': None}
    producto = Producto.objects.filter(categoria=categoria, nombre=nombre).first()
    nuevo = producto is None
    if nuevo:
        producto = Producto(categoria=categoria, nombre=nombre)
    producto.foto = archivo
    try:
        producto.full_clean()
        with transaction.atomic():
            producto.save()
    except ValidationError as error:
        return resumen | {'mensaje': ' '.join(error.messages)}
    except ERRORES_R2 as error:
        log.exception('Cloudflare R2 no recibió la foto')
        return resumen | {'mensaje': explicar_error_r2(error)}
    return resumen | {'ok': True, 'id': producto.pk, 'mensaje': 'Creado' if nuevo else 'Ya existía: foto actualizada'}
