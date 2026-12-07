"""Alojamiento: archivos de cada proyecto, en carpetas, guardados en R2 dentro de alojamiento/."""
import hashlib
import logging
import secrets

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import Count, Sum
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils.text import slugify

log = logging.getLogger(__name__)


def limpiar_nombre(texto):
    return ' '.join(texto.replace('/', ' ').replace('\\', ' ').split())


class Proyecto(models.Model):
    nombre = models.CharField('nombre', max_length=80, unique=True)
    slug = models.SlugField('slug', max_length=90, unique=True, blank=True, editable=False,
                            help_text='Es el nombre que usan los sistemas en la API. No cambia aunque cambies el nombre.')
    creado = models.DateTimeField('creado', auto_now_add=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'proyecto'
        verbose_name_plural = 'proyectos'

    def __str__(self):
        return self.nombre

    def clean(self):
        self.nombre = limpiar_nombre(self.nombre)

    def save(self, *args, **kwargs):
        self.nombre = limpiar_nombre(self.nombre)
        if not self.slug:
            base = slugify(self.nombre) or 'proyecto'
            self.slug, numero = base, 2
            while Proyecto.objects.filter(slug=self.slug).exists():
                self.slug, numero = f'{base}-{numero}', numero + 1
        super().save(*args, **kwargs)

    def pesos_por_carpeta(self):
        """{id de carpeta: (peso, archivos)} contando también lo que hay en sus subcarpetas. La raíz es None."""
        padres = dict(self.carpetas.values_list('pk', 'padre_id'))
        totales = {pk: [0, 0] for pk in padres} | {None: [0, 0]}
        for fila in self.archivos.values('carpeta').annotate(peso=Sum('peso'), n=Count('pk')):
            carpeta = fila['carpeta']
            while True:  # se suma a la carpeta y a todas las de arriba
                totales[carpeta][0] += fila['peso']
                totales[carpeta][1] += fila['n']
                if carpeta is None:
                    break
                carpeta = padres[carpeta]
        return {pk: tuple(v) for pk, v in totales.items()}


class Carpeta(models.Model):
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='carpetas', verbose_name='proyecto')
    padre = models.ForeignKey('self', on_delete=models.CASCADE, null=True, blank=True, related_name='hijas', verbose_name='dentro de')
    nombre = models.CharField('nombre', max_length=80)
    creada = models.DateTimeField('creada', auto_now_add=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'carpeta'
        verbose_name_plural = 'carpetas'

    def __str__(self):
        return self.ruta()

    def camino(self):
        """Las carpetas desde la de arriba hasta esta."""
        carpetas, actual = [], self
        while actual:
            carpetas.insert(0, actual)
            actual = actual.padre
        return carpetas

    def ruta(self):
        return '/'.join(c.nombre for c in self.camino())

    def clean(self):
        self.nombre = limpiar_nombre(self.nombre)
        if not self.nombre:
            raise ValidationError({'nombre': 'Escribe un nombre.'})
        if self.padre_id and self.padre.proyecto_id != self.proyecto_id:
            raise ValidationError({'padre': 'Esa carpeta es de otro proyecto.'})
        if self.pk and self.padre_id and self in self.padre.camino():
            raise ValidationError({'padre': 'Una carpeta no puede ir dentro de sí misma.'})
        repetida = Carpeta.objects.filter(proyecto_id=self.proyecto_id, padre=self.padre, nombre__iexact=self.nombre).exclude(pk=self.pk)
        if repetida.exists():
            raise ValidationError({'nombre': 'Ya hay una carpeta con ese nombre aquí.'})


def ruta_archivo(archivo, nombre):
    # La carpeta no va en la dirección: así se puede renombrar o mover sin copiar nada en R2
    return f'alojamiento/{archivo.proyecto.slug}/{secrets.token_urlsafe(8)}/{archivo.nombre_en_r2()}'


class Archivo(models.Model):
    IMAGEN, DOCUMENTO = 'imagen', 'documento'
    proyecto = models.ForeignKey(Proyecto, on_delete=models.CASCADE, related_name='archivos', verbose_name='proyecto')
    carpeta = models.ForeignKey(Carpeta, on_delete=models.CASCADE, null=True, blank=True, related_name='archivos', verbose_name='carpeta')
    nombre = models.CharField('nombre', max_length=150)
    archivo = models.FileField('archivo', upload_to=ruta_archivo, max_length=250)
    tipo = models.CharField('tipo', max_length=10, choices=[(IMAGEN, 'Imagen'), (DOCUMENTO, 'Documento')], editable=False)
    peso = models.PositiveBigIntegerField('peso', default=0, editable=False, help_text='En bytes, ya comprimido.')
    peso_original = models.PositiveBigIntegerField('peso original', default=0, editable=False)
    subido_por = models.ForeignKey('ClaveAlojamiento', on_delete=models.SET_NULL, null=True, blank=True, editable=False,
                                   related_name='archivos', verbose_name='subido por')
    creado = models.DateTimeField('subido', auto_now_add=True)
    actualizado = models.DateTimeField('actualizado', auto_now=True)

    class Meta:
        ordering = ['nombre']
        verbose_name = 'archivo'
        verbose_name_plural = 'archivos'

    def __str__(self):
        return self.nombre

    def nombre_en_r2(self):
        base, punto, extension = self.nombre.rpartition('.')
        return f'{slugify(base) or "archivo"}.{extension.lower()}' if punto else slugify(self.nombre) or 'archivo'

    @property
    def url(self):
        return self.archivo.url


class ClaveAlojamiento(models.Model):
    """Permiso de un sistema para subir y ver archivos. Es aparte de las claves del catálogo: una no sirve para la otra.

    La clave no se guarda, solo su huella (SHA-256).
    """
    sistema = models.CharField('sistema', max_length=80, unique=True, help_text='Quién la usa. Ej.: Bar Cloud')
    inicio = models.CharField('clave', max_length=12, editable=False, help_text='Las primeras letras, para reconocerla.')
    huella = models.CharField(max_length=64, unique=True, editable=False)
    activa = models.BooleanField('activa', default=True)
    proyectos = models.ManyToManyField(Proyecto, blank=True, related_name='claves', verbose_name='proyectos permitidos',
                                       help_text='Los proyectos donde este sistema puede subir, ver y borrar archivos.')
    creada = models.DateTimeField('creada', auto_now_add=True)

    class Meta:
        ordering = ['sistema']
        verbose_name = 'clave de API del alojamiento'
        verbose_name_plural = 'claves de API del alojamiento'

    def __str__(self):
        return self.sistema

    @staticmethod
    def calcular_huella(clave):
        return hashlib.sha256(clave.encode()).hexdigest()

    def generar(self):
        """Pone una clave nueva y la devuelve. Es la única vez que se puede ver completa."""
        clave = 'aloj_' + secrets.token_urlsafe(32)
        self.inicio = clave[:9]
        self.huella = self.calcular_huella(clave)
        return clave


def borrar_de_r2(almacen, nombre):
    """Borra el archivo de R2 cuando el cambio ya quedó guardado en la base de datos."""
    def borrar():
        try:
            almacen.delete(nombre)
        except Exception:  # si R2 falla, sobra un archivo, pero la base queda bien
            log.exception('No se pudo borrar %s de R2', nombre)
    transaction.on_commit(borrar)


@receiver(post_delete, sender=Archivo)
def borrar_archivo_al_eliminar(sender, instance, **kwargs):
    # También corre al borrar una carpeta o un proyecto: Django borra sus archivos uno por uno
    if instance.archivo:
        borrar_de_r2(instance.archivo.storage, instance.archivo.name)
