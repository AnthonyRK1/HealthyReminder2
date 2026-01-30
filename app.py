from flask import Flask, render_template, request, redirect, url_for, session, flash, send_from_directory
from datetime import datetime
from functools import wraps
import pyodbc
import bcrypt
import os
import json
from werkzeug.utils import secure_filename
import re  # <-- agregado para validaciones de texto/email



DATABASE_CONFIG = {
    'driver': '{ODBC Driver 17 for SQL Server}',
    'server': 'HUAWEI-D15\\SQLEXPRESS',
    'database': 'HealthyReminder',
    'trusted_connection': 'yes',
    'encrypt': 'no',
    'TrustServerCertificate': 'yes'
}

SECRET_KEY = 'clave_secreta_super_segura'

UPLOAD_FOLDER = 'uploads'
ALLOWED_EXTENSIONS = {'pdf'}

# Límites generales
MAX_NAME_LENGTH = 50
MAX_EMAIL_LENGTH = 30
MAX_PHONE_LENGTH = 15
MAX_NOTAS_LENGTH = 1000
MAX_DIRECCION_LENGTH = 255
MAX_DESCRIPCION_LENGTH = 500
MAX_SERVICIO_NAME_LENGTH = 150
MAX_SEARCH_LENGTH = 100

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

if not os.path.exists(UPLOAD_FOLDER):
    os.makedirs(UPLOAD_FOLDER)


# FUNCIONES DE VALIDACIÓN

def validate_text(value, field_label, required=True, max_length=255, pattern=None):
    """
    Valida un campo de texto generico:
    - requerido u opcional
    - longitud máxima
    - patrón opcional (regex) para caracteres válidos
    """
    if value is None:
        value = ''
    value = value.strip()

    if required and not value:
        raise ValueError(f"El campo {field_label} es obligatorio.")

    if value and len(value) > max_length:
        raise ValueError(f"El campo {field_label} no puede superar {max_length} caracteres.")

    if pattern and value and not re.match(pattern, value):
        raise ValueError(f"El campo {field_label} contiene caracteres inválidos.")

    return value


def validate_email(value, field_label="Email", required=True):
    value = validate_text(value, field_label, required=required, max_length=MAX_EMAIL_LENGTH)
    if value:
        # Regex simple para email
        pattern = r'^[^@\s]+@[^@\s]+\.[^@\s]+$'
        if not re.match(pattern, value):
            raise ValueError("Formato de email inválido.")
    return value


def validate_phone(value, field_label="Teléfono", required=False):
    value = validate_text(value, field_label, required=required, max_length=MAX_PHONE_LENGTH)
    if value:
        # Acepta números, espacios, +, -, paréntesis
        pattern = r'^[0-9+\-\s()]+$'
        if not re.match(pattern, value):
            raise ValueError("El teléfono contiene caracteres inválidos.")
    return value


def validate_numeric(value, field_label="Valor", required=True, min_value=None, max_value=None):
    """
    Valida que un campo sea numérico (float) y opcionalmente dentro de un rango.
    """
    if value is None:
        value = ''
    value = value.strip()

    if required and not value:
        raise ValueError(f"El campo {field_label} es obligatorio.")

    if not value:
        return 0.0

    try:
        number = float(value)
    except ValueError:
        raise ValueError(f"El campo {field_label} debe ser numérico.")

    if min_value is not None and number < min_value:
        raise ValueError(f"El campo {field_label} debe ser mayor o igual a {min_value}.")

    if max_value is not None and number > max_value:
        raise ValueError(f"El campo {field_label} debe ser menor o igual a {max_value}.")

    return number


def validate_date_string(value, field_label="Fecha", fmt="%Y-%m-%d", allow_future=True):
    """
    Valida una fecha en formato string. Devuelve datetime.date si es válida.
    """
    if not value:
        return None
    try:
        dt = datetime.strptime(value, fmt).date()
    except ValueError:
        raise ValueError(f"Formato de {field_label} inválido. Usa el formato {fmt}.")
    today = datetime.now().date()
    # Ejemplo: fecha de nacimiento no puede ser futura
    if not allow_future and dt > today:
        raise ValueError(f"La {field_label} no puede ser una fecha futura.")
    # Límite de años para evitar errores (ejemplo: más de 120 años atrás)
    if (today.year - dt.year) > 120:
        raise ValueError(f"La {field_label} es demasiado antigua.")
    return dt


