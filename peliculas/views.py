from datetime import datetime
from decimal import Decimal
from functools import wraps
from django.conf import settings
from django.contrib.auth.hashers import make_password, check_password
from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from .models import Peliculas, Horarios, Asiento, Boleto, Cliente, Taquillero


def _obtener_cliente_actual(request):
    cliente_id = request.session.get('cliente_id')
    if not cliente_id:
        return None
    return Cliente.objects.filter(pk=cliente_id).first()


def cliente_login_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        cliente = _obtener_cliente_actual(request)
        if not cliente:
            request.session.pop('cliente_id', None)
            return redirect('login_cliente')
        request.cliente_actual = cliente
        return view_func(request, *args, **kwargs)
    return _wrapped


def login_cliente(request):
    if _obtener_cliente_actual(request):
        return redirect('cartelera')

    mensaje_error = None
    correo = ''

    if request.method == 'POST':
        correo = request.POST.get('correo', '').strip()
        contraseña = request.POST.get('contraseña', '')

        cliente = Cliente.objects.filter(correo__iexact=correo).first()
        valido = False
        if cliente:
            if check_password(contraseña, cliente.contraseña):
                valido = True
            elif cliente.contraseña == contraseña:
                cliente.contraseña = make_password(contraseña)
                cliente.save(update_fields=['contraseña'])
                valido = True

        if valido:
            request.session['cliente_id'] = cliente.id
            return redirect('cartelera')
        mensaje_error = "Correo electrónico o contraseña incorrectos."

    return render(request, 'peliculas/login.html', {
        'mensaje_error': mensaje_error,
        'correo': correo,
    })


def registro_cliente(request):
    if _obtener_cliente_actual(request):
        return redirect('cartelera')

    mensaje_error = None
    nombre = ''
    correo = ''

    if request.method == 'POST':
        nombre = request.POST.get('nombre', '').strip()
        correo = request.POST.get('correo', '').strip().lower()
        contraseña = request.POST.get('contraseña', '')
        confirmar = request.POST.get('confirmar_contraseña', '')

        if not nombre or not correo or not contraseña:
            mensaje_error = "Completa todos los campos para crear tu cuenta."
        elif len(contraseña) < 4:
            mensaje_error = "La contraseña debe tener al menos 4 caracteres."
        elif contraseña != confirmar:
            mensaje_error = "Las contraseñas no coinciden."
        elif Cliente.objects.filter(correo__iexact=correo).exists():
            mensaje_error = "Este correo ya está registrado. Inicia sesión con tu cuenta."
        else:
            cliente = Cliente.objects.create(
                nombre=nombre,
                correo=correo,
                contraseña=make_password(contraseña)
            )
            request.session['cliente_id'] = cliente.id
            return redirect('cartelera')

    return render(request, 'peliculas/registro.html', {
        'mensaje_error': mensaje_error,
        'nombre': nombre,
        'correo': correo,
    })


def logout_cliente(request):
    request.session.pop('cliente_id', None)
    return redirect('login_cliente')


@cliente_login_required
def cartelera(request):
    q = request.GET.get('q', '').strip()
    peliculas = Peliculas.objects.prefetch_related('horarios_set__id_sala').all()
    if q:
        peliculas = peliculas.filter(titulo__icontains=q)
    return render(request, 'peliculas/cartelera.html', {
        'peliculas': peliculas,
        'q': q,
        'cliente': request.cliente_actual,
    })


def _fecha_funcion_aware(horario):
    dt = datetime.combine(horario.fecha, horario.hora_inicio)
    if settings.USE_TZ and timezone.is_naive(dt):
        return timezone.make_aware(dt)
    return dt


