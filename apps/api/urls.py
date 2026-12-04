from django.urls import path

from . import views

urlpatterns = [
    path('categorias/', views.ListaCategorias.as_view(), name='api-categorias'),
    path('productos/', views.ListaProductos.as_view(), name='api-productos'),
    path('productos/<str:codigo>/', views.DetalleProducto.as_view(), name='api-producto'),
    path('sugerencias/', views.NuevaSugerencia.as_view(), name='api-sugerencias'),
]
