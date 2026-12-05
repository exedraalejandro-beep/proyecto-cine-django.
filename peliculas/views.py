from django.views.decorators.csrf import ensure_csrf_cookie
from datetime import datetime, date
from decimal import Decimal, ROUND_HALF_UP
from functools import wraps
from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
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
    VentaTaquilla,
    ReporteDiarioTaquilla,
    actualizar_reporte_diario_taquilla,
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
    for ox, oy in [(1, 1), (7, 1), (1, 7)]:
        for dx in range(3):
            for dy in range(3):
                if dx in (0, 2) or dy in (0, 2) or (dx == 1 and dy == 1):
                    rects.add((ox + dx, oy + dy))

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


def _fecha_funcion_aware(horario):
    dt = datetime.combine(horario.fecha, horario.hora_inicio)
    if settings.USE_TZ and timezone.is_naive(dt):
        return timezone.make_aware(dt)
    return dt


def _es_funcion_vigente(fecha_funcion):
    ahora = timezone.now()
    if timezone.is_naive(fecha_funcion) and timezone.is_aware(ahora):
        ahora = timezone.make_naive(ahora)
    elif timezone.is_aware(fecha_funcion) and timezone.is_naive(ahora):
        fecha_funcion = timezone.make_naive(fecha_funcion)
    return fecha_funcion > ahora


def _fecha_local_display(fecha_funcion):
    if settings.USE_TZ and timezone.is_aware(fecha_funcion):
        return timezone.localtime(fecha_funcion)
    return fecha_funcion


# --- AUTENTICACIÓN DE CLIENTES ---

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


# --- CARTELERA Y COMPRA DE BOLETOS (CLIENTE) ---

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

    horario_id_param = request.POST.get('horario_id') or request.GET.get('horario_id')
    fecha_param = request.GET.get('fecha')

    horario_activo = None
    fecha_activa = None

    if horario_id_param:
        horario_activo = Horarios.objects.filter(
            pk=horario_id_param, id_pelicula=pelicula
        ).select_related('id_sala').first()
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

    if request.method == 'POST':
        if not horario_activo:
            mensaje_error = "No se encontró el horario de la función. Selecciona nuevamente la fecha y hora."
        else:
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


# --- ADMINISTRACIÓN DE BOLETOS (CLIENTE) ---

