# app.py - Sistema de Administración Empresarial
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, send_file
import pyodbc
import hashlib
from datetime import datetime, timedelta
import os
from werkzeug.utils import secure_filename
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
import json

app = Flask(__name__)
app.secret_key = 'tu_clave_secreta_aqui'

# Configuración de la base de datos
DATABASE_CONFIG = {
    'server': 'localhost',
    'database': 'EmpresaDB',
    'username': 'tu_usuario',
    'password': 'tu_password',
    'driver': '{ODBC Driver 17 for SQL Server}'
}

# Configuración de archivos
UPLOAD_FOLDER = 'uploads'
ALLOWED_EXTENSIONS = {'txt', 'pdf', 'png', 'jpg', 'jpeg', 'gif', 'doc', 'docx', 'xls', 'xlsx'}

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

# Crear carpetas necesarias
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
for dept in ['empleados', 'eventos', 'documentacion', 'llaves', 'tickets']:
    os.makedirs(os.path.join(UPLOAD_FOLDER, dept), exist_ok=True)

# Función para conectar a la base de datos
def get_db_connection():
    try:
        connection_string = f"""
        DRIVER={DATABASE_CONFIG['driver']};
        SERVER={DATABASE_CONFIG['server']};
        DATABASE={DATABASE_CONFIG['database']};
        UID={DATABASE_CONFIG['username']};
        PWD={DATABASE_CONFIG['password']}
        """
        conn = pyodbc.connect(connection_string)
        return conn
    except Exception as e:
        print(f"Error de conexión: {e}")
        return None

# Función para verificar archivos permitidos
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

# Función para hashear contraseñas
def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()

# Decorador para requerir login
def login_required(f):
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    decorated_function.__name__ = f.__name__
    return decorated_function

# Decorador para verificar departamento
def department_required(departments):
    def decorator(f):
        def decorated_function(*args, **kwargs):
            if 'departamento' not in session or session['departamento'] not in departments:
                flash('No tienes permisos para acceder a esta sección', 'error')
                return redirect(url_for('dashboard'))
            return f(*args, **kwargs)
        decorated_function.__name__ = f.__name__
        return decorated_function
    return decorator

# ================================
# RUTAS PRINCIPALES
# ================================

@app.route('/')
def index():
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        usuario = request.form['usuario']
        password = request.form['password']
        
        conn = get_db_connection()
        if conn:
            cursor = conn.cursor()
            try:
                # Verificar usuario y obtener información del empleado
                query = """
                SELECT u.ID_Usuario, u.Usuario, u.Contraseña, u.ID_Departamento, u.ID_Empleado,
                       e.Nombre, e.Apellido_P, e.Apellido_M, d.Nombre as Departamento,
                       e.JefeInmediato
                FROM Usuarios u 
                JOIN Empleados e ON u.ID_Empleado = e.ID_Empleado
                JOIN Departamentos d ON u.ID_Departamento = d.ID_Departamento
                WHERE u.Usuario = ? AND u.Activo = 1
                """
                cursor.execute(query, (usuario,))
                user = cursor.fetchone()
                
                if user and user[2] == hash_password(password):
                    session['user_id'] = user[0]
                    session['usuario'] = user[1]
                    session['empleado_id'] = user[4]
                    session['nombre_completo'] = f"{user[5]} {user[6]} {user[7]}"
                    session['departamento'] = user[8]
                    session['departamento_id'] = user[3]
                    session['jefe_inmediato'] = user[9]
                    
                    flash(f'Bienvenido {session["nombre_completo"]}', 'success')
                    return redirect(url_for('dashboard'))
                else:
                    flash('Usuario o contraseña incorrectos', 'error')
            except Exception as e:
                flash(f'Error en el login: {str(e)}', 'error')
            finally:
                conn.close()
    
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('Sesión cerrada correctamente', 'success')
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    conn = get_db_connection()
    stats = {}
    
    if conn:
        cursor = conn.cursor()
        try:
            # Estadísticas básicas
            cursor.execute("SELECT COUNT(*) FROM Empleados WHERE Activo = 1")
            stats['empleados_activos'] = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM Departamentos WHERE Estatus = 1")
            stats['departamentos_activos'] = cursor.fetchone()[0]
            
            # Eventos próximos
            cursor.execute("""
                SELECT TOP 5 Nombre_Evento, Fecha_Inicio, Ubicacion 
                FROM Eventos 
                WHERE Fecha_Inicio >= GETDATE() AND Estado != 'Cancelado'
                ORDER BY Fecha_Inicio
            """)
            stats['proximos_eventos'] = cursor.fetchall()
            
            # Tickets pendientes (si es del departamento de sistemas)
            if session.get('departamento') == 'Sistemas':
                cursor.execute("""
                    SELECT COUNT(*) FROM InventarioTI 
                    WHERE Estado = 'Mantenimiento'
                """)
                stats['tickets_pendientes'] = cursor.fetchone()[0]
                
        except Exception as e:
            flash(f'Error cargando estadísticas: {str(e)}', 'error')
        finally:
            conn.close()
    
    return render_template('dashboard.html', stats=stats)

