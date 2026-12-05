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
    mis_boletos,
    cambiar_asiento_boleto,
    cancelar_boleto,
    taquilla,
    login_taquilla,
    logout_taquilla,
    reporte_diario_taquilla,
    reporte_admin_taquillas,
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
    path('taquilla/login/', login_taquilla, name='login_taquilla'),
    path('taquilla/logout/', logout_taquilla, name='logout_taquilla'),
    path('taquilla/reporte-diario/', reporte_diario_taquilla, name='reporte_diario_taquilla'),
    path('reporte-taquillas-admin/', reporte_admin_taquillas, name='reporte_admin_taquillas'),
    path('admin/', admin.site.urls),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)