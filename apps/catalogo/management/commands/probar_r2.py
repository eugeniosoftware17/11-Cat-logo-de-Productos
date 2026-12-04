import io
import urllib.request

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError
from PIL import Image

from apps.catalogo.imagenes import procesar_imagen


class Command(BaseCommand):
    help = 'Sube una foto de prueba a R2, la abre desde su dirección pública y la borra.'

    def handle(self, *args, **options):
        if not settings.USA_R2:
            raise CommandError('R2 no está configurado en el .env')
        original = io.BytesIO()
        Image.new('RGB', (20, 20), 'black').save(original, 'PNG')
        foto = procesar_imagen(ContentFile(original.getvalue()))
        try:
            nombre = default_storage.save('pruebas/prueba.webp', foto)
        except Exception as error:
            raise CommandError(f'No se pudo subir. Revisa las claves, el bucket y el endpoint: {error}')
        try:
            url = default_storage.url(nombre)
            self.stdout.write(f'Subida. Abriendo {url}')
            # Cloudflare rechaza el nombre que usa Python por defecto
            pedido = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(pedido, timeout=15) as respuesta:
                if respuesta.headers['Content-Type'] != 'image/webp':
                    raise CommandError('La dirección respondió, pero no con la foto. Revisa R2_PUBLIC_URL.')
        except OSError as error:
            raise CommandError(f'Se subió, pero no abre desde la dirección pública. Revisa R2_PUBLIC_URL: {error}')
        finally:
            default_storage.delete(nombre)
        self.stdout.write(self.style.SUCCESS('R2 funciona: la foto se subió, se abrió y se borró.'))
