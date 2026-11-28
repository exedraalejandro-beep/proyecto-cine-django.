from datetime import time, timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone
from peliculas.models import Peliculas, Salas, Horarios, Asiento


class Command(BaseCommand):
    help = "Genera salas y asientos una sola vez, y crea fechas y horarios para las películas existentes."

    def handle(self, *args, **kwargs):
        peliculas = list(Peliculas.objects.all())
        if not peliculas:
            self.stdout.write(
                self.style.WARNING("No hay películas registradas. Agrega al menos una en /admin/ antes de ejecutar este comando.")
            )
            return

        # 1. Generar salas y asientos UNA SOLA VEZ (solo si la tabla salas está vacía)
        if not Salas.objects.exists():
            salas_config = [
                {'numero_sala': 1, 'capacidad': 50},
                {'numero_sala': 2, 'capacidad': 80},
                {'numero_sala': 3, 'capacidad': 100},
            ]
            for cfg in salas_config:
                sala = Salas.objects.create(
                    numero_sala=cfg['numero_sala'],
                    capacidad=cfg['capacidad'],
                )
                Asiento.objects.bulk_create([
                    Asiento(numero=i, id_sala=sala) for i in range(1, sala.capacidad + 1)
                ])
                self.stdout.write(f"  + Sala {sala.numero_sala} creada con {sala.capacidad} asientos.")
        else:
            # Si las salas ya existen, asegura que tengan sus asientos generados una sola vez
            for sala in Salas.objects.all():
                if not Asiento.objects.filter(id_sala=sala).exists():
                    Asiento.objects.bulk_create([
                        Asiento(numero=i, id_sala=sala) for i in range(1, sala.capacidad + 1)
                    ])
                    self.stdout.write(f"  + Asientos generados para la Sala {sala.numero_sala} existente.")

        salas = list(Salas.objects.all().order_by('numero_sala'))

        # 2. Generar fechas (próximos 5 días) y horarios solo para las películas existentes
        hoy = timezone.localdate()
        dias_a_generar = 5
        horas_base = [time(13, 30), time(16, 15), time(19, 0), time(21, 45)]
        creados = 0

        for pelicula in peliculas:
            duracion_bloque = (pelicula.duracion_minutos or 120) + 30  # duración + 30 min de limpieza

            for offset in range(dias_a_generar):
                fecha_funcion = hoy + timedelta(days=offset)
                horas_existentes = set(
                    Horarios.objects.filter(
                        id_pelicula=pelicula,
                        fecha=fecha_funcion
                    ).values_list('hora_inicio', flat=True)
                )

                for hora_prop in horas_base:
                    if hora_prop in horas_existentes:
                        continue

                    inicio_nuevo = hora_prop.hour * 60 + hora_prop.minute
                    fin_nuevo = inicio_nuevo + duracion_bloque

                    sala_disponible = None
                    for sala in salas:
                        funciones_sala = Horarios.objects.filter(
                            id_sala=sala,
                            fecha=fecha_funcion
                        ).select_related('id_pelicula')

                        empalme = False
                        for f_ex in funciones_sala:
                            ini_ex = f_ex.hora_inicio.hour * 60 + f_ex.hora_inicio.minute
                            fin_ex = ini_ex + (f_ex.id_pelicula.duracion_minutos or 120) + 30
                            if inicio_nuevo < fin_ex and ini_ex < fin_nuevo:
                                empalme = True
                                break

                        if not empalme:
                            sala_disponible = sala
                            break

                    if sala_disponible:
                        Horarios.objects.create(
                            id_pelicula=pelicula,
                            id_sala=sala_disponible,
                            fecha=fecha_funcion,
                            hora_inicio=hora_prop,
                        )
                        creados += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Proceso terminado: {creados} horario(s) nuevo(s) generados para {len(peliculas)} película(s) existente(s)."
            )
        )