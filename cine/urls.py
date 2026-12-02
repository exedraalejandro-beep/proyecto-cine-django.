from django.contrib import admin
from django.urls import path
from django.conf import settings
from django.conf.urls.static import static
from peliculas.views import (
    cartelera,
    login_cliente,
    registro_cliente,
    logout_cliente,
    comprar_boletos,
    taquilla,
    mis_boletos,
    cambiar_asiento_boleto,
    cancelar_boleto,
)

urlpatterns = [
    path('', cartelera, name='cartelera'),
    path('login/', login_cliente, name='login_cliente'),
    path('registro/', registro_cliente, name='registro_cliente'),
    path('logout/', logout_cliente, name='logout_cliente'),
    path('pelicula/<int:pelicula_id>/', comprar_boletos, name='comprar_boletos'),
    path('mis-boletos/', mis_boletos, name='mis_boletos'),
    path('mis-boletos/<int:boleto_id>/cambiar-asiento/', cambiar_asiento_boleto, name='cambiar_asiento_boleto'),
    path('mis-boletos/<int:boleto_id>/cancelar/', cancelar_boleto, name='cancelar_boleto'),
    path('taquilla/', taquilla, name='taquilla'),
    path('admin/', admin.site.urls),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)