# ================================
# MÓDULO EMPLEADOS
# ================================

@app.route('/empleados')
@login_required
def empleados():
    conn = get_db_connection()
    empleados_list = []
    
    if conn:
        cursor = conn.cursor()
        try:
            query = """
            SELECT e.ID_Empleado, e.Nombre, e.Apellido_P, e.Apellido_M,
                   d.Nombre as Departamento, e.Email, e.Telefono, e.Activo,
                   e.Fecha_Ingreso, j.Nombre + ' ' + j.Apellido_P as JefeInmediato
            FROM Empleados e
            JOIN Departamentos d ON e.ID_Departamento = d.ID_Departamento
            LEFT JOIN Empleados j ON e.JefeInmediato = j.ID_Empleado
            ORDER BY e.Nombre
            """
            cursor.execute(query)
            empleados_list = cursor.fetchall()
        except Exception as e:
            flash(f'Error cargando empleados: {str(e)}', 'error')
        finally:
            conn.close()
    
    return render_template('empleados/lista.html', empleados=empleados_list)

@app.route('/empleados/agregar', methods=['GET', 'POST'])
@login_required
@department_required(['Recursos Humanos', 'Gerencia'])
def agregar_empleado():
    if request.method == 'POST':
        conn = get_db_connection()
        if conn:
            cursor = conn.cursor()
            try:
                # Generar ID automático
                cursor.execute("SELECT MAX(CAST(SUBSTRING(ID_Empleado, 4, 10) AS INT)) FROM Empleados WHERE ID_Empleado LIKE 'EMP%'")
                max_id = cursor.fetchone()[0] or 0
                nuevo_id = f"EMP{max_id + 1:04d}"
                
                # Insertar empleado
                query = """
                INSERT INTO Empleados (ID_Empleado, Nombre, Apellido_P, Apellido_M, 
                                     Email, Telefono, ID_Departamento, JefeInmediato)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """
                cursor.execute(query, (
                    nuevo_id,
                    request.form['nombre'],
                    request.form['apellido_p'],
                    request.form['apellido_m'],
                    request.form['email'],
                    request.form['telefono'],
                    request.form['departamento'],
                    request.form['jefe_inmediato'] if request.form['jefe_inmediato'] else None
                ))
                
                # Crear usuario automáticamente
                usuario = request.form['nombre'].lower() + request.form['apellido_p'].lower()
                password_default = "123456"  # Cambiar en producción
                
                cursor.execute("SELECT MAX(CAST(SUBSTRING(ID_Usuario, 4, 10) AS INT)) FROM Usuarios WHERE ID_Usuario LIKE 'USR%'")
                max_user_id = cursor.fetchone()[0] or 0
                nuevo_user_id = f"USR{max_user_id + 1:04d}"
                
                user_query = """
                INSERT INTO Usuarios (ID_Usuario, Usuario, Contraseña, ID_Departamento, 
                                    ID_Empleado, JefeInmediato)
                VALUES (?, ?, ?, ?, ?, ?)
                """
                cursor.execute(user_query, (
                    nuevo_user_id,
                    usuario,
                    hash_password(password_default),
                    request.form['departamento'],
                    nuevo_id,
                    request.form['jefe_inmediato'] if request.form['jefe_inmediato'] else None
                ))
                
                conn.commit()
                flash('Empleado agregado exitosamente', 'success')
                return redirect(url_for('empleados'))
                
            except Exception as e:
                conn.rollback()
                flash(f'Error agregando empleado: {str(e)}', 'error')
            finally:
                conn.close()
    
    # Obtener departamentos y jefes para el formulario
    conn = get_db_connection()
    departamentos = []
    jefes = []
    
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT ID_Departamento, Nombre FROM Departamentos WHERE Estatus = 1")
            departamentos = cursor.fetchall()
            
            cursor.execute("""
                SELECT ID_Empleado, Nombre + ' ' + Apellido_P as NombreCompleto 
                FROM Empleados WHERE Activo = 1
            """)
            jefes = cursor.fetchall()
        except Exception as e:
            flash(f'Error cargando datos: {str(e)}', 'error')
        finally:
            conn.close()
    
    return render_template('empleados/agregar.html', departamentos=departamentos, jefes=jefes)

