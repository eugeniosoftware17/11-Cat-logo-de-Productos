import hashlib
import logging
import secrets

from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models.functions import Coalesce
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils.text import slugify

from .imagenes import FotoProcesada, procesar_imagen
from .textos import en_mayusculas, normalizar

log = logging.getLogger(__name__)

# Sin letras ni números que se confundan (0/O, 1/I/L)
LETRAS_CODIGO = '23456789ABCDEFGHJKMNPQRSTUVWXYZ'


def generar_codigo():
    return 'P' + ''.join(secrets.choice(LETRAS_CODIGO) for _ in range(8))


def ruta_foto(producto, archivo):
    # Los otros sistemas guardan la dirección de la foto: no cambia aunque se reemplace o cambie la categoría
    return producto.foto_anterior or f'productos/{producto.categoria.slug}/{producto.codigo}.webp'


class CategoriaManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().select_related('padre')  # el nombre completo lleva el del grupo


class Categoria(models.Model):
    """Una categoría principal (BEBIDAS, sin padre) o una subcategoría (RON, dentro de BEBIDAS). Hay un solo nivel."""
    nombre = models.CharField('nombre', max_length=60, unique=True)
    slug = models.SlugField('slug', max_length=70, unique=True, blank=True, editable=False,
                            help_text='Es el nombre que usan los sistemas en la API. No cambia aunque cambies el nombre.')
    padre = models.ForeignKey('self', on_delete=models.PROTECT, null=True, blank=True, related_name='hijas', verbose_name='grupo',
                              limit_choices_to={'padre': None}, help_text='Ej.: RONES va dentro de BEBIDAS. Déjalo vacío si esta es un grupo.')
    activa = models.BooleanField('activa', default=True, help_text='Si la desactivas, la API deja de mostrar sus productos. En un grupo, apaga todas las suyas.')

    objects = CategoriaManager()

    class Meta:
        # Cada grupo y, debajo, sus categorías
        ordering = [Coalesce('padre__nombre', 'nombre'), 'padre__nombre', 'nombre']
        verbose_name = 'categoría'
        verbose_name_plural = 'categorías'

    def __str__(self):
        return f'{self.padre.nombre} › {self.nombre}' if self.padre else self.nombre

    def clean(self):
        self.nombre = en_mayusculas(self.nombre)
        if self.padre and (self.padre == self or self.padre.padre_id):
            raise ValidationError({'padre': 'Elige una categoría principal, no una que ya está dentro de otra.'})
        if self.padre and self.pk and self.hijas.exists():
            raise ValidationError({'padre': 'Esta tiene subcategorías adentro, así que no puede ir dentro de otra.'})

    def save(self, *args, **kwargs):
        self.nombre = en_mayusculas(self.nombre)
        if not self.slug:
            base = slugify(self.nombre) or 'categoria'
            self.slug, numero = base, 2
            while Categoria.objects.filter(slug=self.slug).exists():
                self.slug, numero = f'{base}-{numero}', numero + 1
        super().save(*args, **kwargs)


class Producto(models.Model):
    nombre = models.CharField('nombre', max_length=120)
    nombre_busqueda = models.CharField(max_length=120, editable=False, blank=True, db_index=True)
    codigo = models.CharField('código', max_length=12, unique=True, default=generar_codigo, editable=False)
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, related_name='productos', verbose_name='categoría')
    marca = models.CharField('marca', max_length=60, blank=True)
    modelo = models.CharField('modelo', max_length=60, blank=True, help_text='Para celulares.')
    foto = models.ImageField('foto', upload_to=ruta_foto, blank=True, max_length=150, help_text='JPG, PNG o WebP de hasta 10 MB. Se comprime sola.')
    # Va al final de la dirección de la foto, para que al cambiarla nadie siga viendo la vieja
    foto_version = models.PositiveIntegerField(default=0, editable=False)
    foto_peso = models.PositiveIntegerField('peso de la foto', default=0, editable=False, help_text='En bytes, ya comprimida.')
    activo = models.BooleanField('activo', default=True, help_text='Si lo desactivas, deja de salir en la API.')
    creado = models.DateTimeField('creado', auto_now_add=True)
    actualizado = models.DateTimeField('actualizado', auto_now=True)

    class Meta:
        ordering = ['nombre', 'pk']
        constraints = [models.UniqueConstraint(
            fields=['categoria', 'nombre'], name='producto_unico_por_categoria',
            violation_error_message='Ya existe un producto con ese nombre en esta categoría.')]
        verbose_name = 'producto'
        verbose_name_plural = 'productos'

    def __str__(self):
        return self.nombre

    foto_anterior = ''

    @property
    def foto_url(self):
        return f'{self.foto.url}?v={self.foto_version}' if self.foto else None

    def _procesar_foto_nueva(self):
        if self.foto and not self.foto._committed and not isinstance(self.foto.file, FotoProcesada):
            self.foto = procesar_imagen(self.foto.file)

    def clean(self):
        self.nombre = en_mayusculas(self.nombre)
        try:
            self._procesar_foto_nueva()
        except ValidationError as error:
            raise ValidationError({'foto': error.messages})

    def save(self, *args, **kwargs):
        self.nombre = en_mayusculas(self.nombre)
        self.nombre_busqueda = normalizar(self.nombre)
        self._procesar_foto_nueva()

        anterior = Producto.objects.filter(pk=self.pk).values_list('foto', flat=True).first() if self.pk else ''
        self.foto_anterior = anterior or ''
        if self.foto and not self.foto._committed:
            self.foto_version += 1
            self.foto_peso = self.foto.size
        elif not self.foto:
            self.foto_peso = 0
        super().save(*args, **kwargs)
        if anterior and anterior != self.foto.name:
            borrar_foto(self.foto.storage, anterior)


