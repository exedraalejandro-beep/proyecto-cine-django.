from datetime import datetime, date
from decimal import Decimal, ROUND_HALF_UP
from functools import wraps
from django.conf import settings
from django.contrib.auth.hashers import make_password, check_password
from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from .models import (
    Peliculas,
    Horarios,
    Asiento,
    Boleto,
    Cliente,
    Taquillero,
    generar_horarios_automaticos,
)

DIAS_SEMANA = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom']
MESES_CORTOS = ['Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun', 'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic']

TARIFAS_BOLETO = {
    Decimal('80.00'): 'Boleto Adulto',
    Decimal('65.00'): 'Boleto Niño / Estudiante',
    Decimal('110.00'): 'Boleto VIP',
}


def _formatear_fecha_es(fecha_obj):
    dia_sem = DIAS_SEMANA[fecha_obj.weekday()]
    mes = MESES_CORTOS[fecha_obj.month - 1]
    return f"{dia_sem} {fecha_obj.day:02d} {mes}"


def _generar_qr_rects(folio_id, sala_num, asiento_num):
    """Genera coordenadas (x, y) deterministas para dibujar un código QR SVG único por boleto."""
    rects = set()
    # Patrones de posición en las 3 esquinas (3x3)
    for ox, oy in [(1, 1), (7, 1), (1, 7)]:
        for dx in range(3):
            for dy in range(3):
                if dx in (0, 2) or dy in (0, 2) or (dx == 1 and dy == 1):
                    rects.add((ox + dx, oy + dy))

    # Módulos internos únicos según folio, sala y asiento
    semilla = (folio_id * 37) + (sala_num * 17) + (asiento_num * 13)
    for x in range(1, 10):
        for y in range(1, 10):
            en_esquina = (
                (x <= 4 and y <= 4)
                or (x >= 6 and y <= 4)
                or (x <= 4 and y >= 6)
            )
            if en_esquina:
                continue
            valor = (semilla + (x * 19) + (y * 23) + (x * y * 7)) % 5
            if valor in (0, 2):
                rects.add((x, y))

    return sorted(rects)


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
    hoy = timezone.localdate()
    for p in Peliculas.objects.all():
        if not Horarios.objects.filter(id_pelicula=p, fecha__gte=hoy).exists():
            generar_horarios_automaticos(pelicula=p, dias=5, funciones_por_dia=3)

    q = request.GET.get('q', '').strip()
    peliculas_qs = Peliculas.objects.prefetch_related('horarios_set').all()
    if q:
        peliculas_qs = peliculas_qs.filter(titulo__icontains=q)

    tarjetas = []
    for p in peliculas_qs:
        horarios_futuros = sorted(
            [h for h in p.horarios_set.all() if h.fecha >= hoy],
            key=lambda x: (x.fecha, x.hora_inicio)
        )
        if not horarios_futuros:
            horarios_futuros = sorted(p.horarios_set.all(), key=lambda x: (x.fecha, x.hora_inicio))

        fechas_unicas = sorted({h.fecha for h in horarios_futuros})
        fecha_inicial = fechas_unicas[0] if fechas_unicas else None
        horarios_iniciales = [h for h in horarios_futuros if h.fecha == fecha_inicial]

        tarjetas.append({
            'pelicula': p,
            'fechas': [
                {'iso': f.isoformat(), 'etiqueta': _formatear_fecha_es(f)}
                for f in fechas_unicas
            ],
            'fecha_inicial_etiqueta': _formatear_fecha_es(fecha_inicial) if fecha_inicial else '',
            'horarios_iniciales': horarios_iniciales,
        })

    return render(request, 'peliculas/cartelera.html', {
        'tarjetas': tarjetas,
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
    hoy = timezone.localdate()

    if not Horarios.objects.filter(id_pelicula=pelicula, fecha__gte=hoy).exists():
        generar_horarios_automaticos(pelicula=pelicula, dias=5, funciones_por_dia=3)

    todos_horarios = Horarios.objects.filter(
        id_pelicula=pelicula, fecha__gte=hoy
    ).select_related('id_sala').order_by('fecha', 'hora_inicio')

    if not todos_horarios.exists():
        todos_horarios = Horarios.objects.filter(
            id_pelicula=pelicula
        ).select_related('id_sala').order_by('fecha', 'hora_inicio')

    fechas_unicas = sorted({h.fecha for h in todos_horarios})

    horario_id_param = request.GET.get('horario_id') or request.POST.get('horario_id')
    fecha_param = request.GET.get('fecha')

    horario_activo = None
    fecha_activa = None

    if horario_id_param:
        horario_activo = todos_horarios.filter(pk=horario_id_param).first()
        if horario_activo:
            fecha_activa = horario_activo.fecha

    if fecha_activa is None and fecha_param:
        try:
            fecha_parsed = date.fromisoformat(fecha_param)
            if fecha_parsed in fechas_unicas:
                fecha_activa = fecha_parsed
        except ValueError:
            pass

    if fecha_activa is None and fechas_unicas:
        fecha_activa = fechas_unicas[0]

    horarios_de_fecha = (
        todos_horarios.filter(fecha=fecha_activa).order_by('hora_inicio')
        if fecha_activa else todos_horarios.none()
    )

    if horario_activo is None and horarios_de_fecha.exists():
        horario_activo = horarios_de_fecha.first()

    fechas_opciones = [
        {
            'iso': f.isoformat(),
            'dia_semana': DIAS_SEMANA[f.weekday()],
            'dia_mes': f"{f.day:02d} {MESES_CORTOS[f.month - 1]}",
            'activa': f == fecha_activa,
        }
        for f in fechas_unicas
    ]

    mensaje_error = None
    boletos_emitidos = []
    recibo = None

    if request.method == 'POST' and horario_activo:
        asientos_ids = request.POST.getlist('asientos')
        precio_str = request.POST.get('precio_unitario', '80.00')
        metodo_pago = request.POST.get('metodo_pago', 'Tarjeta de crédito o débito')
        numero_tarjeta = request.POST.get('numero_tarjeta', '')

        try:
            cantidad_solicitada = int(request.POST.get('cantidad_boletos', '0'))
        except ValueError:
            cantidad_solicitada = 0

        try:
            precio_unitario = Decimal(precio_str).quantize(Decimal('0.01'))
        except Exception:
            precio_unitario = Decimal('80.00')

        tipo_boleto_nombre = TARIFAS_BOLETO.get(precio_unitario, 'Boleto Adulto')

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

                    sala_num = horario_activo.id_sala.numero_sala
                    folios_ids = []
                    asientos_etiquetas = []

                    for a in asientos_objs:
                        boleto = Boleto.objects.create(
                            precio=precio_unitario,
                            fecha_funcion=fecha_func,
                            id_cliente=cliente,
                            id_pelicula=pelicula,
                            id_asiento=a
                        )
                        fila_letra = chr(65 + ((a.numero - 1) // 10))
                        folio_formateado = f"#{boleto.id:04d}"
                        folios_ids.append(boleto.id)
                        asientos_etiquetas.append(f"Fila {fila_letra} - Asiento {a.numero}")

                        boletos_emitidos.append({
                            'folio': folio_formateado,
                            'pelicula': pelicula.titulo,
                            'clasificacion': pelicula.clasificacion,
                            'duracion': pelicula.duracion_minutos,
                            'imagen_url': pelicula.imagen.url if pelicula.imagen else '',
                            'sala': sala_num,
                            'fila': fila_letra,
                            'asiento': a.numero,
                            'fecha': horario_activo.fecha,
                            'hora': horario_activo.hora_inicio,
                            'tipo_boleto': tipo_boleto_nombre,
                            'precio': f"{precio_unitario:.2f}",
                            'qr_rects': _generar_qr_rects(boleto.id, sala_num, a.numero),
                        })

                    ahora_local = timezone.localtime()
                    total_pagado = (precio_unitario * len(folios_ids)).quantize(Decimal('0.01'))
                    subtotal = (total_pagado / Decimal('1.16')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                    iva = (total_pagado - subtotal).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

                    digitos_tarjeta = ''.join(c for c in numero_tarjeta if c.isdigit())
                    if metodo_pago == 'Tarjeta de crédito o débito' and len(digitos_tarjeta) >= 4:
                        detalle_pago = f"{metodo_pago} (•••• {digitos_tarjeta[-4:]})"
                    else:
                        detalle_pago = metodo_pago

                    recibo = {
                        'referencia': f"OP-{ahora_local.strftime('%Y%m%d')}-{folios_ids[0]:04d}",
                        'fecha_emision': ahora_local,
                        'cliente': cliente.nombre,
                        'correo': cliente.correo,
                        'pelicula': pelicula.titulo,
                        'sala': sala_num,
                        'fecha_funcion': horario_activo.fecha,
                        'hora_funcion': horario_activo.hora_inicio,
                        'cantidad': len(folios_ids),
                        'tipo_boleto': tipo_boleto_nombre,
                        'precio_unitario': f"{precio_unitario:.2f}",
                        'subtotal': f"{subtotal:.2f}",
                        'iva': f"{iva:.2f}",
                        'total': f"{total_pagado:.2f}",
                        'metodo_pago': detalle_pago,
                        'folios': ', '.join(b['folio'] for b in boletos_emitidos),
                        'asientos': ', '.join(asientos_etiquetas),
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
        'fechas_opciones': fechas_opciones,
        'fecha_activa': fecha_activa,
        'fecha_activa_etiqueta': _formatear_fecha_es(fecha_activa) if fecha_activa else '',
        'horarios_de_fecha': horarios_de_fecha,
        'horario_activo': horario_activo,
        'filas_asientos': filas_asientos,
        'disponibles_total': disponibles_total,
        'mensaje_error': mensaje_error,
        'boletos_emitidos': boletos_emitidos,
        'recibo': recibo,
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