@app.route('/empleados/<empleado_id>')
@login_required
def ver_empleado(empleado_id):
    conn = get_db_connection()
    empleado = None
    documentos = []
    
    if conn:
        cursor = conn.cursor()
        try:
            # Información del empleado
            query = """
            SELECT e.*, d.Nombre as Departamento, j.Nombre + ' ' + j.Apellido_P as JefeInmediato
            FROM Empleados e
            JOIN Departamentos d ON e.ID_Departamento = d.ID_Departamento
            LEFT JOIN Empleados j ON e.JefeInmediato = j.ID_Empleado
            WHERE e.ID_Empleado = ?
            """
            cursor.execute(query, (empleado_id,))
            empleado = cursor.fetchone()
            
            # Documentos de RH
            cursor.execute("""
                SELECT Tipo_Expediente, Descripcion, Fecha_Evento, Documento_Anexo
                FROM RecursosHumanos 
                WHERE ID_Empleado = ?
                ORDER BY Fecha_Evento DESC
            """, (empleado_id,))
            documentos = cursor.fetchall()
            
        except Exception as e:
            flash(f'Error cargando empleado: {str(e)}', 'error')
        finally:
            conn.close()
    
    return render_template('empleados/perfil.html', empleado=empleado, documentos=documentos)

# ================================
# MÓDULO RECURSOS HUMANOS
# ================================

@app.route('/rh')
@login_required
@department_required(['Recursos Humanos'])
def recursos_humanos():
    return render_template('rh/dashboard.html')

@app.route('/rh/documentos/<empleado_id>', methods=['GET', 'POST'])
@login_required
@department_required(['Recursos Humanos'])
def rh_documentos(empleado_id):
    if request.method == 'POST':
        conn = get_db_connection()
        if conn:
            cursor = conn.cursor()
            try:
                # Manejar archivo subido
                archivo = None
                if 'documento' in request.files:
                    file = request.files['documento']
                    if file and file.filename and allowed_file(file.filename):
                        filename = secure_filename(file.filename)
                        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_")
                        filename = timestamp + filename
                        file_path = os.path.join(app.config['UPLOAD_FOLDER'], 'empleados', filename)
                        file.save(file_path)
                        archivo = filename
                
                # Generar ID
                cursor.execute("SELECT MAX(CAST(SUBSTRING(ID_RH, 3, 10) AS INT)) FROM RecursosHumanos WHERE ID_RH LIKE 'RH%'")
                max_id = cursor.fetchone()[0] or 0
                nuevo_id = f"RH{max_id + 1:04d}"
                
                # Insertar documento
                query = """
                INSERT INTO RecursosHumanos (ID_RH, ID_Empleado, Tipo_Expediente, 
                                           Descripcion, Fecha_Evento, Documento_Anexo, ID_Responsable)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """
                cursor.execute(query, (
                    nuevo_id,
                    empleado_id,
                    request.form['tipo_expediente'],
                    request.form['descripcion'],
                    request.form['fecha_evento'],
                    archivo or 'Sin documento',
                    session['empleado_id']
                ))
                
                conn.commit()
                flash('Documento agregado exitosamente', 'success')
                
            except Exception as e:
                conn.rollback()
                flash(f'Error agregando documento: {str(e)}', 'error')
            finally:
                conn.close()
    
    return render_template('rh/documentos.html', empleado_id=empleado_id)

# ================================
# MÓDULO EVENTOS
# ================================

@app.route('/eventos')
@login_required
def eventos():
    conn = get_db_connection()
    eventos_list = []
    
    if conn:
        cursor = conn.cursor()
        try:
            query = """
            SELECT e.*, emp.Nombre + ' ' + emp.Apellido_P as Responsable
            FROM Eventos e
            JOIN Empleados emp ON e.ID_Responsable = emp.ID_Empleado
            WHERE e.Fecha_Inicio >= DATEADD(day, -30, GETDATE())
            ORDER BY e.Fecha_Inicio DESC
            """
            cursor.execute(query)
            eventos_list = cursor.fetchall()
        except Exception as e:
            flash(f'Error cargando eventos: {str(e)}', 'error')
        finally:
            conn.close()
    
    return render_template('eventos/lista.html', eventos=eventos_list)