def validate_datetime_string(value, field_label="Fecha y hora", fmt="%Y-%m-%dT%H:%M"):
    """
    Valida un datetime-local (por ejemplo, input type datetime-local).
    """
    if not value:
        raise ValueError(f"El campo {field_label} es obligatorio.")
    try:
        dt = datetime.strptime(value, fmt)
    except ValueError:
        raise ValueError(f"Formato de {field_label} inválido. Usa YYYY-MM-DDTHH:MM.")
    return dt


def validate_choice(value, choices, field_label="Valor"):
    """
    Valida que un valor esté dentro de una lista de opciones permitidas.
    """
    if value not in choices:
        raise ValueError(f"{field_label} inválido.")
    return value


# ==========================
# FUNCIONES DE DB
# ==========================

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
        print(">> CONECTANDO A:", conn_str)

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

# ==========================
# RUTAS
# ==========================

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
        email = request.form.get('email', '')
        password = request.form.get('password', '')

        try:
            email = validate_email(email, "Email", required=True)
            password = validate_text(password, "Contraseña", required=True, max_length=128)
        except ValueError as e:
            flash(str(e), 'danger')
            return render_template('auth/login.html')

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
        nombre = request.form.get('nombre', '')
        apellido = request.form.get('apellido', '')
        email = request.form.get('email', '')
        telefono = request.form.get('telefono', '')
        password = request.form.get('password', '')

        try:
            nombre = validate_text(
                nombre, "Nombre", required=True,
                max_length=MAX_NAME_LENGTH,
                pattern=r'^[A-Za-zÁÉÍÓÚáéíóúñÑ\s]+$'
            )
            apellido = validate_text(
                apellido, "Apellido", required=True,
                max_length=MAX_NAME_LENGTH,
                pattern=r'^[A-Za-zÁÉÍÓÚáéíóúñÑ\s]+$'
            )
            email = validate_email(email, "Email", required=True)
            telefono = validate_phone(telefono, "Teléfono", required=False)
            password = validate_text(password, "Contraseña", required=True, max_length=128)
            if len(password) < 6:
                raise ValueError("La contraseña debe tener al menos 6 caracteres.")
        except ValueError as e:
            flash(str(e), 'danger')
            return render_template('auth/register.html',
                                   nombre=nombre,
                                   apellido=apellido,
                                   email=email,
                                   telefono=telefono)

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
            nombre = request.form.get('nombre', '')
            apellido = request.form.get('apellido', '')
            fecha_nacimiento_str = request.form.get('fecha_nacimiento', '')
            sexo = request.form.get('sexo', '')
            email = request.form.get('email', '')
            telefono = request.form.get('telefono', '')
            notas = request.form.get('notas', '')
            # Nuevos campos de dirección
            estado = request.form.get('estado', '')
            municipio_alcaldia = request.form.get('municipio_alcaldia', '')
            colonia_localidad = request.form.get('colonia_localidad', '')
            codigo_postal = request.form.get('codigo_postal', '')
            direccion_completa = request.form.get('direccion_completa', '')

            try:
                nombre = validate_text(
                    nombre, "Nombre", required=True,
                    max_length=MAX_NAME_LENGTH,
                    pattern=r'^[A-Za-zÁÉÍÓÚáéíóúñÑ\s]+$'
                )
                apellido = validate_text(
                    apellido, "Apellido", required=True,
                    max_length=MAX_NAME_LENGTH,
                    pattern=r'^[A-Za-zÁÉÍÓÚáéíóúñÑ\s]+$'
                )
                # Sexo: Validamos opciones completas
                if sexo:
                    sexo = validate_choice(sexo, ['Masculino', 'Femenino', 'Otro'], "Sexo")
                email = validate_email(email, "Email", required=False)
                telefono = validate_phone(telefono, "Teléfono", required=False)
                notas = validate_text(notas, "Notas", required=False, max_length=MAX_NOTAS_LENGTH)
                estado = validate_text(estado, "Estado", required=False, max_length=MAX_DIRECCION_LENGTH)
                municipio_alcaldia = validate_text(municipio_alcaldia, "Municipio/Alcaldía", required=False, max_length=MAX_DIRECCION_LENGTH)
                colonia_localidad = validate_text(colonia_localidad, "Colonia/Localidad", required=False, max_length=MAX_DIRECCION_LENGTH)
                codigo_postal = validate_text(codigo_postal, "Código Postal", required=False, max_length=10,
                                              pattern=r'^[0-9]{4,10}$')
                direccion_completa = validate_text(direccion_completa, "Dirección completa", required=False,
                                                   max_length=MAX_DIRECCION_LENGTH)

                fecha_nacimiento = None
                if fecha_nacimiento_str:
                    fecha_nacimiento = validate_date_string(fecha_nacimiento_str, "Fecha de nacimiento",
                                                            fmt="%Y-%m-%d", allow_future=False)
            except ValueError as e:
                flash(str(e), 'danger')
                return render_template('pacientes/form.html')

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
            nombre = request.form.get('nombre', '')
            apellido = request.form.get('apellido', '')
            fecha_nacimiento_str = request.form.get('fecha_nacimiento', '')
            sexo = request.form.get('sexo', '')
            email = request.form.get('email', '')
            telefono = request.form.get('telefono', '')
            notas = request.form.get('notas', '')
            # Nuevos campos de dirección
            estado = request.form.get('estado', '')
            municipio_alcaldia = request.form.get('municipio_alcaldia', '')
            colonia_localidad = request.form.get('colonia_localidad', '')
            codigo_postal = request.form.get('codigo_postal', '')
            direccion_completa = request.form.get('direccion_completa', '')

            try:
                nombre = validate_text(
                    nombre, "Nombre", required=True,
                    max_length=MAX_NAME_LENGTH,
                    pattern=r'^[A-Za-zÁÉÍÓÚáéíóúñÑ\s]+$'
                )
                apellido = validate_text(
                    apellido, "Apellido", required=True,
                    max_length=MAX_NAME_LENGTH,
                    pattern=r'^[A-Za-zÁÉÍÓÚáéíóúñÑ\s]+$'
                )
                # Validación de sexo con los valores completos
                if sexo:
                    sexo = validate_choice(sexo, ['Masculino', 'Femenino', 'Otro'], "Sexo")
                email = validate_email(email, "Email", required=False)
                telefono = validate_phone(telefono, "Teléfono", required=False)
                notas = validate_text(notas, "Notas", required=False, max_length=MAX_NOTAS_LENGTH)
                estado = validate_text(estado, "Estado", required=False, max_length=MAX_DIRECCION_LENGTH)
                municipio_alcaldia = validate_text(municipio_alcaldia, "Municipio/Alcaldía", required=False, max_length=MAX_DIRECCION_LENGTH)
                colonia_localidad = validate_text(colonia_localidad, "Colonia/Localidad", required=False, max_length=MAX_DIRECCION_LENGTH)
                codigo_postal = validate_text(codigo_postal, "Código Postal", required=False, max_length=10,
                                              pattern=r'^[0-9]{4,10}$')
                direccion_completa = validate_text(direccion_completa, "Dirección completa", required=False,
                                                   max_length=MAX_DIRECCION_LENGTH)

                fecha_nacimiento = None
                if fecha_nacimiento_str:
                    fecha_nacimiento = validate_date_string(fecha_nacimiento_str, "Fecha de nacimiento",
                                                            fmt="%Y-%m-%d", allow_future=False)
            except ValueError as e:
                flash(str(e), 'danger')
                return render_template('pacientes/form.html', paciente=paciente)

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

        # Validar longitud máxima de cada campo del cuestionario
        try:
            for key, value in form_data.items():
                if value:
                    form_data[key] = validate_text(value, key.replace('_', ' ').capitalize(),
                                                   required=False, max_length=MAX_NOTAS_LENGTH)
        except ValueError as e:
            flash(str(e), 'danger')
            return render_template('expedientes/form.html',
                                   paciente=paciente,
                                   expediente=expediente,
                                   cuestionario_data=cuestionario_data,
                                   consentimiento_pdf_url=consentimiento_pdf_url)
        
        new_cuestionario_data_json = json.dumps(form_data, ensure_ascii=False)

        if 'consentimiento_pdf' in request.files:
            file = request.files['consentimiento_pdf']
            if file and file.filename != '':
                if allowed_file(file.filename):
                    filename = secure_filename(file.filename)
                    paciente_folder = os.path.join(app.config['UPLOAD_FOLDER'], str(paciente_id))
                    if not os.path.exists(paciente_folder):
                        os.makedirs(paciente_folder)
                    
                    filepath = os.path.join(paciente_folder, filename)
                    file.save(filepath)
                    consentimiento_pdf_url = url_for('uploaded_file', filename=f'{paciente_id}/{filename}')
                    flash('Archivo PDF subido exitosamente.', 'info')
                else:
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
        paciente_id_str = request.form.get('paciente_id', '')
        fecha_hora_str = request.form.get('fecha_hora', '')
        motivo = request.form.get('motivo', '')
        precio_str = request.form.get('precio', '')
        estado = request.form.get('estado', '')
        notas = request.form.get('notas', '')

        try:
            # Validar paciente pertenece al dentista
            if not paciente_id_str.isdigit():
                raise ValueError("Paciente inválido.")
            paciente_id = int(paciente_id_str)
            paciente_check = fetch_one(
                "SELECT paciente_id FROM Pacientes WHERE paciente_id = ? AND dentista_id = ?",
                (paciente_id, dentista_id)
            )
            if not paciente_check:
                raise ValueError("Paciente no encontrado o no pertenece a tu cuenta.")

            fecha_hora = validate_datetime_string(fecha_hora_str, "Fecha y hora")
            motivo = validate_text(motivo, "Motivo", required=True, max_length=255)
            notas = validate_text(notas, "Notas", required=False, max_length=MAX_NOTAS_LENGTH)
            precio = validate_numeric(precio_str, "Precio", required=False, min_value=0)
            
            # Validación de estado
            if estado:
                estado = validate_choice(estado, ['Programada', 'Completada', 'Cancelada'], "Estado")
        
        except ValueError as e:
            flash(str(e), 'danger')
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
        paciente_id_str = request.form.get('paciente_id', '')
        fecha_hora_str = request.form.get('fecha_hora', '')
        motivo = request.form.get('motivo', '')
        precio_str = request.form.get('precio', '')
        estado = request.form.get('estado', '')
        notas = request.form.get('notas', '')

        try:
            if not paciente_id_str.isdigit():
                raise ValueError("Paciente inválido.")
            paciente_id = int(paciente_id_str)
            paciente_check = fetch_one(
                "SELECT paciente_id FROM Pacientes WHERE paciente_id = ? AND dentista_id = ?",
                (paciente_id, dentista_id)
            )
            if not paciente_check:
                raise ValueError("Paciente no encontrado o no pertenece a tu cuenta.")

            fecha_hora = validate_datetime_string(fecha_hora_str, "Fecha y hora")
            motivo = validate_text(motivo, "Motivo", required=True, max_length=255)
            notas = validate_text(notas, "Notas", required=False, max_length=MAX_NOTAS_LENGTH)
            precio = validate_numeric(precio_str, "Precio", required=False, min_value=0)

            # Validación de estado
            if estado:
                estado = validate_choice(estado, ['Programada', 'Completada', 'Cancelada'], "Estado")

        except ValueError as e:
            flash(str(e), 'danger')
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

