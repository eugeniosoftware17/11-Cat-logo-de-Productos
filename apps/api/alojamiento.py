"""API del alojamiento: cada sistema solo ve y sube archivos de los proyectos que tiene permitidos."""
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.alojamiento.archivos import NIVELES_CALIDAD, guardar, obtener_carpeta
from apps.alojamiento.models import Archivo

from .seguridad import AutenticacionAlojamiento, TieneClaveAlojamiento
from .views import Paginas


def proyecto_permitido(request, slug):
    proyecto = request.auth.proyectos.filter(slug=slug).first()
    if not proyecto:
        raise NotFound('No existe ese proyecto o este sistema no tiene acceso.')
    return proyecto


class ArchivoSerializer(serializers.ModelSerializer):
    carpeta = serializers.SerializerMethodField()
    url = serializers.SerializerMethodField()

    class Meta:
        model = Archivo
        fields = ['id', 'nombre', 'carpeta', 'tipo', 'peso', 'peso_original', 'url', 'creado']

    def get_carpeta(self, archivo):
        return archivo.carpeta.ruta() if archivo.carpeta else ''

    def get_url(self, archivo):
        return self.context['request'].build_absolute_uri(archivo.url)


class ConClaveAlojamiento(APIView):
    authentication_classes = [AutenticacionAlojamiento]
    permission_classes = [TieneClaveAlojamiento]


class Proyectos(ConClaveAlojamiento):
    """GET: los proyectos permitidos, con su peso y el de cada carpeta."""
    def get(self, request):
        datos = []
        for proyecto in request.auth.proyectos.all():
            pesos = proyecto.pesos_por_carpeta()
            carpetas = [{'ruta': c.ruta(), 'peso': pesos[c.pk][0], 'archivos': pesos[c.pk][1]}
                        for c in proyecto.carpetas.select_related('padre__padre__padre')]
            datos.append({'nombre': proyecto.nombre, 'slug': proyecto.slug, 'peso': pesos[None][0], 'archivos': pesos[None][1],
                          'carpetas': sorted(carpetas, key=lambda c: c['ruta'].lower())})
        return Response(datos)


class Archivos(ConClaveAlojamiento):
    """GET ?proyecto=slug&carpeta=Fotos/2026: lista. POST multipart (proyecto, carpeta, archivo; calidad opcional): sube."""
    parser_classes = [MultiPartParser]

    def get(self, request):
        proyecto = proyecto_permitido(request, request.query_params.get('proyecto', ''))
        archivos = Archivo.objects.filter(proyecto=proyecto).select_related('carpeta__padre')
        if 'carpeta' in request.query_params:
            try:
                carpeta = obtener_carpeta(proyecto, request.query_params['carpeta'])
            except ValidationError as error:
                raise NotFound(error.messages[0])
            archivos = archivos.filter(carpeta=carpeta)
        paginas = Paginas()
        pagina = paginas.paginate_queryset(archivos, request, view=self)
        return paginas.get_paginated_response(ArchivoSerializer(pagina, many=True, context={'request': request}).data)

    def post(self, request):
        proyecto = proyecto_permitido(request, request.data.get('proyecto', ''))
        subido = request.FILES.get('archivo')
        if not subido:
            return Response({'detail': 'Falta el archivo (campo "archivo").'}, status=400)
        calidad = request.data.get('calidad') or 'normal'
        if calidad not in NIVELES_CALIDAD:
            return Response({'detail': f'Calidad no válida. Usa: {", ".join(NIVELES_CALIDAD)}.'}, status=400)
        try:
            carpeta = obtener_carpeta(proyecto, request.data.get('carpeta', ''), crear=True)
        except ValidationError as error:
            return Response({'detail': ' '.join(error.messages)}, status=400)
        resultado = guardar(proyecto, carpeta, subido, clave=request.auth, calidad=calidad)
        if not resultado['ok']:
            return Response({'detail': resultado['mensaje']}, status=400)
        archivo = Archivo.objects.select_related('carpeta').get(pk=resultado['id'])
        datos = ArchivoSerializer(archivo, context={'request': request}).data
        return Response(datos | {'estado': resultado['mensaje'].lower()}, status=200 if resultado['mensaje'] == 'Reemplazado' else 201)


class DetalleArchivo(ConClaveAlojamiento):
    """GET: un archivo. DELETE: lo borra de aquí y de R2."""
    def obtener(self, request, pk):
        return get_object_or_404(Archivo.objects.select_related('carpeta'), pk=pk, proyecto__in=request.auth.proyectos.all())

    def get(self, request, pk):
        return Response(ArchivoSerializer(self.obtener(request, pk), context={'request': request}).data)

    def delete(self, request, pk):
        self.obtener(request, pk).delete()
        return Response(status=204)