@app.route('/eventos/agregar', methods=['GET', 'POST'])
@login_required
def agregar_evento():
    if request.method == 'POST':
        conn = get_db_connection()
        if conn:
            cursor = conn.cursor()
            try:
                # Generar ID
                cursor.execute("SELECT MAX(CAST(SUBSTRING(ID_Evento, 4, 10) AS INT)) FROM Eventos WHERE ID_Evento LIKE 'EVT%'")
                max_id = cursor.fetchone()[0] or 0
                nuevo_id = f"EVT{max_id + 1:04d}"
                
                query = """
                INSERT INTO Eventos (ID_Evento, Nombre_Evento, Descripcion, Fecha_Inicio, 
                                   Fecha_Fin, Ubicacion, ID_Responsable, Presupuesto, Tipo_Evento)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
                cursor.execute(query, (
                    nuevo_id,
                    request.form['nombre_evento'],
                    request.form['descripcion'],
                    request.form['fecha_inicio'],
                    request.form['fecha_fin'],
                    request.form['ubicacion'],
                    request.form['responsable'],
                    float(request.form['presupuesto']),
                    request.form['tipo_evento']
                ))
                
                conn.commit()
                flash('Evento creado exitosamente', 'success')
                return redirect(url_for('eventos'))
                
            except Exception as e:
                conn.rollback()
                flash(f'Error creando evento: {str(e)}', 'error')
            finally:
                conn.close()
    
    # Obtener empleados para responsables
    conn = get_db_connection()
    empleados = []
    
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute("""
                SELECT ID_Empleado, Nombre + ' ' + Apellido_P as NombreCompleto 
                FROM Empleados WHERE Activo = 1
            """)
            empleados = cursor.fetchall()
        except Exception as e:
            flash(f'Error cargando empleados: {str(e)}', 'error')
        finally:
            conn.close()
    
    return render_template('eventos/agregar.html', empleados=empleados)

# ================================
# MÓDULO SISTEMAS - TICKETS
# ================================

@app.route('/sistemas')
@login_required
@department_required(['Sistemas'])
def sistemas():
    return render_template('sistemas/dashboard.html')

@app.route('/sistemas/tickets')
@login_required
def sistemas_tickets():
    conn = get_db_connection()
    tickets = []
    
    if conn:
        cursor = conn.cursor()
        try:
            # Usar InventarioTI como sistema de tickets básico
            query = """
            SELECT i.ID_Activo, i.Tipo_Activo, i.Estado, i.Ubicacion, 
                   i.Observaciones, e.Nombre + ' ' + e.Apellido_P as Usuario,
                   i.Fecha_Adquisicion
            FROM InventarioTI i
            LEFT JOIN Empleados e ON i.Usuario_Asignado = e.ID_Empleado
            WHERE i.Estado IN ('Mantenimiento', 'Disponible')
            ORDER BY i.Fecha_Adquisicion DESC
            """
            cursor.execute(query)
            tickets = cursor.fetchall()
        except Exception as e:
            flash(f'Error cargando tickets: {str(e)}', 'error')
        finally:
            conn.close()
    
    return render_template('sistemas/tickets.html', tickets=tickets)

@app.route('/sistemas/inventario_ti')
@login_required
@department_required(['Sistemas'])
def inventario_ti():
    conn = get_db_connection()
    inventario = []
    
    if conn:
        cursor = conn.cursor()
        try:
            query = """
            SELECT i.*, e.Nombre + ' ' + e.Apellido_P as Usuario_Nombre
            FROM InventarioTI i
            LEFT JOIN Empleados e ON i.Usuario_Asignado = e.ID_Empleado
            ORDER BY i.Fecha_Adquisicion DESC
            """
            cursor.execute(query)
            inventario = cursor.fetchall()
        except Exception as e:
            flash(f'Error cargando inventario TI: {str(e)}', 'error')
        finally:
            conn.close()
    
    return render_template('sistemas/inventario_ti.html', inventario=inventario)

# Continúa con más módulos...

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)