@cliente_login_required
def comprar_boletos(request, pelicula_id):
    cliente = request.cliente_actual
    pelicula = get_object_or_404(Peliculas, pk=pelicula_id)
    horarios = Horarios.objects.filter(id_pelicula=pelicula).select_related('id_sala').order_by('fecha', 'hora_inicio')

    horario_id = request.GET.get('horario_id') or request.POST.get('horario_id')
    horario_activo = horarios.filter(pk=horario_id).first() if horario_id else None
    if horario_activo is None:
        horario_activo = horarios.first()

    mensaje_error = None
    comprobante = None

    if request.method == 'POST' and horario_activo:
        asientos_ids = request.POST.getlist('asientos')
        precio_str = request.POST.get('precio_unitario', '80.00')
        metodo_pago = request.POST.get('metodo_pago', 'Tarjeta de crédito o débito')

        try:
            cantidad_solicitada = int(request.POST.get('cantidad_boletos', '0'))
        except ValueError:
            cantidad_solicitada = 0

        try:
            precio_unitario = Decimal(precio_str)
        except Exception:
            precio_unitario = Decimal('80.00')

        if cantidad_solicitada <= 0 or len(asientos_ids) != cantidad_solicitada:
            mensaje_error = f"Debes seleccionar exactamente {cantidad_solicitada} asiento(s) disponible(s) en el mapa."
        else:
            fecha_func = _fecha_funcion_aware(horario_activo)

            with transaction.atomic():
                ocupados_actuales = set(
                    Boleto.objects.filter(
                        id_pelicula=pelicula,
                        fecha_funcion=fecha_func,
                        id_asiento_id__in=asientos_ids
                    ).values_list('id_asiento_id', flat=True)
                )

                if ocupados_actuales:
                    mensaje_error = "Uno o más asientos que elegiste acaban de ser ocupados. Selecciona otros lugares disponibles."
                else:
                    asientos_objs = Asiento.objects.filter(
                        id_sala=horario_activo.id_sala,
                        id__in=asientos_ids
                    ).order_by('numero')

                    folios = []
                    numeros_vendidos = []
                    for a in asientos_objs:
                        boleto = Boleto.objects.create(
                            precio=precio_unitario,
                            fecha_funcion=fecha_func,
                            id_cliente=cliente,
                            id_pelicula=pelicula,
                            id_asiento=a
                        )
                        folios.append(str(boleto.id))
                        numeros_vendidos.append(str(a.numero))

                    total_pagado = precio_unitario * len(folios)
                    comprobante = {
                        'cliente': cliente.nombre,
                        'correo': cliente.correo,
                        'pelicula': pelicula.titulo,
                        'fecha': horario_activo.fecha,
                        'hora': horario_activo.hora_inicio,
                        'asientos': ', '.join(numeros_vendidos),
                        'cantidad': len(folios),
                        'metodo_pago': metodo_pago,
                        'total': f"{total_pagado:.2f}",
                        'folios': ', '.join(f"#{f}" for f in folios),
                    }

    filas_asientos = []
    disponibles_total = 0
    if horario_activo:
        sala = horario_activo.id_sala
        if Asiento.objects.filter(id_sala=sala).count() == 0:
            Asiento.objects.bulk_create([
                Asiento(numero=i, id_sala=sala) for i in range(1, sala.capacidad + 1)
            ])

        fecha_func = _fecha_funcion_aware(horario_activo)
        ocupados_ids = set(
            Boleto.objects.filter(
                id_pelicula=pelicula,
                fecha_funcion=fecha_func,
                id_asiento__id_sala=sala
            ).values_list('id_asiento_id', flat=True)
        )

        asientos_qs = Asiento.objects.filter(id_sala=sala).order_by('numero')
        disponibles_total = asientos_qs.count() - len(ocupados_ids)

        fila_actual = []
        for a in asientos_qs:
            fila_actual.append({
                'id': a.id,
                'numero': a.numero,
                'ocupado': a.id in ocupados_ids,
            })
            if len(fila_actual) == 10:
                filas_asientos.append(fila_actual)
                fila_actual = []
        if fila_actual:
            filas_asientos.append(fila_actual)

    return render(request, 'peliculas/comprar.html', {
        'cliente': cliente,
        'pelicula': pelicula,
        'horarios': horarios,
        'horario_activo': horario_activo,
        'filas_asientos': filas_asientos,
        'disponibles_total': disponibles_total,
        'mensaje_error': mensaje_error,
        'comprobante': comprobante,
    })


