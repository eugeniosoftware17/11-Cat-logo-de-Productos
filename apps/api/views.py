import base64

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db.models import Q
from rest_framework import generics, serializers
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalogo.imagenes import procesar_imagen
from apps.catalogo.models import Categoria, Producto, Sugerencia
from apps.catalogo.textos import en_mayusculas, normalizar


class CategoriaSerializer(serializers.ModelSerializer):
    grupo = serializers.CharField(source='padre.slug', default=None)

    class Meta:
        model = Categoria
        fields = ['nombre', 'slug', 'grupo']


class ProductoSerializer(serializers.ModelSerializer):
    categoria = serializers.CharField(source='categoria.slug')
    grupo = serializers.CharField(source='categoria.padre.slug', default=None)
    foto_url = serializers.SerializerMethodField()

    class Meta:
        model = Producto
        fields = ['codigo', 'nombre', 'categoria', 'grupo', 'marca', 'modelo', 'foto_url']

    def get_foto_url(self, producto):
        # Con R2 ya es una dirección completa; build_absolute_uri solo completa la de media/
        url = producto.foto_url
        return self.context['request'].build_absolute_uri(url) if url else None


class Paginas(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'por_pagina'
    max_page_size = 200


class ListaCategorias(generics.ListAPIView):
    serializer_class = CategoriaSerializer

    def get_queryset(self):
        return self.request.auth.permitidas()


class ProductosPermitidos:
    """Todo lo que se consulta sale de aquí: solo las categorías de la clave."""
    serializer_class = ProductoSerializer

    def get_queryset(self):
        return Producto.objects.filter(activo=True, categoria__in=self.request.auth.permitidas()).select_related('categoria__padre')


class ListaProductos(ProductosPermitidos, generics.ListAPIView):
    pagination_class = Paginas

    def get_queryset(self):
        productos = super().get_queryset()
        if categoria := self.request.query_params.get('categoria'):
            productos = productos.filter(Q(categoria__slug=categoria) | Q(categoria__padre__slug=categoria))
        for palabra in normalizar(self.request.query_params.get('buscar', '')).split()[:8]:
            productos = productos.filter(nombre_busqueda__contains=palabra)
        return productos


class DetalleProducto(ProductosPermitidos, generics.RetrieveAPIView):
    lookup_field = 'codigo'


class SugerenciaSerializer(serializers.Serializer):
    nombre = serializers.CharField(max_length=120)
    negocio = serializers.CharField(max_length=100, required=False, allow_blank=True, default='')
    categoria = serializers.CharField(max_length=70, required=False, allow_blank=True, default='')
    foto = serializers.CharField(max_length=2_000_000, help_text='La imagen en base64.')

    def validate_foto(self, texto):
        try:
            return procesar_imagen(ContentFile(base64.b64decode(texto, validate=True)))
        except ValueError:
            raise serializers.ValidationError('La foto no llegó en base64.')
        except ValidationError as error:
            raise serializers.ValidationError(error.messages)


class NuevaSugerencia(APIView):
    """Un negocio subió una foto propia: queda en el panel para revisarla. No cambia el catálogo."""
    MAXIMO_POR_REVISAR = 500

    def post(self, request):
        datos = SugerenciaSerializer(data=request.data)
        datos.is_valid(raise_exception=True)
        datos = datos.validated_data
        nombre = en_mayusculas(datos['nombre'])
        if Producto.objects.filter(nombre_busqueda=normalizar(nombre)).exists():
            return Response({'estado': 'ya está en el catálogo'})
        if request.auth.sugerencias.count() >= self.MAXIMO_POR_REVISAR:
            return Response({'detail': 'Hay demasiadas fotos por revisar.'}, status=429)
        Sugerencia.objects.filter(clave=request.auth, negocio=datos['negocio'], nombre=nombre).delete()
        Sugerencia.objects.create(
            clave=request.auth, negocio=datos['negocio'], nombre=nombre, foto=datos['foto'],
            categoria=Categoria.objects.filter(slug=datos['categoria']).first())
        return Response({'estado': 'recibida'}, status=201)