from datetime import datetime



























# --- Pagos Routes ---

# --- Pagos Routes ---

@app.route('/pagos')
@login_required
def pagos_list():
    dentista_id = session.get('dentista_id')
    pagos = fetch_all(
        '''
        SELECT P.pago_id, P.monto, P.metodo_pago, P.fecha_pago, P.estado,
               C.fecha_hora, Pa.paciente_id,
               Pa.nombre AS paciente_nombre, Pa.apellido AS paciente_apellido
        FROM Pagos P
        JOIN Agenda C ON P.cita_id = C.cita_id
        JOIN Pacientes Pa ON C.paciente_id = Pa.paciente_id
        WHERE C.dentista_id = ?
        ORDER BY P.fecha_pago DESC
        ''',
        (dentista_id,)
    )

    print(f"Pagos encontrados: {len(pagos)}")
    return render_template('pagos/list.html', pagos=pagos)


@app.route('/pagos/<int:pago_id>/estado', methods=['POST'])
@login_required
def actualizar_estado_pago(pago_id):
    dentista_id = session.get('dentista_id')
    nuevo_estado = request.form.get('estado')

    nuevo_estado = validate_choice(
        nuevo_estado,
        ['Pendiente', 'Completado', 'Cancelado'],
        "Estado"
    )

    pago = fetch_one(
        '''
        SELECT P.pago_id
        FROM Pagos P
        JOIN Agenda A ON P.cita_id = A.cita_id
        WHERE P.pago_id = ? AND A.dentista_id = ?
        ''',
        (pago_id, dentista_id)
    )

    if not pago:
        flash("No tienes permiso para modificar este pago.", "danger")
        return redirect(url_for('pagos_list'))

    if nuevo_estado == 'Completado':
        query = 'UPDATE Pagos SET estado = ?, fecha_pago = GETDATE() WHERE pago_id = ?'
        params = (nuevo_estado, pago_id)
    else:
        query = 'UPDATE Pagos SET estado = ? WHERE pago_id = ?'
        params = (nuevo_estado, pago_id)

    execute_query(query, params)
    flash("Estado actualizado correctamente.", "success")
    return redirect(url_for('pagos_list'))


