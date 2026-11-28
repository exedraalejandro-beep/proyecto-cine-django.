from django.contrib import admin
from .models import Asiento, Boleto, Cliente, Gerente, Horarios, Mantenimiento, Peliculas, Salas, Soporte, Taquillero

for m in [Asiento, Boleto, Cliente, Gerente, Horarios, Mantenimiento, Peliculas, Salas, Soporte, Taquillero]: admin.site.register(m)
