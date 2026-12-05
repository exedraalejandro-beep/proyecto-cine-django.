from datetime import datetime, time, timedelta
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.utils import timezone
from decimal import Decimal
from django.db import models
from django.utils import timezone

class Asiento(models.Model):
    numero = models.PositiveIntegerField()
    id_sala = models.ForeignKey('Salas', models.CASCADE, db_column='id_sala')

    class Meta:
        managed = False
        db_table = 'asiento'

    class Meta:
        managed = False
        db_table = 'asiento'


class AuthGroup(models.Model):
    name = models.CharField(unique=True, max_length=150)

    class Meta:
        managed = False
        db_table = 'auth_group'


class AuthGroupPermissions(models.Model):
    id = models.BigAutoField(primary_key=True)
    group = models.ForeignKey(AuthGroup, models.DO_NOTHING)
    permission = models.ForeignKey('AuthPermission', models.DO_NOTHING)

    class Meta:
        managed = False
        db_table = 'auth_group_permissions'
        unique_together = (('group', 'permission'),)


class AuthPermission(models.Model):
    name = models.CharField(max_length=255)
    content_type = models.ForeignKey('DjangoContentType', models.DO_NOTHING)
    codename = models.CharField(max_length=100)

    class Meta:
        managed = False
        db_table = 'auth_permission'
        unique_together = (('content_type', 'codename'),)


class AuthUser(models.Model):
    password = models.CharField(max_length=128)
    last_login = models.DateTimeField(blank=True, null=True)
    is_superuser = models.IntegerField()
    username = models.CharField(unique=True, max_length=150)
    first_name = models.CharField(max_length=150)
    last_name = models.CharField(max_length=150)
    email = models.CharField(max_length=254)
    is_staff = models.IntegerField()
    is_active = models.IntegerField()
    date_joined = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'auth_user'


