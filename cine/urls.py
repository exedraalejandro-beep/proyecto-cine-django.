from django.contrib import admin
from django.urls import path
from django.conf import settings
from django.conf.urls.static import static
from peliculas.views import (
    cartelera,
    comprar_boletos,
    taquilla,
    login_cliente,
    registro_cliente,
    logout_cliente,
)

urlpatterns = [
    path('', cartelera, name='cartelera'),
    path('login/', login_cliente, name='login_cliente'),
    path('registro/', registro_cliente, name='registro_cliente'),
    path('logout/', logout_cliente, name='logout_cliente'),
    path('pelicula/<int:pelicula_id>/', comprar_boletos, name='comprar_boletos'),
    path('taquilla/', taquilla, name='taquilla'),
    path('admin/', admin.site.urls),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)