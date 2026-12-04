"""Carga masiva: el nombre de cada archivo es el nombre del producto."""
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import Abreviatura, Producto
from .textos import nombre_desde_archivo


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
    return resumen | {'ok': True, 'id': producto.pk, 'mensaje': 'Creado' if nuevo else 'Ya existía: foto actualizada'}