@app.route('/pagos/<int:pago_id>/delete', methods=['POST'])
@login_required
def delete_pago(pago_id):
    dentista_id = session.get('dentista_id')

    pago = fetch_one(
        '''
        SELECT P.pago_id
        FROM Pagos P
        JOIN Agenda A ON P.cita_id = A.cita_id
        WHERE P.pago_id = ? AND A.dentista_id = ?
        ''',
        (pago_id, dentista_id)
    )

    if not pago:
        flash("No tienes permiso para eliminar este pago.", "danger")
        return redirect(url_for('pagos_list'))

    execute_query('DELETE FROM Pagos WHERE pago_id = ?', (pago_id,))
    flash("Pago eliminado exitosamente.", "success")
    return redirect(url_for('pagos_list'))


@app.route('/pagos/add/<int:cita_id>', methods=['GET', 'POST'])
@login_required
def add_pago(cita_id):
    dentista_id = session.get('dentista_id')

    # 1. Verifica que la cita existe y pertenece al dentista
    cita = fetch_one(
        '''
        SELECT A.*, P.nombre AS paciente_nombre, P.apellido AS paciente_apellido
        FROM Agenda A
        JOIN Pacientes P ON A.paciente_id = P.paciente_id
        WHERE A.cita_id = ? AND A.dentista_id = ?
        ''',
        (cita_id, dentista_id)
    )

    if not cita:
        flash('La cita no existe o no pertenece a tu cuenta.', 'danger')
        return redirect(url_for('agenda_list'))

    # 2. POST: registrar pago
    if request.method == 'POST':
        monto = request.form.get('monto', '').strip()
        metodo_pago = request.form.get('metodo_pago', '').strip()

        if not monto or not metodo_pago:
            flash('Debe ingresar monto y método de pago.', 'danger')
            return render_template('pagos/form.html', cita=cita)

        # Validación de monto numérico
        try:
            monto_float = float(monto)
        except:
            flash('Monto inválido.', 'danger')
            return render_template('pagos/form.html', cita=cita)

        # Inserta el pago (FIX)
        success = execute_query(
            '''
            INSERT INTO Pagos (cita_id, monto, metodo_pago, estado, fecha_pago)
            VALUES (?, ?, ?, ?, GETDATE())
            ''',
            (cita_id, monto_float, metodo_pago, 'Completado')
        )

        if success:
            flash('Pago registrado exitosamente.', 'success')
            return redirect(url_for('pagos_list'))
        else:
            flash('Error al registrar el pago (verifique la base de datos).', 'danger')

    return render_template('pagos/form.html', cita=cita)






