class AuthUserGroups(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(AuthUser, models.DO_NOTHING)
    group = models.ForeignKey(AuthGroup, models.DO_NOTHING)

    class Meta:
        managed = False
        db_table = 'auth_user_groups'
        unique_together = (('user', 'group'),)


class AuthUserUserPermissions(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(AuthUser, models.DO_NOTHING)
    permission = models.ForeignKey(AuthPermission, models.DO_NOTHING)

    class Meta:
        managed = False
        db_table = 'auth_user_user_permissions'
        unique_together = (('user', 'permission'),)


class Boleto(models.Model):
    precio = models.DecimalField(max_digits=6, decimal_places=2)
    fecha_funcion = models.DateTimeField()
    id_cliente = models.ForeignKey('Cliente', models.CASCADE, db_column='id_cliente')
    id_pelicula = models.ForeignKey('Peliculas', models.CASCADE, db_column='id_pelicula')
    id_asiento = models.ForeignKey(Asiento, models.CASCADE, db_column='id_asiento')

    class Meta:
        managed = False
        db_table = 'boleto'
        db_table_comment = 'aqui se describen los datos generales que contendrá el boleto'

    class Meta:
        managed = False
        db_table = 'boleto'
        db_table_comment = 'aqui se describen los datos generales que contendrá el boleto'


class Cliente(models.Model):
    nombre = models.CharField(max_length=150)
    correo = models.CharField(max_length=150)
    contraseña = models.CharField(max_length=250)

    class Meta:
        managed = False
        db_table = 'cliente'
        db_table_comment = 'en este apartado se colocarán los datos del cliente de manera general, hasta los de inicio de sesión'


class DjangoAdminLog(models.Model):
    action_time = models.DateTimeField()
    object_id = models.TextField(blank=True, null=True)
    object_repr = models.CharField(max_length=200)
    action_flag = models.PositiveSmallIntegerField()
    change_message = models.TextField()
    content_type = models.ForeignKey('DjangoContentType', models.DO_NOTHING, blank=True, null=True)
    user = models.ForeignKey(AuthUser, models.DO_NOTHING)

    class Meta:
        managed = False
        db_table = 'django_admin_log'


class DjangoContentType(models.Model):
    app_label = models.CharField(max_length=100)
    model = models.CharField(max_length=100)

    class Meta:
        managed = False
        db_table = 'django_content_type'
        unique_together = (('app_label', 'model'),)


class DjangoMigrations(models.Model):
    id = models.BigAutoField(primary_key=True)
    app = models.CharField(max_length=255)
    name = models.CharField(max_length=255)
    applied = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'django_migrations'


class DjangoSession(models.Model):
    session_key = models.CharField(primary_key=True, max_length=40)
    session_data = models.TextField()
    expire_date = models.DateTimeField()

    class Meta:
        managed = False
        db_table = 'django_session'


class Gerente(models.Model):
    nombre = models.CharField(max_length=150)
    correo = models.CharField(max_length=150)
    contrasena = models.CharField(max_length=255)

    class Meta:
        managed = False
        db_table = 'gerente'
        db_table_comment = 'en este apartado se coloca los datos generales de los gerentes y su credenciales de inicio de sesión'


class Horarios(models.Model):
    id_pelicula = models.ForeignKey('Peliculas', models.CASCADE, db_column='id_pelicula')
    id_sala = models.ForeignKey('Salas', models.CASCADE, db_column='id_sala')
    fecha = models.DateField()
    hora_inicio = models.TimeField()

    def __str__(self):
        return f'{self.id_pelicula} - {self.id_sala} ({self.fecha} {self.hora_inicio})'

    def clean(self):
        super().clean()
        if not (self.id_pelicula and self.id_sala and self.fecha and self.hora_inicio):
            return
        df = next((f.name for f in self.id_pelicula._meta.fields if 'duracion' in f.name), None)
        dur = getattr(self.id_pelicula, df, 120) or 120
        ini = datetime.combine(self.fecha, self.hora_inicio)
        fin = ini + timedelta(minutes=dur)
        for h in Horarios.objects.filter(id_sala=self.id_sala, fecha=self.fecha).exclude(pk=self.pk):
            d2 = getattr(h.id_pelicula, df, 120) or 120
            i2 = datetime.combine(h.fecha, h.hora_inicio)
            f2 = i2 + timedelta(minutes=d2)
            if ini < f2 and fin > i2:
                raise ValidationError(
                    f'La {self.id_sala} ya está ocupada por {h.id_pelicula} de {str(i2.time())[:5]} a {str(f2.time())[:5]}.'
                )

    class Meta:
        managed = False
        db_table = 'horarios'
        verbose_name_plural = 'Horarios'


class Mantenimiento(models.Model):
    nombre = models.CharField(max_length=150)
    correo = models.CharField(max_length=150)
    contrasena = models.CharField(max_length=255)

    class Meta:
        managed = False
        db_table = 'mantenimiento'
        db_table_comment = 'en este apartado se coloca los datos generales de los gerentes y su credenciales de inicio de sesión'


class Peliculas(models.Model):
    titulo = models.CharField(max_length=150)
    duracion_minutos = models.PositiveIntegerField()
    clasificacion = models.CharField(
        max_length=2,
        db_comment="'AA','A','B','C','D'",
        choices=[('AA', 'AA'), ('A', 'A'), ('B', 'B'), ('C', 'C'), ('D', 'D')]
    )
    imagen = models.ImageField(upload_to='peliculas/')

    def __str__(self):
        return self.titulo

    class Meta:
        managed = False
        db_table = 'peliculas'
        verbose_name_plural = 'Películas'
        db_table_comment = 'aqui se agregan las caracteristicas de la pelicula'


class Salas(models.Model):
    numero_sala = models.PositiveIntegerField()
    capacidad = models.PositiveIntegerField(
        validators=[MinValueValidator(50), MaxValueValidator(120)],
        help_text="Ingresa una capacidad mínima de 50 y máxima de 120 asientos."
    )

    def clean(self):
        super().clean()
        if self.capacidad is not None and (self.capacidad < 50 or self.capacidad > 120):
            raise ValidationError({
                'capacidad': 'La capacidad de la sala debe ser mínimo de 50 y máximo de 120 asientos.'
            })

    def __str__(self):
        return f"Sala {self.numero_sala} ({self.capacidad} asientos)"

    class Meta:
        managed = False
        db_table = 'salas'


class Soporte(models.Model):
    nombre = models.CharField(max_length=150)
    correo = models.CharField(max_length=150)
    contrasena = models.CharField(max_length=255)

    class Meta:
        managed = False
        db_table = 'soporte'
        db_table_comment = 'en este apartado se coloca los datos generales del presonal de soporte y su credenciales de inicio de sesión'


class Taquillero(models.Model):
    nombre = models.CharField(max_length=150)
    correo = models.CharField(max_length=150)
    contrasena = models.CharField(max_length=255)
    numero_taquilla = models.PositiveIntegerField()

    class Meta:
        managed = False
        db_table = 'taquillero'
        db_table_comment = 'en este apartado se coloca los datos generales de los taquilleros y su credenciales de inicio de sesión'

def inicializar_salas_y_asientos():
    """Crea las salas y sus asientos UNA SOLA VEZ si aún no existen en la base de datos."""
    if not Salas.objects.exists():
        salas_config = [
            {'numero_sala': 1, 'capacidad': 60},
            {'numero_sala': 2, 'capacidad': 80},
            {'numero_sala': 3, 'capacidad': 100},
        ]
        for cfg in salas_config:
            Salas.objects.create(
                numero_sala=cfg['numero_sala'],
                capacidad=cfg['capacidad'],
            )

    for sala in Salas.objects.all():
        if not Asiento.objects.filter(id_sala=sala).exists():
            Asiento.objects.bulk_create([
                Asiento(numero=i, id_sala=sala) for i in range(1, sala.capacidad + 1)
            ])


def generar_horarios_automaticos(pelicula=None, dias=5, funciones_por_dia=3):
    """Genera fechas y horarios sin empalmar salas, fechas ni horarios."""
    inicializar_salas_y_asientos()

    salas_base = list(Salas.objects.all().order_by('numero_sala'))
    if not salas_base:
        return 0

    peliculas_objetivo = (
        [pelicula] if pelicula is not None else list(Peliculas.objects.all().order_by('id'))
    )
    if not peliculas_objetivo:
        return 0

    hoy = timezone.localdate()
    creados = 0

    for peli in peliculas_objetivo:
        duracion_peli = peli.duracion_minutos or 120
        bloque_minutos = duracion_peli + 30  # duración + 30 min de limpieza

        for offset in range(dias):
            fecha_obj = hoy + timedelta(days=offset)

            funciones_peli_dia = list(
                Horarios.objects.filter(id_pelicula=peli, fecha=fecha_obj).order_by('hora_inicio')
            )
            if len(funciones_peli_dia) >= funciones_por_dia:
                continue

            minuto_inicio = 11 * 60       # Desde las 11:00
            limite_cierre = 22 * 60 + 30  # Hasta las 22:30

            while len(funciones_peli_dia) < funciones_por_dia and minuto_inicio <= limite_cierre:
                minuto_fin = minuto_inicio + bloque_minutos

                empalme_pelicula = False
                for h_peli in funciones_peli_dia:
                    ini_p = h_peli.hora_inicio.hour * 60 + h_peli.hora_inicio.minute
                    fin_p = ini_p + bloque_minutos
                    if minuto_inicio < fin_p and ini_p < minuto_fin:
                        empalme_pelicula = True
                        break

                if empalme_pelicula:
                    minuto_inicio += 15
                    continue

                salas_ordenadas = sorted(
                    salas_base,
                    key=lambda s: Horarios.objects.filter(id_sala=s, fecha=fecha_obj).count()
                )

                sala_disponible = None
                for sala in salas_ordenadas:
                    funciones_sala = Horarios.objects.filter(
                        id_sala=sala,
                        fecha=fecha_obj
                    ).select_related('id_pelicula')

                    empalme_sala = False
                    for h_sala in funciones_sala:
                        ini_s = h_sala.hora_inicio.hour * 60 + h_sala.hora_inicio.minute
                        fin_s = ini_s + (h_sala.id_pelicula.duracion_minutos or 120) + 30
                        if minuto_inicio < fin_s and ini_s < minuto_fin:
                            empalme_sala = True
                            break

                    if not empalme_sala:
                        sala_disponible = sala
                        break

                if sala_disponible is not None:
                    hora_obj = time(minuto_inicio // 60, minuto_inicio % 60)
                    nuevo_horario = Horarios.objects.create(
                        id_pelicula=peli,
                        id_sala=sala_disponible,
                        fecha=fecha_obj,
                        hora_inicio=hora_obj,
                    )
                    funciones_peli_dia.append(nuevo_horario)
                    creados += 1
                    minuto_inicio = minuto_fin
                else:
                    minuto_inicio += 15

    return creados


@receiver(post_save, sender=Salas)
def crear_asientos_al_guardar_sala(sender, instance, created, **kwargs):
    if created and not Asiento.objects.filter(id_sala=instance).exists():
        Asiento.objects.bulk_create([
            Asiento(numero=i, id_sala=instance) for i in range(1, instance.capacidad + 1)
        ])


@receiver(post_save, sender=Peliculas)
def crear_horarios_al_guardar_pelicula(sender, instance, created, **kwargs):
    if created:
        generar_horarios_automaticos(pelicula=instance, dias=5, funciones_por_dia=3)

from decimal import Decimal
from django.utils import timezone


class VentaTaquilla(models.Model):
    taquillero = models.ForeignKey(Taquillero, on_delete=models.PROTECT, related_name='ventas', db_constraint=False)
    numero_taquilla = models.IntegerField(verbose_name='N?mero de taquilla')
    pelicula = models.ForeignKey(Peliculas, on_delete=models.PROTECT, related_name='ventas_taquilla', db_constraint=False)
    fecha_venta = models.DateField(default=timezone.localdate, db_index=True, verbose_name='Fecha de venta')
    hora_venta = models.DateTimeField(auto_now_add=True, verbose_name='Hora de registro')
    fecha_funcion = models.DateTimeField(verbose_name='Fecha y hora de funci?n')
    sala_numero = models.IntegerField(verbose_name='Sala')
    cantidad_boletos = models.IntegerField(verbose_name='Boletos vendidos')
    asientos_detalle = models.TextField(verbose_name='Asientos')
    folios_detalle = models.TextField(verbose_name='Folios')
    metodo_pago = models.CharField(max_length=30, verbose_name='M?todo de pago')
    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    iva = models.DecimalField(max_digits=10, decimal_places=2)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    referencia = models.CharField(max_length=60, unique=True)

    class Meta:
        ordering = ['-hora_venta']
        verbose_name = 'Venta en taquilla'
        verbose_name_plural = 'Ventas individuales en taquilla'

    def __str__(self):
        return f"{self.referencia} - Taquilla {self.numero_taquilla} (${self.total})"


class ReporteDiarioTaquilla(models.Model):
    fecha = models.DateField(db_index=True, verbose_name='Fecha del reporte')
    taquillero = models.ForeignKey(Taquillero, on_delete=models.PROTECT, related_name='reportes_diarios', db_constraint=False)
    numero_taquilla = models.IntegerField(verbose_name='Taquilla / Caja')
    total_operaciones = models.IntegerField(default=0, verbose_name='Ventas realizadas')
    total_boletos = models.IntegerField(default=0, verbose_name='Boletos vendidos')
    ingresos_efectivo = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), verbose_name='Efectivo')
    ingresos_tarjeta = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), verbose_name='Tarjeta')
    subtotal = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    iva = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'))
    total_recaudado = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal('0.00'), verbose_name='Total del d?a')
    cerrado_por_taquillero = models.BooleanField(default=False, verbose_name='Corte generado')
    fecha_cierre = models.DateTimeField(null=True, blank=True, verbose_name='Hora de corte')
    ultima_actualizacion = models.DateTimeField(auto_now=True, verbose_name='?ltima actualizaci?n')

    class Meta:
        unique_together = ('fecha', 'taquillero')
        ordering = ['-fecha', 'numero_taquilla']
        verbose_name = 'Reporte diario de taquilla'
        verbose_name_plural = 'Reportes diarios de taquilla'

    def __str__(self):
        return f"Reporte {self.fecha} - Caja {self.numero_taquilla} ({self.taquillero.nombre})"


