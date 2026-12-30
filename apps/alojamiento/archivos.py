"""Revisa y comprime cada archivo antes de guardarlo en R2."""
import logging
from pathlib import PurePath

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction

from apps.catalogo.imagenes import ERRORES_R2, explicar_error_r2, procesar_imagen

from .models import Archivo, Carpeta, borrar_de_r2, limpiar_nombre

log = logging.getLogger(__name__)

MB = 1024 * 1024
ANCHO_IMAGEN = 1920  # más grande que en el catálogo: aquí pueden ser fotos de trabajo
# Niveles de calidad que puede pedir quien sube (campo "calidad" de la API): (ancho máximo, calidad WebP, sin pérdida)
NIVELES_CALIDAD = {
    'normal': (ANCHO_IMAGEN, 80, False),  # liviana: fotos comunes
    'alta': (2560, 92, False),           # casi sin diferencia a la vista: capturas y fotos de producto
    'original': (None, 100, True),       # mismo tamaño y píxeles exactos (WebP sin pérdida); pesa más
}
PESO_IMAGEN = 20 * MB
PESO_DOCUMENTO = 20 * MB

IMAGENES = {'jpg', 'jpeg', 'png', 'webp', 'gif', 'bmp', 'tif', 'tiff', 'avif'}
ZIP, OFFICE_VIEJO = b'PK\x03\x04', b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'
# extensión: (tipo que se le dice a R2, cómo empieza el archivo; None = texto)
DOCUMENTOS = {
    'pdf': ('application/pdf', b'%PDF-'),
    'docx': ('application/vnd.openxmlformats-officedocument.wordprocessingml.document', ZIP),
    'xlsx': ('application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', ZIP),
    'pptx': ('application/vnd.openxmlformats-officedocument.presentationml.presentation', ZIP),
    'odt': ('application/vnd.oasis.opendocument.text', ZIP),
    'ods': ('application/vnd.oasis.opendocument.spreadsheet', ZIP),
    'doc': ('application/msword', OFFICE_VIEJO),
    'xls': ('application/vnd.ms-excel', OFFICE_VIEJO),
    'ppt': ('application/vnd.ms-powerpoint', OFFICE_VIEJO),
    'txt': ('text/plain; charset=utf-8', None),
    'csv': ('text/csv; charset=utf-8', None),
}
ACEPTADOS = ','.join(f'.{e}' for e in sorted(IMAGENES | DOCUMENTOS.keys()))


class Documento(ContentFile):
    content_type = 'application/octet-stream'


def extension(nombre):
    return PurePath(nombre).suffix.lower().lstrip('.')


def preparar(subido, calidad='normal'):
    """Devuelve (nombre, archivo listo, tipo). Las imágenes pasan a WebP; los documentos se revisan y van tal cual.

    calidad: 'normal', 'alta' u 'original' (ver NIVELES_CALIDAD); solo cambia algo en las imágenes.

    Lanza ValidationError si el archivo no se acepta.
    """
    nombre = limpiar_nombre(PurePath(subido.name or '').name)[:140] or 'archivo'
    ext = extension(nombre)
    if ext in IMAGENES:
        ancho, nivel, sin_perdida = NIVELES_CALIDAD[calidad]
        foto = procesar_imagen(subido, ancho_maximo=ancho, peso_maximo=PESO_IMAGEN, calidad=nivel, sin_perdida=sin_perdida)
        return f'{PurePath(nombre).stem}.webp', foto, Archivo.IMAGEN
    if ext not in DOCUMENTOS:
        raise ValidationError('Ese tipo de archivo no se acepta. Sube imágenes (JPG, PNG, WebP) o documentos (PDF, Word, Excel, PowerPoint, TXT, CSV).')
    if subido.size > PESO_DOCUMENTO:
        raise ValidationError(f'El documento pesa más de {PESO_DOCUMENTO // MB} MB.')
    subido.seek(0)
    datos = subido.read()
    tipo, inicio = DOCUMENTOS[ext]
    if not datos:
        raise ValidationError('El archivo está vacío.')
    if inicio and not datos.startswith(inicio) or inicio is None and b'\x00' in datos[:4096]:
        raise ValidationError(f'El archivo no es un {ext.upper()} de verdad.')
    documento = Documento(datos, name=nombre)
    documento.content_type = tipo
    return nombre, documento, Archivo.DOCUMENTO


def obtener_carpeta(proyecto, ruta, crear=False):
    """'Fotos/2026' -> la carpeta 2026 dentro de Fotos. Con crear=True hace las que falten. '' es la raíz."""
    carpeta = None
    for parte in (limpiar_nombre(p) for p in (ruta or '').split('/')):
        if not parte:
            continue
        encontrada = Carpeta.objects.filter(proyecto=proyecto, padre=carpeta, nombre__iexact=parte).first()
        if not encontrada:
            if not crear:
                raise ValidationError(f'No existe la carpeta {parte}.')
            encontrada = Carpeta(proyecto=proyecto, padre=carpeta, nombre=parte[:80])
            encontrada.full_clean()
            encontrada.save()
        carpeta = encontrada
    return carpeta


def guardar(proyecto, carpeta, subido, clave=None, calidad='normal'):
    """Guarda el archivo. Si ya hay uno con el mismo nombre en esa carpeta, lo reemplaza.

    Devuelve un resumen para mostrarlo en el panel o en la API.
    """
    resumen = {'archivo': subido.name, 'ok': False, 'id': None}
    try:
        nombre, listo, tipo = preparar(subido, calidad)
    except ValidationError as error:
        return resumen | {'mensaje': ' '.join(error.messages)}
    existente = Archivo.objects.filter(proyecto=proyecto, carpeta=carpeta, nombre__iexact=nombre).first()
    archivo = existente or Archivo(proyecto=proyecto, carpeta=carpeta)
    anterior = existente.archivo.name if existente else ''
    archivo.nombre, archivo.tipo, archivo.subido_por = nombre, tipo, clave or archivo.subido_por
    archivo.peso, archivo.peso_original = listo.size, subido.size
    archivo.archivo = listo
    try:
        with transaction.atomic():
            archivo.save()
            if anterior:
                borrar_de_r2(archivo.archivo.storage, anterior)
    except ERRORES_R2 as error:
        log.exception('Cloudflare R2 no recibió el archivo')
        return resumen | {'mensaje': explicar_error_r2(error)}
    return resumen | {'ok': True, 'id': archivo.pk, 'nombre': nombre, 'peso': archivo.peso, 'peso_original': archivo.peso_original,
                      'url': archivo.url, 'mensaje': 'Reemplazado' if existente else 'Guardado'}