def borrar_foto(almacen, nombre):
    """Borra la foto cuando el cambio ya quedó guardado en la base de datos."""
    def borrar():
        try:
            almacen.delete(nombre)
        except Exception:  # si R2 falla, sobra un archivo, pero el producto queda bien
            log.exception('No se pudo borrar la foto %s', nombre)
    transaction.on_commit(borrar)


@receiver(post_delete)
def borrar_foto_al_eliminar(sender, instance, **kwargs):
    if sender in (Producto, Sugerencia) and instance.foto:
        borrar_foto(instance.foto.storage, instance.foto.name)


class Abreviatura(models.Model):
    """Para la carga masiva: CORONA-PN.png se guarda como CORONA PEQUEÑA."""
    corta = models.CharField('abreviatura', max_length=20, unique=True, help_text='Como la escribes en el nombre del archivo. Ej.: PN')
    completa = models.CharField('palabra completa', max_length=60, help_text='Ej.: PEQUEÑA')

    class Meta:
        ordering = ['corta']
        verbose_name = 'abreviatura'
        verbose_name_plural = 'abreviaturas'

    def __str__(self):
        return f'{self.corta} = {self.completa}'

    def clean(self):
        self.corta = en_mayusculas(self.corta)
        self.completa = en_mayusculas(self.completa)


class ClaveAPI(models.Model):
    """Permiso de un sistema para consultar el catálogo. La clave no se guarda, solo su huella (SHA-256)."""
    sistema = models.CharField('sistema', max_length=80, unique=True, help_text='Quién la usa. Ej.: Bar Cloud')
    inicio = models.CharField('clave', max_length=12, editable=False, help_text='Las primeras letras, para reconocerla.')
    huella = models.CharField(max_length=64, unique=True, editable=False)
    activa = models.BooleanField('activa', default=True)
    categorias = models.ManyToManyField(Categoria, blank=True, related_name='claves', verbose_name='categorías permitidas',
                                        help_text='Si marcas un grupo, como BEBIDAS, el sistema ve todas sus categorías.')
    creada = models.DateTimeField('creada', auto_now_add=True)

    class Meta:
        ordering = ['sistema']
        verbose_name = 'clave de API'
        verbose_name_plural = 'claves de API'

    def __str__(self):
        return self.sistema

    def permitidas(self):
        """Las categorías marcadas y las que están dentro de los grupos marcados."""
        marcadas = self.categorias.values('pk')
        return Categoria.objects.filter(
            models.Q(pk__in=marcadas) | models.Q(padre__in=marcadas), activa=True,
        ).exclude(padre__activa=False)

    @staticmethod
    def calcular_huella(clave):
        return hashlib.sha256(clave.encode()).hexdigest()

    def generar(self):
        """Pone una clave nueva y la devuelve. Es la única vez que se puede ver completa."""
        clave = 'cat_' + secrets.token_urlsafe(32)
        self.inicio = clave[:8]
        self.huella = self.calcular_huella(clave)
        return clave


def ruta_sugerencia(sugerencia, archivo):
    return f'sugerencias/{secrets.token_urlsafe(16)}.webp'


class Sugerencia(models.Model):
    """Foto que un negocio subió en su sistema. Al agregarla al catálogo o descartarla, se borra de aquí."""
    clave = models.ForeignKey(ClaveAPI, on_delete=models.CASCADE, related_name='sugerencias', verbose_name='sistema')
    negocio = models.CharField('negocio', max_length=100, blank=True)
    nombre = models.CharField('nombre', max_length=120)
    categoria = models.ForeignKey(Categoria, on_delete=models.SET_NULL, null=True, verbose_name='categoría')
    foto = models.ImageField('foto', upload_to=ruta_sugerencia, max_length=150)
    creada = models.DateTimeField('recibida', auto_now_add=True)

    class Meta:
        ordering = ['-creada']
        constraints = [models.UniqueConstraint(fields=['clave', 'negocio', 'nombre'], name='sugerencia_unica')]
        verbose_name = 'foto por revisar'
        verbose_name_plural = 'fotos por revisar'

    def __str__(self):
        return self.nombre

    def agregar_al_catalogo(self):
        with self.foto.open() as archivo:
            foto = FotoProcesada(archivo.read(), name='foto.webp')
        producto = Producto.objects.create(nombre=self.nombre, categoria=self.categoria, foto=foto)
        self.delete()
        return producto