@cliente_login_required
def mis_boletos(request):
    cliente = request.cliente_actual
    filtro = request.GET.get('filtro', 'todos')

    boletos_qs = (
        Boleto.objects.filter(id_cliente=cliente)
        .select_related('id_pelicula', 'id_asiento__id_sala')
        .order_by('-fecha_funcion', '-id')
    )

    boletos_vigentes = []
    boletos_pasados = []
    total_invertido = Decimal('0.00')

    for b in boletos_qs:
        pelicula = b.id_pelicula
        asiento = b.id_asiento
        sala = asiento.id_sala
        vigente = _es_funcion_vigente(b.fecha_funcion)
        fecha_dt = _fecha_local_display(b.fecha_funcion)
        fila_letra = chr(65 + ((asiento.numero - 1) // 10))
        precio = (b.precio or Decimal('80.00')).quantize(Decimal('0.01'))
        subtotal = (precio / Decimal('1.16')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        iva = (precio - subtotal).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

        total_invertido += precio

        item = {
            'id': b.id,
            'folio': f"#{b.id:04d}",
            'pelicula': pelicula.titulo,
            'clasificacion': pelicula.clasificacion,
            'duracion': pelicula.duracion_minutos,
            'imagen_url': pelicula.imagen.url if pelicula.imagen else '',
            'sala': sala.numero_sala,
            'fila': fila_letra,
            'asiento': asiento.numero,
            'fecha_dt': fecha_dt,
            'tipo_boleto': TARIFAS_BOLETO.get(precio, 'Boleto Adulto'),
            'precio': f"{precio:.2f}",
            'subtotal': f"{subtotal:.2f}",
            'iva': f"{iva:.2f}",
            'vigente': vigente,
            'qr_rects': _generar_qr_rects(b.id, sala.numero_sala, asiento.numero),
        }

        if vigente:
            boletos_vigentes.append(item)
        else:
            boletos_pasados.append(item)

    if filtro == 'vigentes':
        boletos_mostrados = boletos_vigentes
    elif filtro == 'pasados':
        boletos_mostrados = boletos_pasados
    else:
        filtro = 'todos'
        boletos_mostrados = boletos_vigentes + boletos_pasados

    return render(request, 'peliculas/mis_boletos.html', {
        'cliente': cliente,
        'boletos': boletos_mostrados,
        'total_boletos': len(boletos_vigentes) + len(boletos_pasados),
        'total_vigentes': len(boletos_vigentes),
        'total_pasados': len(boletos_pasados),
        'total_invertido': f"{total_invertido:.2f}",
        'filtro': filtro,
    })


@cliente_login_required
def cambiar_asiento_boleto(request, boleto_id):
    cliente = request.cliente_actual
    boleto = get_object_or_404(
        Boleto.objects.select_related('id_pelicula', 'id_asiento__id_sala'),
        pk=boleto_id,
        id_cliente=cliente
    )

    if not _es_funcion_vigente(boleto.fecha_funcion):
        messages.error(request, "No es posible cambiar el asiento de una función que ya inició o finalizó.")
        return redirect('mis_boletos')

    sala = boleto.id_asiento.id_sala
    pelicula = boleto.id_pelicula
    fecha_dt = _fecha_local_display(boleto.fecha_funcion)
    fila_actual_letra = chr(65 + ((boleto.id_asiento.numero - 1) // 10))

    if request.method == 'POST':
        nuevo_asiento_id = request.POST.get('nuevo_asiento_id')
        if not nuevo_asiento_id:
            messages.error(request, "Selecciona un asiento disponible en el mapa antes de confirmar.")
        else:
            with transaction.atomic():
                nuevo_asiento = Asiento.objects.filter(pk=nuevo_asiento_id, id_sala=sala).first()
                if not nuevo_asiento:
                    messages.error(request, "El asiento seleccionado no pertenece a esta sala.")
                elif nuevo_asiento.id == boleto.id_asiento_id:
                    messages.info(request, "Seleccionaste el mismo asiento que ya tenías asignado.")
                    return redirect('mis_boletos')
                else:
                    ocupado = Boleto.objects.filter(
                        id_pelicula=pelicula,
                        fecha_funcion=boleto.fecha_funcion,
                        id_asiento=nuevo_asiento
                    ).exists()

                    if ocupado:
                        messages.error(request, f"El asiento {nuevo_asiento.numero} acaba de ser ocupado. Elige otro.")
                    else:
                        asiento_anterior = boleto.id_asiento.numero
                        boleto.id_asiento = nuevo_asiento
                        boleto.save(update_fields=['id_asiento'])
                        nueva_fila = chr(65 + ((nuevo_asiento.numero - 1) // 10))
                        messages.success(
                            request,
                            f"Boleto #{boleto.id:04d} actualizado: cambiaste del asiento {asiento_anterior} "
                            f"a Fila {nueva_fila} - Asiento {nuevo_asiento.numero}."
                        )
                        return redirect('mis_boletos')

    ocupados_ids = set(
        Boleto.objects.filter(
            id_pelicula=pelicula,
            fecha_funcion=boleto.fecha_funcion,
            id_asiento__id_sala=sala
        ).exclude(pk=boleto.id).values_list('id_asiento_id', flat=True)
    )

    asientos_qs = Asiento.objects.filter(id_sala=sala).order_by('numero')
    filas_asientos = []
    fila_temp = []
    for a in asientos_qs:
        if a.id == boleto.id_asiento_id:
            estado = 'actual'
        elif a.id in ocupados_ids:
            estado = 'ocupado'
        else:
            estado = 'disponible'

        fila_temp.append({
            'id': a.id,
            'numero': a.numero,
            'fila_letra': chr(65 + ((a.numero - 1) // 10)),
            'estado': estado,
        })
        if len(fila_temp) == 10:
            filas_asientos.append(fila_temp)
            fila_temp = []
    if fila_temp:
        filas_asientos.append(fila_temp)

    return render(request, 'peliculas/cambiar_asiento.html', {
        'cliente': cliente,
        'boleto': boleto,
        'folio': f"#{boleto.id:04d}",
        'pelicula': pelicula,
        'sala': sala,
        'fecha_dt': fecha_dt,
        'fila_actual_letra': fila_actual_letra,
        'filas_asientos': filas_asientos,
    })


@cliente_login_required
def cancelar_boleto(request, boleto_id):
    if request.method != 'POST':
        return redirect('mis_boletos')

    cliente = request.cliente_actual
    boleto = get_object_or_404(
        Boleto.objects.select_related('id_pelicula', 'id_asiento__id_sala'),
        pk=boleto_id,
        id_cliente=cliente
    )

    if not _es_funcion_vigente(boleto.fecha_funcion):
        messages.error(request, "No puedes cancelar un boleto de una función que ya inició o pasó.")
        return redirect('mis_boletos')

    folio = f"#{boleto.id:04d}"
    pelicula_titulo = boleto.id_pelicula.titulo
    asiento_num = boleto.id_asiento.numero
    sala_num = boleto.id_asiento.id_sala.numero_sala
    monto = f"{boleto.precio:.2f}"

    with transaction.atomic():
        boleto.delete()

    messages.success(
        request,
        f"Boleto {folio} ({pelicula_titulo}) cancelado. Se liberó el asiento {asiento_num} de la Sala {sala_num} "
        f"y se procesó el reembolso por ${monto} MXN."
    )
    return redirect('mis_boletos')


# --- AUTENTICACIÓN Y PUNTO DE VENTA DE TAQUILLA ---

def _obtener_taquillero_actual(request):
    taquillero_id = request.session.get('taquillero_id')
    if not taquillero_id:
        return None
    return Taquillero.objects.filter(pk=taquillero_id).first()


def taquillero_login_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        taquillero = _obtener_taquillero_actual(request)
        if not taquillero:
            request.session.pop('taquillero_id', None)
            return redirect('login_taquilla')
        request.taquillero_actual = taquillero
        return view_func(request, *args, **kwargs)
    return _wrapped


def login_taquilla(request):
    if _obtener_taquillero_actual(request):
        return redirect('taquilla')

    mensaje_error = None
    correo = ''

    if request.method == 'POST':
        correo = request.POST.get('correo', '').strip()
        contrasena = request.POST.get('contrasena', '')

        taquillero = Taquillero.objects.filter(correo__iexact=correo).first()
        valido = False
        if taquillero:
            if check_password(contrasena, taquillero.contrasena):
                valido = True
            elif taquillero.contrasena == contrasena:
                taquillero.contrasena = make_password(contrasena)
                taquillero.save(update_fields=['contrasena'])
                valido = True

        if valido:
            request.session['taquillero_id'] = taquillero.id
            return redirect('taquilla')
        mensaje_error = "Credenciales de taquillero incorrectas."

    return render(request, 'peliculas/login_taquilla.html', {
        'mensaje_error': mensaje_error,
        'correo': correo,
    })


def logout_taquilla(request):
    request.session.pop('taquillero_id', None)
    return redirect('login_taquilla')


@taquillero_login_required
@ensure_csrf_cookie
def taquilla(request):
    taquillero = request.taquillero_actual
    hoy = timezone.localdate()

    for p in Peliculas.objects.all():
        if not Horarios.objects.filter(id_pelicula=p, fecha__gte=hoy).exists():
            generar_horarios_automaticos(pelicula=p, dias=5, funciones_por_dia=3)

    q = (request.GET.get('q') or request.POST.get('q') or '').strip()
    peliculas_qs = Peliculas.objects.all().order_by('titulo')
    if q:
        peliculas_qs = peliculas_qs.filter(titulo__icontains=q)

    todos_horarios = Horarios.objects.filter(fecha__gte=hoy).select_related('id_pelicula', 'id_sala').order_by('fecha', 'hora_inicio')
    if not todos_horarios.exists():
        todos_horarios = Horarios.objects.select_related('id_pelicula', 'id_sala').order_by('fecha', 'hora_inicio')

    peliculas_con_horarios = []
    for p in peliculas_qs:
        hs = [h for h in todos_horarios if h.id_pelicula_id == p.id]
        peliculas_con_horarios.append({
            'pelicula': p,
            'horarios': hs,
        })

    horario_id = request.GET.get('horario_id') or request.POST.get('horario_id')
    horario_activo = todos_horarios.filter(pk=horario_id).first() if horario_id else None
    if horario_activo is None:
        if q and peliculas_qs.exists():
            horario_activo = todos_horarios.filter(id_pelicula__in=peliculas_qs).first()
        if horario_activo is None:
            horario_activo = todos_horarios.first()

    mensaje_error = None
    boletos_emitidos = []
    recibo = None

    if request.method == 'POST' and horario_activo:
        asientos_ids = request.POST.getlist('asientos')
        precio_str = request.POST.get('precio_unitario', '80.00')
        metodo_pago = request.POST.get('metodo_pago', 'Efectivo')
        nombre_comprador = request.POST.get('nombre_comprador', '').strip() or 'Público General'

        if not asientos_ids:
            mensaje_error = "Selecciona al menos un asiento antes de cobrar."
        else:
            try:
                precio_unitario = Decimal(precio_str).quantize(Decimal('0.01'))
            except Exception:
                precio_unitario = Decimal('80.00')

            tipo_boleto_nombre = TARIFAS_BOLETO.get(precio_unitario, 'Boleto Adulto')
            fecha_func = _fecha_funcion_aware(horario_activo)

            cliente_mostrador = Cliente.objects.filter(correo='taquilla@cine.local').first()
            if not cliente_mostrador:
                cliente_mostrador = Cliente.objects.create(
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

                    pelicula = horario_activo.id_pelicula
                    sala_num = horario_activo.id_sala.numero_sala
                    folios_ids = []
                    asientos_etiquetas = []

                    for a in asientos_objs:
                        boleto = Boleto.objects.create(
                            precio=precio_unitario,
                            fecha_funcion=fecha_func,
                            id_cliente=cliente_mostrador,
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
                    total_cobrado = (precio_unitario * len(folios_ids)).quantize(Decimal('0.01'))
                    subtotal = (total_cobrado / Decimal('1.16')).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
                    iva = (total_cobrado - subtotal).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)

                    referencia_venta = f"TQ-{taquillero.numero_taquilla}-{ahora_local.strftime('%Y%m%d')}-{folios_ids[0]:04d}"

                    VentaTaquilla.objects.create(
                        taquillero=taquillero,
                        numero_taquilla=taquillero.numero_taquilla,
                        pelicula=pelicula,
                        fecha_venta=ahora_local.date(),
                        fecha_funcion=fecha_func,
                        sala_numero=sala_num,
                        cantidad_boletos=len(folios_ids),
                        asientos_detalle=', '.join(asientos_etiquetas),
                        folios_detalle=', '.join(b['folio'] for b in boletos_emitidos),
                        metodo_pago=metodo_pago,
                        subtotal=subtotal,
                        iva=iva,
                        total=total_cobrado,
                        referencia=referencia_venta,
                    )
                    actualizar_reporte_diario_taquilla(ahora_local.date(), taquillero)

                    recibo = {
                        'referencia': referencia_venta,
                        'fecha_emision': ahora_local,
                        'taquillero': taquillero.nombre,
                        'caja': taquillero.numero_taquilla,
                        'cliente': nombre_comprador,
                        'pelicula': pelicula.titulo,
                        'sala': sala_num,
                        'fecha_funcion': horario_activo.fecha,
                        'hora_funcion': horario_activo.hora_inicio,
                        'cantidad': len(folios_ids),
                        'tipo_boleto': tipo_boleto_nombre,
                        'precio_unitario': f"{precio_unitario:.2f}",
                        'subtotal': f"{subtotal:.2f}",
                        'iva': f"{iva:.2f}",
                        'total': f"{total_cobrado:.2f}",
                        'metodo_pago': metodo_pago,
                        'folios': ', '.join(b['folio'] for b in boletos_emitidos),
                        'asientos': ', '.join(asientos_etiquetas),
                    }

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

    return render(request, 'peliculas/taquilla.html', {
        'peliculas_con_horarios': peliculas_con_horarios,
        'horario_activo': horario_activo,
        'filas_asientos': filas_asientos,
        'taquillero': taquillero,
        'ahora': timezone.localtime(),
        'mensaje_error': mensaje_error,
        'boletos_emitidos': boletos_emitidos,
        'recibo': recibo,
        'q': q,
    })


# --- REPORTES AUTOMÁTICOS DE TAQUILLA Y ADMINISTRACIÓN ---

@taquillero_login_required
def reporte_diario_taquilla(request):
    taquillero = request.taquillero_actual
    hoy = timezone.localdate()

    fecha_str = request.POST.get('fecha') or request.GET.get('fecha') or hoy.isoformat()
    try:
        fecha_seleccionada = date.fromisoformat(fecha_str)
    except ValueError:
        fecha_seleccionada = hoy

    corte_generado = False
    if request.method == 'POST' and request.POST.get('accion') == 'generar_corte':
        reporte = actualizar_reporte_diario_taquilla(fecha_seleccionada, taquillero, marcar_cerrado=True)
        corte_generado = True
    else:
        reporte = actualizar_reporte_diario_taquilla(fecha_seleccionada, taquillero, marcar_cerrado=False)

    ventas_dia = (
        VentaTaquilla.objects.filter(fecha_venta=fecha_seleccionada, taquillero=taquillero)
        .select_related('pelicula')
        .order_by('-hora_venta')
    )

    resumen_peliculas = {}
    for v in ventas_dia:
        titulo = v.pelicula.titulo
        if titulo not in resumen_peliculas:
            resumen_peliculas[titulo] = {
                'titulo': titulo,
                'operaciones': 0,
                'boletos': 0,
                'total': Decimal('0.00'),
            }
        resumen_peliculas[titulo]['operaciones'] += 1
        resumen_peliculas[titulo]['boletos'] += v.cantidad_boletos
        resumen_peliculas[titulo]['total'] += v.total

    peliculas_lista = sorted(resumen_peliculas.values(), key=lambda x: x['total'], reverse=True)

    return render(request, 'peliculas/reporte_diario_taquilla.html', {
        'taquillero': taquillero,
        'fecha_seleccionada': fecha_seleccionada,
        'hoy': hoy,
        'reporte': reporte,
        'ventas_dia': ventas_dia,
        'peliculas_lista': peliculas_lista,
        'corte_generado': corte_generado,
        'ahora': timezone.localtime(),
    })


@staff_member_required(login_url='/admin/login/')
def reporte_admin_taquillas(request):
    hoy = timezone.localdate()
    ver_todas_fechas = request.GET.get('todas_fechas') == '1'
    fecha_str = request.GET.get('fecha') or hoy.isoformat()
    caja_filtro = request.GET.get('caja', '').strip()

    try:
        fecha_seleccionada = date.fromisoformat(fecha_str)
    except ValueError:
        fecha_seleccionada = hoy

    ventas_qs = VentaTaquilla.objects.select_related('taquillero', 'pelicula').order_by('-hora_venta')
    reportes_qs = ReporteDiarioTaquilla.objects.select_related('taquillero').order_by('-fecha', 'numero_taquilla')

    if not ver_todas_fechas:
        ventas_qs = ventas_qs.filter(fecha_venta=fecha_seleccionada)
        reportes_qs = reportes_qs.filter(fecha=fecha_seleccionada)

    if caja_filtro.isdigit():
        ventas_qs = ventas_qs.filter(numero_taquilla=int(caja_filtro))
        reportes_qs = reportes_qs.filter(numero_taquilla=int(caja_filtro))

    cajas_disponibles = sorted(set(Taquillero.objects.values_list('numero_taquilla', flat=True)))

    taq_operaciones = ventas_qs.count()
    taq_boletos = sum(v.cantidad_boletos for v in ventas_qs)
    taq_efectivo = sum((v.total for v in ventas_qs if v.metodo_pago == 'Efectivo'), Decimal('0.00'))
    taq_tarjeta = sum((v.total for v in ventas_qs if v.metodo_pago != 'Efectivo'), Decimal('0.00'))
    taq_subtotal = sum((v.subtotal for v in ventas_qs), Decimal('0.00'))
    taq_iva = sum((v.iva for v in ventas_qs), Decimal('0.00'))
    taq_total = sum((v.total for v in ventas_qs), Decimal('0.00'))

    web_boletos = 0
    web_total = Decimal('0.00')
    web_por_pelicula = {}

    if not caja_filtro.isdigit():
        boletos_qs = Boleto.objects.all()
        for b in boletos_qs:
            cliente_id = getattr(b, 'id_cliente_id', None)
            if not cliente_id:
                continue

            fecha_b = None
            fc = getattr(b, 'fecha_compra', None)
            if fc is not None:
                fecha_b = fc.date() if hasattr(fc, 'date') else fc
            elif getattr(b, 'id_horario', None) is not None:
                fecha_b = getattr(b.id_horario, 'fecha', None)

            if not ver_todas_fechas and fecha_b != fecha_seleccionada:
                continue

            precio_raw = getattr(b, 'precio', None)
            if precio_raw is None:
                precio_raw = getattr(b, 'total', Decimal('80.00'))
            try:
                monto = Decimal(str(precio_raw))
            except Exception:
                monto = Decimal('80.00')

            web_boletos += 1
            web_total += monto

            titulo_peli = 'Venta en línea'
            horario_obj = getattr(b, 'id_horario', None)
            if horario_obj is not None and getattr(horario_obj, 'id_pelicula', None) is not None:
                titulo_peli = horario_obj.id_pelicula.titulo

            if titulo_peli not in web_por_pelicula:
                web_por_pelicula[titulo_peli] = {'boletos': 0, 'total': Decimal('0.00')}
            web_por_pelicula[titulo_peli]['boletos'] += 1
            web_por_pelicula[titulo_peli]['total'] += monto

    web_subtotal = (web_total / Decimal('1.16')).quantize(Decimal('0.01'))
    web_iva = (web_total - web_subtotal).quantize(Decimal('0.01'))

    ingreso_global = (taq_total + web_total).quantize(Decimal('0.01'))
    subtotal_global = (taq_subtotal + web_subtotal).quantize(Decimal('0.01'))
    iva_global = (taq_iva + web_iva).quantize(Decimal('0.01'))

    totales_globales = {
        'ingreso_global': ingreso_global,
        'subtotal_global': subtotal_global,
        'iva_global': iva_global,
        'boletos_global': taq_boletos + web_boletos,
        'taq_operaciones': taq_operaciones,
        'taq_boletos': taq_boletos,
        'taq_efectivo': taq_efectivo,
        'taq_tarjeta': taq_tarjeta,
        'taq_total': taq_total,
        'web_boletos': web_boletos,
        'web_total': web_total,
    }

    por_taquilla = {}
    for v in ventas_qs:
        clave = (v.numero_taquilla, v.taquillero.nombre)
        if clave not in por_taquilla:
            por_taquilla[clave] = {
                'caja': v.numero_taquilla,
                'taquillero': v.taquillero.nombre,
                'operaciones': 0,
                'boletos': 0,
                'efectivo': Decimal('0.00'),
                'tarjeta': Decimal('0.00'),
                'subtotal': Decimal('0.00'),
                'iva': Decimal('0.00'),
                'total': Decimal('0.00'),
            }
        por_taquilla[clave]['operaciones'] += 1
        por_taquilla[clave]['boletos'] += v.cantidad_boletos
        if v.metodo_pago == 'Efectivo':
            por_taquilla[clave]['efectivo'] += v.total
        else:
            por_taquilla[clave]['tarjeta'] += v.total
        por_taquilla[clave]['subtotal'] += v.subtotal
        por_taquilla[clave]['iva'] += v.iva
        por_taquilla[clave]['total'] += v.total

    resumen_cajas = sorted(por_taquilla.values(), key=lambda x: x['caja'])

    por_pelicula = {}
    for v in ventas_qs:
        t = v.pelicula.titulo
        if t not in por_pelicula:
            por_pelicula[t] = {
                'titulo': t,
                'boletos_taq': 0,
                'ingreso_taq': Decimal('0.00'),
                'boletos_web': 0,
                'ingreso_web': Decimal('0.00'),
                'boletos_total': 0,
                'ingreso_total': Decimal('0.00'),
            }
        por_pelicula[t]['boletos_taq'] += v.cantidad_boletos
        por_pelicula[t]['ingreso_taq'] += v.total
        por_pelicula[t]['boletos_total'] += v.cantidad_boletos
        por_pelicula[t]['ingreso_total'] += v.total

    for t, datos_w in web_por_pelicula.items():
        if t not in por_pelicula:
            por_pelicula[t] = {
                'titulo': t,
                'boletos_taq': 0,
                'ingreso_taq': Decimal('0.00'),
                'boletos_web': 0,
                'ingreso_web': Decimal('0.00'),
                'boletos_total': 0,
                'ingreso_total': Decimal('0.00'),
            }
        por_pelicula[t]['boletos_web'] += datos_w['boletos']
        por_pelicula[t]['ingreso_web'] += datos_w['total']
        por_pelicula[t]['boletos_total'] += datos_w['boletos']
        por_pelicula[t]['ingreso_total'] += datos_w['total']

    resumen_peliculas = sorted(por_pelicula.values(), key=lambda x: x['ingreso_total'], reverse=True)

    return render(request, 'peliculas/reporte_admin_taquillas.html', {
        'fecha_seleccionada': fecha_seleccionada,
        'ver_todas_fechas': ver_todas_fechas,
        'caja_filtro': caja_filtro,
        'cajas_disponibles': cajas_disponibles,
        'totales': totales_globales,
        'resumen_cajas': resumen_cajas,
        'resumen_peliculas': resumen_peliculas,
        'reportes_diarios': reportes_qs,
        'ahora': timezone.localtime(),
    })