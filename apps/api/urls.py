from django.urls import path

from . import alojamiento, views

urlpatterns = [
    path('categorias/', views.ListaCategorias.as_view(), name='api-categorias'),
    path('productos/', views.ListaProductos.as_view(), name='api-productos'),
    path('productos/<str:codigo>/', views.DetalleProducto.as_view(), name='api-producto'),
    path('sugerencias/', views.NuevaSugerencia.as_view(), name='api-sugerencias'),
    path('alojamiento/proyectos/', alojamiento.Proyectos.as_view(), name='api-alojamiento-proyectos'),
    path('alojamiento/archivos/', alojamiento.Archivos.as_view(), name='api-alojamiento-archivos'),
    path('alojamiento/archivos/<int:pk>/', alojamiento.DetalleArchivo.as_view(), name='api-alojamiento-archivo'),
]
