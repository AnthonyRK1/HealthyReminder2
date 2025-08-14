from flask import Flask, render_template, request, redirect, url_for, session, flash, send_from_directory
from datetime import datetime
from functools import wraps
import pyodbc
import bcrypt
import os
import json
from werkzeug.utils import secure_filename


DATABASE_CONFIG = {
    'driver': '{ODBC Driver 17 for SQL Server}',
    'server': 'ANTHONY-RAMOS\\SQLEXPRESS',
    'database': 'HealthyRemind',
    'trusted_connection': 'yes'
}   

SECRET_KEY = 'clave_secreta_super_segura'

UPLOAD_FOLDER = 'uploads'
ALLOWED_EXTENSIONS = {'pdf'}

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)

def get_db_connection():
    conn_str = (
        f"DRIVER={DATABASE_CONFIG['driver']};"
        f"SERVER={DATABASE_CONFIG['server']};"
        f"DATABASE={DATABASE_CONFIG['database']};"
        f"Trusted_Connection={DATABASE_CONFIG['trusted_connection']};"
    )
    try:
        conn = pyodbc.connect(conn_str)
        conn.autocommit = True
        return conn
    except pyodbc.Error as ex:
        print(f"Error de conexión: {ex}")
        return None

def fetch_all(query, params=None):
    conn = get_db_connection()
    if not conn:
        return []
    cursor = conn.cursor()
    try: 
        cursor.execute(query, params or [])
        columns = [col[0] for col in cursor.description]
        return [dict(zip(columns, row)) for row in cursor.fetchall()]
    except pyodbc.Error as ex:
        print(f"Error en fetch_all: {ex}")
        return []
    finally:
        conn.close()

def fetch_one(query, params=None):
    conn = get_db_connection()
    if not conn:
        return None
    cursor = conn.cursor()
    try:
        cursor.execute(query, params or [])
        columns = [col[0] for col in cursor.description]
        row = cursor.fetchone()
        return dict(zip(columns, row)) if row else None
    except pyodbc.Error as ex:
        print(f"Error en fetch_one: {ex}")
        return None
    finally:
        conn.close()

def execute_query(query, params=None):
    conn = get_db_connection()
    if not conn:
        return False
    cursor = conn.cursor()
    try:
        cursor.execute(query, params or [])
        return True
    except pyodbc.Error as ex:
        print(f"Error en execute_query: {ex}")
        return False
    finally:
        conn.close()

