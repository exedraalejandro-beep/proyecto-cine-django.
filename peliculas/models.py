from datetime import datetime, timedelta
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator, MaxValueValidator
# This is an auto-generated Django model module.
# You'll have to do the following manually to clean this up:
#   * Rearrange models' order
#   * Make sure each model has one field with primary_key=True
#   * Make sure each ForeignKey and OneToOneField has `on_delete` set to the desired behavior
#   * Remove `managed = False` lines if you wish to allow Django to create, modify, and delete the table
# Feel free to rename the models, but don't rename db_table values or field names.
from django.db import models


class Asiento(models.Model):
    numero = models.PositiveIntegerField()
    id_sala = models.ForeignKey('Salas', models.DB_CASCADE, db_column='id_sala')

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
    id_cliente = models.ForeignKey('Cliente', models.DB_CASCADE, db_column='id_cliente')
    id_pelicula = models.ForeignKey('Peliculas', models.DB_CASCADE, db_column='id_pelicula')
    id_asiento = models.ForeignKey(Asiento, models.DB_CASCADE, db_column='id_asiento')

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
    id_pelicula = models.ForeignKey('Peliculas', models.DO_NOTHING, db_column='id_pelicula')
    id_sala = models.ForeignKey('Salas', models.DO_NOTHING, db_column='id_sala')
    fecha = models.DateField()
    hora_inicio = models.TimeField()


    def __str__(self):
        return f'{self.id_pelicula} - {self.id_sala} ({self.fecha} {self.hora_inicio})'

    def clean(self):
        super().clean()
        if not (self.id_pelicula and self.id_sala and self.fecha and self.hora_inicio): return
        df = next((f.name for f in self.id_pelicula._meta.fields if 'duracion' in f.name), None)
        dur = getattr(self.id_pelicula, df, 120) or 120
        ini = datetime.combine(self.fecha, self.hora_inicio)
        fin = ini + timedelta(minutes=dur)
        for h in Horarios.objects.filter(id_sala=self.id_sala, fecha=self.fecha).exclude(pk=self.pk):
            d2 = getattr(h.id_pelicula, df, 120) or 120
            i2 = datetime.combine(h.fecha, h.hora_inicio)
            f2 = i2 + timedelta(minutes=d2)
            if ini < f2 and fin > i2:
                raise ValidationError(f'La {self.id_sala} ya está ocupada por {h.id_pelicula} de {str(i2.time())[:5]} a {str(f2.time())[:5]}.')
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
    clasificacion = models.CharField(max_length=2, db_comment="'AA','A','B','C','D'", choices=[('AA', 'AA'), ('A', 'A'), ('B', 'B'), ('C', 'C'), ('D', 'D')])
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
