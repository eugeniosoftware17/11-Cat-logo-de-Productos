from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from django.views.generic import RedirectView

urlpatterns = [
    path('', RedirectView.as_view(pattern_name='admin:index')),
    # El panel abre directo en los productos
    path('admin/', RedirectView.as_view(pattern_name='admin:catalogo_producto_changelist')),
    path('admin/', admin.site.urls),
    path('api/', include('apps.api.urls')),
]

# Solo en tu PC y sin R2: las fotos salen de media/
if settings.DEBUG and not settings.USA_R2:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