def hash_password(password):
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def check_password(password, hashed_password):
    return bcrypt.checkpw(password.encode('utf-8'), hashed_password.encode('utf-8'))

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'dentista_id' not in session:
            flash("Inicia sesión", "warning")
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/')
@login_required
def index():
    dentista_id = session.get('dentista_id')
    today = datetime.now().date()

    upcoming_appointments = fetch_all(
        "SELECT TOP 5 A.fecha_hora, A.motivo, P.nombre, P.apellido "
        "FROM Agenda A JOIN Pacientes P ON A.paciente_id = P.paciente_id "
        "WHERE A.dentista_id = ? AND A.fecha_hora >= ? "
        "ORDER BY A.fecha_hora",
        (dentista_id, today)
    )

    total_patients_result = fetch_one(
        "SELECT COUNT(*) as count FROM Pacientes WHERE dentista_id = ?",
        (dentista_id,)
    )
    total_patients = total_patients_result['count'] if total_patients_result else 0

    citas_hoy_result = fetch_one(
        "SELECT COUNT(*) as count FROM Agenda WHERE dentista_id = ? AND CONVERT(date, fecha_hora) = ?",
        (dentista_id, today)
    )
    citas_hoy_count = citas_hoy_result['count'] if citas_hoy_result else 0

    citas_futuras_result = fetch_one(
        "SELECT COUNT(*) as count FROM Agenda WHERE dentista_id = ? AND fecha_hora > ?",
        (dentista_id, today)
    )
    citas_futuras_count = citas_futuras_result['count'] if citas_futuras_result else 0

    primer_dia_mes = datetime(today.year, today.month, 1)
    siguiente_mes = datetime(today.year + 1, 1, 1) if today.month == 12 else datetime(today.year, today.month + 1, 1)

    ingresos_result = fetch_one(
        "SELECT SUM(monto) as total FROM Pagos WHERE estado = 'Completado' "
        "AND cita_id IN (SELECT cita_id FROM Agenda WHERE dentista_id = ?) "
        "AND fecha_pago >= ? AND fecha_pago < ?",
        (dentista_id, primer_dia_mes, siguiente_mes)
    )
    ingresos_mes = ingresos_result['total'] if ingresos_result and ingresos_result['total'] else 0.0

    ultimos_pagos = fetch_all(
        "SELECT TOP 5 P.monto, P.fecha_pago, Pa.nombre as paciente_nombre, Pa.apellido as paciente_apellido "
        "FROM Pagos P JOIN Agenda A ON P.cita_id = A.cita_id "
        "JOIN Pacientes Pa ON A.paciente_id = Pa.paciente_id "
        "WHERE A.dentista_id = ? AND P.estado = 'Completado' "
        "AND P.fecha_pago IS NOT NULL "
        "ORDER BY P.fecha_pago DESC",
        (dentista_id,)
    )

    expedientes_recientes = fetch_all(
        "SELECT TOP 5 E.ultima_actualizacion AS fecha_actualizacion, P.nombre, P.apellido "
        "FROM Expedientes E JOIN Pacientes P ON E.paciente_id = P.paciente_id "
        "WHERE P.dentista_id = ? ORDER BY E.ultima_actualizacion DESC",
        (dentista_id,)
    )

    return render_template('index.html',
        upcoming_appointments=upcoming_appointments,
        total_patients=total_patients,
        citas_hoy_count=citas_hoy_count,
        citas_futuras_count=citas_futuras_count,
        ingresos_mes=ingresos_mes,
        ultimos_pagos=ultimos_pagos,
        expedientes_recientes=expedientes_recientes
    )



