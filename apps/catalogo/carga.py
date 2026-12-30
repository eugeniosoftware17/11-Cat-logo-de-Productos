"""Carga masiva: el nombre de cada archivo es el nombre del producto."""
import logging

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from .imagenes import ERRORES_R2, explicar_error_r2
from .models import Abreviatura, Producto, borrar_foto
from .textos import nombre_desde_archivo

log = logging.getLogger(__name__)


def cargar_foto(categoria, archivo, otra_vez=True):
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
    except (ValidationError, IntegrityError) as error:
        # Dos fotos del mismo producto llegaron a la vez (CORONA.jpg y CORONA.png): la segunda le cambia la foto
        if nuevo and otra_vez and Producto.objects.filter(categoria=categoria, nombre=nombre).exists():
            if isinstance(error, IntegrityError):  # alcanzó a guardarse el archivo del que no se creó
                borrar_foto(producto.foto.storage, producto.foto.name)
            return cargar_foto(categoria, archivo, otra_vez=False)
        if isinstance(error, IntegrityError):
            raise
        return resumen | {'mensaje': ' '.join(error.messages)}
    except ERRORES_R2 as error:
        log.exception('Cloudflare R2 no recibió la foto')
        return resumen | {'mensaje': explicar_error_r2(error)}
    return resumen | {'ok': True, 'id': producto.pk, 'mensaje': 'Creado' if nuevo else 'Ya existía: foto actualizada'}
