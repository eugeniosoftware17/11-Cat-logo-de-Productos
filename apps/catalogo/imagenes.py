"""Preparación de las fotos antes de guardarlas en R2."""
import io

from boto3.exceptions import Boto3Error
from botocore.exceptions import BotoCoreError, ClientError
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps, features

ANCHO_MAXIMO = 800
CALIDAD = 80
PESO_MAXIMO = 10 * 1024 * 1024
# Una imagen puede pesar poco y ocupar muchísima memoria al abrirse
PIXELES_MAXIMOS = 50_000_000
# AVIF: así vienen muchas fotos bajadas de internet, a veces con nombre .jpg
FORMATOS = ('JPEG', 'PNG', 'WEBP', 'GIF', 'BMP', 'TIFF') + (('AVIF',) if features.check('avif') else ())
TIPOS_HEIC = (b'heic', b'heix', b'hevc', b'heim', b'heis', b'mif1', b'msf1')

ERRORES_R2 = (Boto3Error, BotoCoreError, ClientError)


def explicar_error_r2(error):
    """El código que dio Cloudflare (InvalidAccessKeyId, AccessDenied…) o el tipo de error. Nunca lleva claves."""
    error = error if isinstance(error, ClientError) else error.__context__ if isinstance(error.__context__, ClientError) else error
    codigo = error.response.get('Error', {}).get('Code') if isinstance(error, ClientError) else type(error).__name__
    return f'No se guardó: Cloudflare no recibió la foto ({codigo}). Revisa los datos de R2 en el servidor.'


class FotoProcesada(ContentFile):
    """Foto que ya pasó por procesar_imagen (para no comprimirla dos veces)."""
    content_type = 'image/webp'  # sin esto R2 la entrega como descarga, no como imagen


def procesar_imagen(archivo, ancho_maximo=ANCHO_MAXIMO, peso_maximo=PESO_MAXIMO, calidad=CALIDAD, sin_perdida=False):
    """Recibe una imagen y devuelve una FotoProcesada en WebP, derecha y de 800 px de ancho como máximo.

    ancho_maximo=None la deja de su tamaño. sin_perdida=True guarda los píxeles exactos (WebP sin pérdida):
    pesa más, pero los textos y bordes de una captura de pantalla quedan nítidos.

    Lanza ValidationError si no es una imagen o si es demasiado grande.
    """
    if archivo.size > peso_maximo:
        raise ValidationError(f'La foto pesa más de {peso_maximo // (1024 * 1024)} MB.')
    try:
        archivo.seek(0)
        with Image.open(archivo, formats=FORMATOS) as original:
            if original.width * original.height > PIXELES_MAXIMOS:
                raise ValidationError('La foto tiene demasiados píxeles. Redúcela y vuelve a subirla.')
            if ancho_maximo:
                original.draft(None, (ancho_maximo, ancho_maximo))  # un JPG grande se abre ya reducido: mucho más rápido
            imagen = ImageOps.exif_transpose(original)
            perfil = imagen.info.get('icc_profile') if imagen.mode in ('RGB', 'RGBA') else None
            imagen = imagen.convert('RGBA' if imagen.has_transparency_data else 'RGB')
        if ancho_maximo and imagen.width > ancho_maximo:
            alto = max(1, round(imagen.height * ancho_maximo / imagen.width))
            imagen = imagen.resize((ancho_maximo, alto), Image.Resampling.LANCZOS)
        salida = io.BytesIO()
        # exif vacío: no se publica la ubicación ni los datos del teléfono
        if sin_perdida:
            # En modo sin pérdida, quality es el esfuerzo de compresión (no baja la calidad); method 4 para no tardar
            imagen.save(salida, 'WEBP', lossless=True, quality=80, method=4, exif=b'', icc_profile=perfil or b'')
        else:
            imagen.save(salida, 'WEBP', quality=calidad, method=4, exif=b'', icc_profile=perfil or b'')
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        archivo.seek(4)
        inicio = archivo.read(8)
        if inicio[:4] == b'ftyp' and inicio[4:] in TIPOS_HEIC:
            raise ValidationError('Es una foto HEIC de iPhone y no se puede abrir. Guárdala como JPG y vuelve a subirla.') from error
        raise ValidationError('El archivo no es una imagen válida. Usa JPG, PNG, WebP o AVIF.') from error
    return FotoProcesada(salida.getvalue(), name='foto.webp')