def actualizar_reporte_diario_taquilla(fecha_obj, taquillero_obj, marcar_cerrado=False):
    ventas = VentaTaquilla.objects.filter(
        fecha_venta=fecha_obj,
        taquillero=taquillero_obj,
    )
    total_operaciones = ventas.count()
    total_boletos = sum(v.cantidad_boletos for v in ventas)
    ingresos_efectivo = sum((v.total for v in ventas if v.metodo_pago == 'Efectivo'), Decimal('0.00'))
    ingresos_tarjeta = sum((v.total for v in ventas if v.metodo_pago != 'Efectivo'), Decimal('0.00'))
    subtotal = sum((v.subtotal for v in ventas), Decimal('0.00'))
    iva = sum((v.iva for v in ventas), Decimal('0.00'))
    total_recaudado = sum((v.total for v in ventas), Decimal('0.00'))

    defaults = {
        'numero_taquilla': taquillero_obj.numero_taquilla,
        'total_operaciones': total_operaciones,
        'total_boletos': total_boletos,
        'ingresos_efectivo': ingresos_efectivo.quantize(Decimal('0.01')),
        'ingresos_tarjeta': ingresos_tarjeta.quantize(Decimal('0.01')),
        'subtotal': subtotal.quantize(Decimal('0.01')),
        'iva': iva.quantize(Decimal('0.01')),
        'total_recaudado': total_recaudado.quantize(Decimal('0.01')),
    }
    if marcar_cerrado:
        defaults['cerrado_por_taquillero'] = True
        defaults['fecha_cierre'] = timezone.now()

    reporte, _ = ReporteDiarioTaquilla.objects.update_or_create(
        fecha=fecha_obj,
        taquillero=taquillero_obj,
        defaults=defaults,
    )
    return reporte
