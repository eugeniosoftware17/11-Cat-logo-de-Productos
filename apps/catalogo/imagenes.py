"""Preparación de las fotos antes de guardarlas en R2."""
import io

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from PIL import Image, ImageOps

ANCHO_MAXIMO = 800
CALIDAD = 80
PESO_MAXIMO = 10 * 1024 * 1024
# Una imagen puede pesar poco y ocupar muchísima memoria al abrirse
PIXELES_MAXIMOS = 50_000_000
FORMATOS = ('JPEG', 'PNG', 'WEBP', 'GIF', 'BMP', 'TIFF')


class FotoProcesada(ContentFile):
    """Foto que ya pasó por procesar_imagen (para no comprimirla dos veces)."""
    content_type = 'image/webp'  # sin esto R2 la entrega como descarga, no como imagen


def procesar_imagen(archivo):
    """Recibe una imagen y devuelve una FotoProcesada en WebP, derecha y de 800 px de ancho como máximo.

    Lanza ValidationError si no es una imagen o si es demasiado grande.
    """
    if archivo.size > PESO_MAXIMO:
        raise ValidationError('La foto pesa más de 10 MB.')
    try:
        archivo.seek(0)
        with Image.open(archivo, formats=FORMATOS) as original:
            if original.width * original.height > PIXELES_MAXIMOS:
                raise ValidationError('La foto tiene demasiados píxeles. Redúcela y vuelve a subirla.')
            imagen = ImageOps.exif_transpose(original)
            perfil = imagen.info.get('icc_profile') if imagen.mode in ('RGB', 'RGBA') else None
            imagen = imagen.convert('RGBA' if imagen.has_transparency_data else 'RGB')
        if imagen.width > ANCHO_MAXIMO:
            alto = max(1, round(imagen.height * ANCHO_MAXIMO / imagen.width))
            imagen = imagen.resize((ANCHO_MAXIMO, alto), Image.Resampling.LANCZOS)
        salida = io.BytesIO()
        # exif vacío: no se publica la ubicación ni los datos del teléfono
        imagen.save(salida, 'WEBP', quality=CALIDAD, method=6, exif=b'', icc_profile=perfil or b'')
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise ValidationError('El archivo no es una imagen válida. Usa JPG, PNG o WebP.') from error
    return FotoProcesada(salida.getvalue(), name='foto.webp')