@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']

        dentist = fetch_one("SELECT * FROM Dentistas WHERE email = ?", (email,))

        if dentist and check_password(password, dentist['password_hash']):
            session['dentista_id'] = dentist['dentista_id']
            session['dentista_name'] = dentist['nombre']
            flash('Inicio de sesión exitoso.', 'success')
            return redirect(url_for('index'))
        else:
            flash('Email o contraseña incorrectos.', 'danger')
    return render_template('auth/login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        nombre = request.form['nombre']
        apellido = request.form['apellido']
        email = request.form['email']
        telefono = request.form['telefono']
        password = request.form['password']
        hashed_password = hash_password(password)

        if execute_query(
            "INSERT INTO Dentistas (nombre, apellido, email, telefono, password_hash) VALUES (?, ?, ?, ?, ?)",
            (nombre, apellido, email, telefono, hashed_password)
        ):
            flash('Registro exitoso. Ahora puedes iniciar sesión.', 'success')
            return redirect(url_for('login'))
        else:
            flash('Error al registrar el dentista. El email podría ya estar en uso.', 'danger')
    return render_template('auth/register.html')

@app.route('/logout')
def logout():
    session.pop('dentista_id', None)
    session.pop('dentista_name', None)
    flash('Has cerrado sesión.', 'info')
    return redirect(url_for('login'))

# --- Pacientes Routes ---
@app.route('/pacientes')
@login_required
def pacientes_list():
    dentista_id = session.get('dentista_id')
    pacientes = fetch_all("SELECT * FROM Pacientes WHERE dentista_id = ?", (dentista_id,))
    return render_template('pacientes/list.html', pacientes=pacientes)

@app.route('/pacientes/add', methods=['GET', 'POST'])
@login_required
def add_paciente():
    if request.method == 'POST':
        dentista_id = session.get('dentista_id')
        nombre = request.form['nombre']
        apellido = request.form['apellido']
        fecha_nacimiento = request.form['fecha_nacimiento'] if request.form['fecha_nacimiento'] else None
        sexo = request.form['sexo']
        email = request.form['email']
        telefono = request.form['telefono']
        notas = request.form['notas']
        # Nuevos campos de dirección
        estado = request.form['estado']
        municipio_alcaldia = request.form['municipio_alcaldia']
        colonia_localidad = request.form['colonia_localidad']
        codigo_postal = request.form['codigo_postal']
        direccion_completa = request.form['direccion_completa']

        if execute_query(
            "INSERT INTO Pacientes (dentista_id, nombre, apellido, fecha_nacimiento, sexo, email, telefono, notas, estado, municipio_alcaldia, colonia_localidad, codigo_postal, direccion_completa) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (dentista_id, nombre, apellido, fecha_nacimiento, sexo, email, telefono, notas, estado, municipio_alcaldia, colonia_localidad, codigo_postal, direccion_completa)
        ):
            new_paciente_id_result = fetch_one("SELECT MAX(paciente_id) as new_id FROM Pacientes WHERE dentista_id = ?", (dentista_id,))
            new_paciente_id = new_paciente_id_result['new_id'] if new_paciente_id_result else None

            if new_paciente_id:
                execute_query("INSERT INTO Expedientes (paciente_id, historial_medico, ultima_actualizacion) VALUES (?, ?, GETDATE())", (new_paciente_id, ''))

            flash('Paciente agregado exitosamente.', 'success')
            return redirect(url_for('pacientes_list'))
        else:
            flash('Error al agregar paciente. Asegúrate de que los campos sean válidos.', 'danger')
    return render_template('pacientes/form.html')

@app.route('/pacientes/<int:paciente_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_paciente(paciente_id):
    dentista_id = session.get('dentista_id')
    paciente = fetch_one("SELECT * FROM Pacientes WHERE paciente_id = ? AND dentista_id = ?", (paciente_id, dentista_id))
    if not paciente:
        flash('Paciente no encontrado o no tienes permiso para editarlo.', 'danger')
        return redirect(url_for('pacientes_list'))

    if request.method == 'POST':
        nombre = request.form['nombre']
        apellido = request.form['apellido']
        fecha_nacimiento = request.form['fecha_nacimiento'] if request.form['fecha_nacimiento'] else None
        sexo = request.form['sexo']
        email = request.form['email']
        telefono = request.form['telefono']
        notas = request.form['notas']
        # Nuevos campos de dirección
        estado = request.form['estado']
        municipio_alcaldia = request.form['municipio_alcaldia']
        colonia_localidad = request.form['colonia_localidad']
        codigo_postal = request.form['codigo_postal']
        direccion_completa = request.form['direccion_completa']

        if execute_query(
            "UPDATE Pacientes SET nombre = ?, apellido = ?, fecha_nacimiento = ?, sexo = ?, email = ?, telefono = ?, notas = ?, estado = ?, municipio_alcaldia = ?, colonia_localidad = ?, codigo_postal = ?, direccion_completa = ? WHERE paciente_id = ? AND dentista_id = ?",
            (nombre, apellido, fecha_nacimiento, sexo, email, telefono, notas, estado, municipio_alcaldia, colonia_localidad, codigo_postal, direccion_completa, paciente_id, dentista_id)
        ):
            flash('Paciente actualizado exitosamente.', 'success')
            return redirect(url_for('pacientes_list'))
        else:
            flash('Error al actualizar paciente. Asegúrate de que los campos sean válidos.', 'danger')
    return render_template('pacientes/form.html', paciente=paciente)

@app.route('/pacientes/<int:paciente_id>/delete', methods=['POST'])
@login_required
def delete_paciente(paciente_id):
    dentista_id = session.get('dentista_id')
    if execute_query("DELETE FROM Pacientes WHERE paciente_id = ? AND dentista_id = ?", (paciente_id, dentista_id)):
        flash('Paciente eliminado exitosamente.', 'success')
    else:
        flash('Error al eliminar paciente o no tienes permiso.', 'danger')
    return redirect(url_for('pacientes_list'))

@app.route('/pacientes/<int:paciente_id>')
@login_required
def paciente_detail(paciente_id):
    dentista_id = session.get('dentista_id')
    paciente = fetch_one("SELECT * FROM Pacientes WHERE paciente_id = ? AND dentista_id = ?", (paciente_id, dentista_id))
    if not paciente:
        flash('Paciente no encontrado.', 'danger')
        return redirect(url_for('pacientes_list'))
    
    expediente = fetch_one("SELECT * FROM Expedientes WHERE paciente_id = ?", (paciente_id,))
    appointments = fetch_all("SELECT * FROM Agenda WHERE paciente_id = ? ORDER BY fecha_hora DESC", (paciente_id,))
    
    return render_template('pacientes/detail.html', paciente=paciente, expediente=expediente, appointments=appointments)


# --- Expedientes Routes ---
@app.route('/expedientes/<int:paciente_id>')
@login_required
def expediente_detail(paciente_id):
    dentista_id = session.get('dentista_id')
    paciente = fetch_one("SELECT * FROM Pacientes WHERE paciente_id = ? AND dentista_id = ?", (paciente_id, dentista_id))
    if not paciente:
        flash('Paciente no encontrado.', 'danger')
        return redirect(url_for('pacientes_list'))

    expediente = fetch_one("SELECT * FROM Expedientes WHERE paciente_id = ?", (paciente_id,))
    
    cuestionario_data = {}
    if expediente and expediente['cuestionario_data']:
        try:
            cuestionario_data = json.loads(expediente['cuestionario_data'])
        except json.JSONDecodeError:
            flash('Error al leer el historial estructurado. Datos podrían estar corruptos.', 'warning')
            cuestionario_data = {}
    
    consentimiento_pdf_url = expediente['consentimiento_pdf_url'] if expediente else None

    return render_template('expedientes/detail.html', 
                           paciente=paciente, 
                           expediente=expediente, 
                           cuestionario_data=cuestionario_data,
                           consentimiento_pdf_url=consentimiento_pdf_url)


@app.route('/expedientes/<int:paciente_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_expediente(paciente_id):
    dentista_id = session.get('dentista_id')
    paciente = fetch_one("SELECT * FROM Pacientes WHERE paciente_id = ? AND dentista_id = ?", (paciente_id, dentista_id))
    if not paciente:
        flash('Paciente no encontrado.', 'danger')
        return redirect(url_for('pacientes_list'))

    expediente = fetch_one("SELECT * FROM Expedientes WHERE paciente_id = ?", (paciente_id,))
    if not expediente:
        if execute_query("INSERT INTO Expedientes (paciente_id, historial_medico, ultima_actualizacion) VALUES (?, ?, GETDATE())", (paciente_id, '')):
            flash('Expediente creado automáticamente.', 'info')
            expediente = fetch_one("SELECT * FROM Expedientes WHERE paciente_id = ?", (paciente_id,))
        else:
            flash('Error al crear el expediente para este paciente.', 'danger')
            return redirect(url_for('paciente_detail', paciente_id=paciente_id))

    cuestionario_data = {}
    if expediente['cuestionario_data']:
        try:
            cuestionario_data = json.loads(expediente['cuestionario_data'])
        except json.JSONDecodeError:
            flash('Error al decodificar datos existentes del cuestionario. Se usará un formulario vacío.', 'warning')
            cuestionario_data = {}
    
    consentimiento_pdf_url = expediente['consentimiento_pdf_url'] if expediente else None

    if request.method == 'POST':
        form_data = {
            'enfermedad_cronica': request.form.get('enfermedad_cronica'),
            'tratamiento_medico': request.form.get('tratamiento_medico'),
            'medicamentos_regulares': request.form.get('medicamentos_regulares'),
            'alergias': request.form.get('alergias'),
            'transfusiones_sangre': request.form.get('transfusiones_sangre'),
            'enfermedad_infecciosa': request.form.get('enfermedad_infecciosa'),
            'trastorno_psicologico': request.form.get('trastorno_psicologico'),
            'tratamiento_psicologico': request.form.get('tratamiento_psicologico'),
            'fiebre_reumatica': request.form.get('fiebre_reumatica'),
            
            'operaciones_previas': request.form.get('operaciones_previas'),
            'reaccion_anestesia': request.form.get('reaccion_anestesia'),
            'sangra_facilidad': request.form.get('sangra_facilidad'),
            'infecciones_dentales_frecuentes': request.form.get('infecciones_dentales_frecuentes'),
            'tratamientos_dentales_previos': request.form.get('tratamientos_dentales_previos'),
            'frecuencia_dentista': request.form.get('frecuencia_dentista'),
            'miedo_ansiedad_dentista': request.form.get('miedo_ansiedad_dentista'),
            
            'embarazada': request.form.get('embarazada'),
            'periodo_lactancia': request.form.get('periodo_lactancia'),
            'metodo_anticonceptivo': request.form.get('metodo_anticonceptivo'),
            
            'fuma': request.form.get('fuma'),
            'consume_alcohol': request.form.get('consume_alcohol'),
            'consume_drogas': request.form.get('consume_drogas'),
            'frecuencia_cepillado': request.form.get('frecuencia_cepillado'),
            'usa_hilo_dental': request.form.get('usa_hilo_dental'),
            'usa_enjuague_bucal': request.form.get('usa_enjuague_bucal'),
            
            'observaciones_generales': request.form.get('observaciones_generales')
        }
        
        new_cuestionario_data_json = json.dumps(form_data, ensure_ascii=False)

        if 'consentimiento_pdf' in request.files:
            file = request.files['consentimiento_pdf']
            if file and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                paciente_folder = os.path.join(app.config['UPLOAD_FOLDER'], str(paciente_id))
                if not os.path.exists(paciente_folder):
                    os.makedirs(paciente_folder)
                
                filepath = os.path.join(paciente_folder, filename)
                file.save(filepath)
                consentimiento_pdf_url = url_for('uploaded_file', filename=f'{paciente_id}/{filename}')
                flash('Archivo PDF subido exitosamente.', 'info')
            elif file.filename != '' and not allowed_file(file.filename):
                flash('Tipo de archivo no permitido. Solo se permiten PDFs.', 'danger')
        
        if execute_query(
            "UPDATE Expedientes SET cuestionario_data = ?, consentimiento_pdf_url = ?, ultima_actualizacion = GETDATE() WHERE expediente_id = ?",
            (new_cuestionario_data_json, consentimiento_pdf_url, expediente['expediente_id'])
        ):
            flash('Expediente actualizado exitosamente.', 'success')
            return redirect(url_for('expediente_detail', paciente_id=paciente_id))
        else:
            flash('Error al actualizar expediente.', 'danger')

    return render_template('expedientes/form.html', 
                           paciente=paciente, 
                           expediente=expediente, 
                           cuestionario_data=cuestionario_data,
                           consentimiento_pdf_url=consentimiento_pdf_url)

@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

# --- Agenda Routes ---
@app.route('/agenda')
@login_required
def agenda_list():
    dentista_id = session.get('dentista_id')
    citas = fetch_all(
        "SELECT A.*, P.nombre as paciente_nombre, P.apellido as paciente_apellido "
        "FROM Agenda A JOIN Pacientes P ON A.paciente_id = P.paciente_id "
        "WHERE A.dentista_id = ? ORDER BY A.fecha_hora DESC",
        (dentista_id,)
    )
    return render_template('agenda/list.html', citas=citas)

@app.route('/agenda/add', methods=['GET', 'POST'])
@login_required
def add_cita():
    dentista_id = session.get('dentista_id')
    pacientes = fetch_all("SELECT paciente_id, nombre, apellido FROM Pacientes WHERE dentista_id = ?", (dentista_id,))
    
    if request.method == 'POST':
        paciente_id = request.form['paciente_id']
        fecha_hora_str = request.form['fecha_hora']
        motivo = request.form['motivo']
        precio = request.form['precio'] if request.form['precio'] else 0.0
        estado = request.form['estado']
        notas = request.form['notas']

        # Combinar la entrada de fecha y hora del formulario
        try:
            fecha_hora = datetime.strptime(fecha_hora_str, '%Y-%m-%dT%H:%M')
        except ValueError:
            flash('Formato de fecha y hora inválido. Usa YYYY-MM-DDTHH:MM', 'danger')
            return render_template('agenda/form.html', pacientes=pacientes)

        if execute_query(
            "INSERT INTO Agenda (paciente_id, dentista_id, fecha_hora, motivo, precio, estado, notas) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (paciente_id, dentista_id, fecha_hora, motivo, precio, estado, notas)
        ):
            flash('Cita agregada exitosamente.', 'success')
            return redirect(url_for('agenda_list'))
        else:
            flash('Error al agregar cita.', 'danger')
    return render_template('agenda/form.html', pacientes=pacientes)


@app.route('/agenda/<int:cita_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_cita(cita_id):
    dentista_id = session.get('dentista_id')
    cita = fetch_one(
        "SELECT A.*, P.nombre as paciente_nombre, P.apellido as paciente_apellido "
        "FROM Agenda A JOIN Pacientes P ON A.paciente_id = P.paciente_id "
        "WHERE A.cita_id = ? AND A.dentista_id = ?",
        (cita_id, dentista_id)
    )
    if not cita:
        flash('Cita no encontrada o no tienes permiso para editarla.', 'danger')
        return redirect(url_for('agenda_list'))

    pacientes = fetch_all("SELECT paciente_id, nombre, apellido FROM Pacientes WHERE dentista_id = ?", (dentista_id,))

    if request.method == 'POST':
        paciente_id = request.form['paciente_id']
        fecha_hora_str = request.form['fecha_hora']
        motivo = request.form['motivo']
        precio = request.form['precio'] if request.form['precio'] else 0.0
        estado = request.form['estado']
        notas = request.form['notas']

        try:
            fecha_hora = datetime.strptime(fecha_hora_str, '%Y-%m-%dT%H:%M')
        except ValueError:
            flash('Formato de fecha y hora inválido. Usa YYYY-MM-DDTHH:MM', 'danger')
            # Mantener los valores del formulario para que el usuario no tenga que rellenar todo de nuevo
            cita['fecha_hora_formatted'] = fecha_hora_str 
            return render_template('agenda/form.html', cita=cita, pacientes=pacientes)

        if execute_query(
            "UPDATE Agenda SET paciente_id = ?, fecha_hora = ?, motivo = ?, precio = ?, estado = ?, notas = ? WHERE cita_id = ? AND dentista_id = ?",
            (paciente_id, fecha_hora, motivo, precio, estado, notas, cita_id, dentista_id)
        ):
            flash('Cita actualizada exitosamente.', 'success')
            return redirect(url_for('agenda_list'))
        else:
            flash('Error al actualizar cita.', 'danger')
    
    # Formatear fecha_hora para la entrada datetime-local
    if cita and cita['fecha_hora']:
        cita['fecha_hora_formatted'] = cita['fecha_hora'].strftime('%Y-%m-%dT%H:%M')
    else:
        cita['fecha_hora_formatted'] = ''

    return render_template('agenda/form.html', cita=cita, pacientes=pacientes)

@app.route('/agenda/<int:cita_id>/delete', methods=['POST'])
@login_required
def delete_cita(cita_id):
    dentista_id = session.get('dentista_id')
    # Las restricciones ON DELETE CASCADE en la base de datos manejarán los registros relacionados
    if execute_query("DELETE FROM Agenda WHERE cita_id = ? AND dentista_id = ?", (cita_id, dentista_id)):
        flash('Cita eliminada exitosamente.', 'success')
    else:
        flash('Error al eliminar cita o no tienes permiso.', 'danger')
    return redirect(url_for('agenda_list'))

# --- Pagos Routes ---
# app.py (Fragmento corregido)

# --- Pagos Routes ---
from datetime import datetime

@app.route('/pagos')
@login_required
def pagos_list():
    dentista_id = session.get('dentista_id')
    pagos = fetch_all(
        "SELECT P.pago_id, P.monto, P.metodo_pago, P.fecha_pago, P.estado, "
        "C.fecha_hora, Pa.paciente_id, Pa.nombre as paciente_nombre, Pa.apellido as paciente_apellido "
        "FROM Pagos P "
        "JOIN Agenda C ON P.cita_id = C.cita_id "
        "JOIN Pacientes Pa ON C.paciente_id = Pa.paciente_id "
        "WHERE C.dentista_id = ? ORDER BY P.fecha_pago DESC",
        (dentista_id,)
    )
    return render_template('pagos/list.html', pagos=pagos)


@app.route('/pagos/<int:pago_id>/estado', methods=['POST'])
@login_required
def actualizar_estado_pago(pago_id):
    dentista_id = session.get('dentista_id')
    nuevo_estado = request.form.get('estado')

    if nuevo_estado not in ['Pendiente', 'Completado', 'Cancelado']:
        flash("Estado inválido.", "warning")
        return redirect(url_for('pagos_list'))

    pago = fetch_one(
        "SELECT P.pago_id FROM Pagos P JOIN Agenda A ON P.cita_id = A.cita_id "
        "WHERE P.pago_id = ? AND A.dentista_id = ?",
        (pago_id, dentista_id)
    )

    if not pago:
        flash("No tienes permiso para modificar este pago.", "danger")
        return redirect(url_for('pagos_list'))

    if nuevo_estado == 'Completado':
        query = "UPDATE Pagos SET estado = ?, fecha_pago = GETDATE() WHERE pago_id = ?"
        params = (nuevo_estado, pago_id)
    else:
        query = "UPDATE Pagos SET estado = ? WHERE pago_id = ?"
        params = (nuevo_estado, pago_id)

    if execute_query(query, params):
        flash("Estado actualizado correctamente.", "success")
    else:
        flash("Error al actualizar el estado.", "danger")

    return redirect(url_for('pagos_list'))


@app.route('/pagos/<int:pago_id>/delete', methods=['POST'])
@login_required
def delete_pago(pago_id):
    dentista_id = session.get('dentista_id')

    pago = fetch_one(
        "SELECT P.pago_id FROM Pagos P JOIN Agenda A ON P.cita_id = A.cita_id "
        "WHERE P.pago_id = ? AND A.dentista_id = ?",
        (pago_id, dentista_id)
    )

    if not pago:
        flash("No tienes permiso para eliminar este pago.", "danger")
        return redirect(url_for('pagos_list'))

    if execute_query("DELETE FROM Pagos WHERE pago_id = ?", (pago_id,)):
        flash("Pago eliminado exitosamente.", "success")
    else:
        flash("Error al eliminar el pago.", "danger")

    return redirect(url_for('pagos_list'))


@app.route('/pagos/add/<int:cita_id>', methods=['GET', 'POST'])
@login_required
def add_pago(cita_id):
    dentista_id = session.get('dentista_id')
    cita = fetch_one(
        "SELECT A.*, P.nombre as paciente_nombre, P.apellido as paciente_apellido "
        "FROM Agenda A JOIN Pacientes P ON A.paciente_id = P.paciente_id "
        "WHERE A.cita_id = ? AND A.dentista_id = ?",
        (cita_id, dentista_id)
    )
    if not cita:
        flash('Cita no encontrada o no tienes permiso para registrar pago.', 'danger')
        return redirect(url_for('agenda_list'))

    if request.method == 'POST':
        monto = request.form['monto']
        metodo_pago = request.form['metodo_pago']

        if execute_query(
            "INSERT INTO Pagos (cita_id, monto, metodo_pago) VALUES (?, ?, ?)",
            (cita_id, monto, metodo_pago)
        ):
            flash('Pago registrado exitosamente.', 'success')
            return redirect(url_for('pagos_list'))
        else:
            flash('Error al registrar pago.', 'danger')

    return render_template('pagos/form.html', cita=cita)


# --- Catálogo Routes ---
@app.route('/catalogo')
@login_required
def catalogo_list():
    dentista_id = session.get('dentista_id')
    search_query = request.args.get('search', '').strip() # Obtener el término de búsqueda

    if search_query:
        # Si hay un término de búsqueda, filtramos por nombre_servicio
        # Usamos LIKE para búsquedas parciales y UPPER/LOWER para hacer la búsqueda insensible a mayúsculas/minúsculas
        query = "SELECT * FROM Catalogo WHERE dentista_id = ? AND UPPER(nombre_servicio) LIKE UPPER(?) ORDER BY nombre_servicio"
        servicios = fetch_all(query, (dentista_id, f'%{search_query}%'))
    else:
        # Si no hay término de búsqueda, mostramos todos los servicios
        query = "SELECT * FROM Catalogo WHERE dentista_id = ? ORDER BY nombre_servicio"
        servicios = fetch_all(query, (dentista_id,))

    return render_template('catalogo/list.html', servicios=servicios, search_query=search_query)

@app.route('/catalogo/add', methods=['GET', 'POST'])
@login_required
def add_servicio():
    if request.method == 'POST':
        dentista_id = session.get('dentista_id')
        nombre_servicio = request.form['nombre_servicio']
        descripcion = request.form['descripcion']
        precio = request.form['precio']

        if execute_query(
            "INSERT INTO Catalogo (dentista_id, nombre_servicio, descripcion, precio) VALUES (?, ?, ?, ?)",
            (dentista_id, nombre_servicio, descripcion, precio)
        ):
            flash('Servicio agregado exitosamente.', 'success')
            return redirect(url_for('catalogo_list'))
        else:
            flash('Error al agregar servicio.', 'danger')
    return render_template('catalogo/form.html')

@app.route('/catalogo/<int:servicio_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_servicio(servicio_id):
    dentista_id = session.get('dentista_id')
    servicio = fetch_one("SELECT * FROM Catalogo WHERE servicio_id = ? AND dentista_id = ?", (servicio_id, dentista_id))
    if not servicio:
        flash('Servicio no encontrado o no tienes permiso para editarlo.', 'danger')
        return redirect(url_for('catalogo_list'))

    if request.method == 'POST':
        nombre_servicio = request.form['nombre_servicio']
        descripcion = request.form['descripcion']
        precio = request.form['precio']

        if execute_query(
            "UPDATE Catalogo SET nombre_servicio = ?, descripcion = ?, precio = ? WHERE servicio_id = ? AND dentista_id = ?",
            (nombre_servicio, descripcion, precio, servicio_id, dentista_id)
        ):
            flash('Servicio actualizado exitosamente.', 'success')
            return redirect(url_for('catalogo_list'))
        else:
            flash('Error al actualizar servicio.', 'danger')
    return render_template('catalogo/form.html', servicio=servicio)

@app.route('/catalogo/<int:servicio_id>/delete', methods=['POST'])
@login_required
def delete_servicio(servicio_id):
    dentista_id = session.get('dentista_id')
    # Las restricciones ON DELETE CASCADE en la base de datos manejarán los registros relacionados si existen
    if execute_query("DELETE FROM Catalogo WHERE servicio_id = ? AND dentista_id = ?", (servicio_id, dentista_id)):
        flash('Servicio eliminado exitosamente.', 'success')
    else:
        flash('Error al eliminar servicio o no tienes permiso.', 'danger')
    return redirect(url_for('catalogo_list'))


if __name__ == '__main__':
    app.run(debug=True) # Establece debug=False en producción