# --- Catálogo Routes ---
@app.route('/catalogo')
@login_required
def catalogo_list():
    dentista_id = session.get('dentista_id')
    search_query = request.args.get('search', '').strip() # Obtener el término de búsqueda

    # Validar búsqueda
    if search_query:
        try:
            search_query = validate_text(search_query, "Búsqueda", required=False,
                                         max_length=MAX_SEARCH_LENGTH,
                                         pattern=r'^[\w\sÁÉÍÓÚáéíóúñÑ.,-]*$')
        except ValueError as e:
            flash(str(e), 'warning')
            search_query = ''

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
        nombre_servicio = request.form.get('nombre_servicio', '')
        descripcion = request.form.get('descripcion', '')
        precio_str = request.form.get('precio', '')

        try:
            nombre_servicio = validate_text(
                nombre_servicio, "Nombre del servicio", required=True,
                max_length=MAX_SERVICIO_NAME_LENGTH,
                pattern=r'^[\w\sÁÉÍÓÚáéíóúñÑ.,-]+$'
            )
            descripcion = validate_text(
                descripcion, "Descripción", required=False,
                max_length=MAX_DESCRIPCION_LENGTH
            )
            precio = validate_numeric(precio_str, "Precio", required=True, min_value=0)
        except ValueError as e:
            flash(str(e), 'danger')
            return render_template('catalogo/form.html')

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
        nombre_servicio = request.form.get('nombre_servicio', '')
        descripcion = request.form.get('descripcion', '')
        precio_str = request.form.get('precio', '')

        try:
            nombre_servicio = validate_text(
                nombre_servicio, "Nombre del servicio", required=True,
                max_length=MAX_SERVICIO_NAME_LENGTH,
                pattern=r'^[\w\sÁÉÍÓÚáéíóúñÑ.,-]+$'
            )
            descripcion = validate_text(
                descripcion, "Descripción", required=False,
                max_length=MAX_DESCRIPCION_LENGTH
            )
            precio = validate_numeric(precio_str, "Precio", required=True, min_value=0)
        except ValueError as e:
            flash(str(e), 'danger')
            return render_template('catalogo/form.html', servicio=servicio)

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