def taquilla(request):
    q = (request.GET.get('q') or request.POST.get('q') or '').strip()
    peliculas = Peliculas.objects.prefetch_related('horarios_set__id_sala').all()
    if q:
        peliculas = peliculas.filter(titulo__icontains=q)

    todos_horarios = Horarios.objects.select_related('id_pelicula', 'id_sala').order_by('fecha', 'hora_inicio')

    horario_id = request.GET.get('horario_id') or request.POST.get('horario_id')
    horario_activo = todos_horarios.filter(pk=horario_id).first() if horario_id else None
    if horario_activo is None:
        if q and peliculas.exists():
            horario_activo = todos_horarios.filter(id_pelicula__in=peliculas).first()
        if horario_activo is None:
            horario_activo = todos_horarios.first()

    mensaje_exito = None
    mensaje_error = None

    if request.method == 'POST' and horario_activo:
        asientos_ids = request.POST.getlist('asientos')
        precio_str = request.POST.get('precio_unitario', '80.00')
        metodo_pago = request.POST.get('metodo_pago', 'Efectivo')

        if not asientos_ids:
            mensaje_error = "Selecciona al menos un asiento antes de cobrar."
        else:
            try:
                precio_unitario = Decimal(precio_str)
            except Exception:
                precio_unitario = Decimal('80.00')

            fecha_func = _fecha_funcion_aware(horario_activo)
            cliente = Cliente.objects.first()
            if not cliente:
                cliente = Cliente.objects.create(
                    nombre='Público General',
                    correo='taquilla@cine.local',
                    contraseña=make_password('1234')
                )

            with transaction.atomic():
                ocupados_actuales = set(
                    Boleto.objects.filter(
                        id_pelicula=horario_activo.id_pelicula,
                        fecha_funcion=fecha_func,
                        id_asiento_id__in=asientos_ids
                    ).values_list('id_asiento_id', flat=True)
                )

                if ocupados_actuales:
                    mensaje_error = "Uno o más asientos seleccionados acaban de ser ocupados."
                else:
                    asientos_objs = Asiento.objects.filter(
                        id_sala=horario_activo.id_sala,
                        id__in=asientos_ids
                    ).order_by('numero')

                    folios = []
                    numeros_vendidos = []
                    for a in asientos_objs:
                        boleto = Boleto.objects.create(
                            precio=precio_unitario,
                            fecha_funcion=fecha_func,
                            id_cliente=cliente,
                            id_pelicula=horario_activo.id_pelicula,
                            id_asiento=a
                        )
                        folios.append(str(boleto.id))
                        numeros_vendidos.append(str(a.numero))

                    total_cobrado = precio_unitario * len(folios)
                    mensaje_exito = (
                        f"Venta registrada ({metodo_pago}) • Total: ${total_cobrado:.2f} MXN • "
                        f"Asientos: {', '.join(numeros_vendidos)} • Folios: #{', #'.join(folios)}"
                    )

    filas_asientos = []
    if horario_activo:
        sala = horario_activo.id_sala
        if Asiento.objects.filter(id_sala=sala).count() == 0:
            Asiento.objects.bulk_create([
                Asiento(numero=i, id_sala=sala) for i in range(1, sala.capacidad + 1)
            ])

        fecha_func = _fecha_funcion_aware(horario_activo)
        ocupados_ids = set(
            Boleto.objects.filter(
                id_pelicula=horario_activo.id_pelicula,
                fecha_funcion=fecha_func,
                id_asiento__id_sala=sala
            ).values_list('id_asiento_id', flat=True)
        )

        asientos_qs = Asiento.objects.filter(id_sala=sala).order_by('numero')
        fila_actual = []
        for a in asientos_qs:
            fila_actual.append({
                'id': a.id,
                'numero': a.numero,
                'ocupado': a.id in ocupados_ids,
            })
            if len(fila_actual) == 10:
                filas_asientos.append(fila_actual)
                fila_actual = []
        if fila_actual:
            filas_asientos.append(fila_actual)

    taquillero = Taquillero.objects.first()

    return render(request, 'peliculas/taquilla.html', {
        'peliculas': peliculas,
        'horario_activo': horario_activo,
        'filas_asientos': filas_asientos,
        'taquillero': taquillero,
        'mensaje_exito': mensaje_exito,
        'mensaje_error': mensaje_error,
        'q': q,
    })