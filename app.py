# app.py - Sistema de Administración Empresarial Completo
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, send_file
import pyodbc
import os
from werkzeug.utils import secure_filename
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
import json
import logging
from datetime import datetime, timedelta
import pandas as pd
from io import BytesIO
import zipfile

# Importar configuraciones
from config import *

app = Flask(__name__)
app.secret_key = Config.SECRET_KEY
app.permanent_session_lifetime = Config.PERMANENT_SESSION_LIFETIME

# Configurar logging
logger = configurar_logging()

# Crear carpetas necesarias
folders_to_create = [
    UPLOAD_CONFIG['upload_folder'],
    'logs', 'backups', 'temp',
    os.path.join(UPLOAD_CONFIG['upload_folder'], 'empleados'),
    os.path.join(UPLOAD_CONFIG['upload_folder'], 'eventos'),
    os.path.join(UPLOAD_CONFIG['upload_folder'], 'documentacion'),
    os.path.join(UPLOAD_CONFIG['upload_folder'], 'llaves'),
    os.path.join(UPLOAD_CONFIG['upload_folder'], 'tickets'),
    os.path.join(UPLOAD_CONFIG['upload_folder'], 'sistemas'),
    os.path.join(UPLOAD_CONFIG['upload_folder'], 'marketing'),
    os.path.join(UPLOAD_CONFIG['upload_folder'], 'contaduria'),
    os.path.join(UPLOAD_CONFIG['upload_folder'], 'maquinaria')
]

for folder in folders_to_create:
    os.makedirs(folder, exist_ok=True)

app.config['UPLOAD_FOLDER'] = UPLOAD_CONFIG['upload_folder']
app.config['MAX_CONTENT_LENGTH'] = UPLOAD_CONFIG['max_file_size']

# Función para verificar archivos permitidos
def allowed_file(filename, modulo='general'):
    if not filename or '.' not in filename:
        return False
    return validar_extension_archivo(filename, modulo)

# Decorador para requerir login
def login_required(f):
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Debes iniciar sesión para acceder', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    decorated_function.__name__ = f.__name__
    return decorated_function

# Decorador para verificar permisos de departamento
def department_required(departments):
    def decorator(f):
        def decorated_function(*args, **kwargs):
            if not session.get('departamento') or session['departamento'] not in departments:
                flash('No tienes permisos para acceder a esta sección', 'error')
                return redirect(url_for('dashboard'))
            return f(*args, **kwargs)
        decorated_function.__name__ = f.__name__
        return decorated_function
    return decorator

# Decorador para verificar permisos específicos
def permission_required(permission):
    def decorator(f):
        def decorated_function(*args, **kwargs):
            if not tiene_permiso(session.get('departamento'), permission):
                flash('No tienes permisos para realizar esta acción', 'error')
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
        usuario = request.form.get('usuario', '').strip()
        password = request.form.get('password', '')
        
        if not usuario or not password:
            flash('Por favor ingresa usuario y contraseña', 'error')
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
            SELECT e.*, d.Nombre as Departamento, 
                   ISNULL(j.Nombre + ' ' + j.Apellido_P, 'Sin asignar') as JefeInmediato,
                   DATEDIFF(day, e.Fecha_Ingreso, GETDATE()) as DiasEmpresa
            FROM Empleados e
            JOIN Departamentos d ON e.ID_Departamento = d.ID_Departamento
            LEFT JOIN Empleados j ON e.JefeInmediato = j.ID_Empleado
            WHERE e.ID_Empleado = ?
            """
            cursor.execute(query, (empleado_id,))
            empleado = cursor.fetchone()
            
            if not empleado:
                flash('Empleado no encontrado', 'error')
                return redirect(url_for('empleados'))
            
            # Documentos de RH (solo si tiene permisos)
            if session.get('departamento') in ['Recursos Humanos', 'Gerencia'] or session.get('empleado_id') == empleado_id:
                cursor.execute("""
                    SELECT Tipo_Expediente, Descripcion, Fecha_Evento, Documento_Anexo, Estado
                    FROM RecursosHumanos 
                    WHERE ID_Empleado = ?
                    ORDER BY Fecha_Evento DESC
                """, (empleado_id,))
                documentos = cursor.fetchall()
            
        except Exception as e:
            flash(f'Error cargando empleado: {str(e)}', 'error')
            logger.error(f"Error viendo empleado {empleado_id}: {e}")
        finally:
            conn.close()
    
    return render_template('empleados/perfil.html', empleado=empleado, documentos=documentos)

@app.route('/empleados/toggle_status', methods=['POST'])
@login_required
@permission_required('puede_editar_empleados')
def toggle_empleado_status():
    try:
        data = request.get_json()
        empleado_id = data.get('empleado_id')
        new_status = data.get('new_status')
        
        conn = get_db_connection()
        if conn:
            cursor = conn.cursor()
            cursor.execute("UPDATE Empleados SET Activo = ? WHERE ID_Empleado = ?", (new_status, empleado_id))
            cursor.execute("UPDATE Usuarios SET Activo = ? WHERE ID_Empleado = ?", (new_status, empleado_id))
            conn.commit()
            conn.close()
            
            logger.info(f"Estado de empleado {empleado_id} cambiado a {new_status} por {session.get('usuario')}")
            return jsonify({'success': True})
        
    except Exception as e:
        logger.error(f"Error cambiando estado de empleado: {e}")
    
    return jsonify({'success': False})

# ================================
# MÓDULO RECURSOS HUMANOS
# ================================

@app.route('/rh')
@login_required
@department_required(['Recursos Humanos'])
def recursos_humanos():
    conn = get_db_connection()
    stats = {}
    
    if conn:
        cursor = conn.cursor()
        try:
            # Estadísticas de RH
            cursor.execute("SELECT COUNT(*) FROM Empleados WHERE Activo = 1")
            stats['empleados_activos'] = cursor.fetchone()[0]
            
            cursor.execute("""
                SELECT COUNT(*) FROM RecursosHumanos 
                WHERE MONTH(Fecha_Evento) = MONTH(GETDATE()) 
                AND YEAR(Fecha_Evento) = YEAR(GETDATE())
            """)
            stats['documentos_mes'] = cursor.fetchone()[0]
            
            cursor.execute("""
                SELECT Tipo_Expediente, COUNT(*) as Total
                FROM RecursosHumanos
                WHERE YEAR(Fecha_Evento) = YEAR(GETDATE())
                GROUP BY Tipo_Expediente
                ORDER BY Total DESC
            """)
            stats['tipos_expediente'] = cursor.fetchall()
            
        except Exception as e:
            flash(f'Error cargando estadísticas RH: {str(e)}', 'error')
        finally:
            conn.close()
    
    return render_template('rh/dashboard.html', stats=stats)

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
                    if file and file.filename and allowed_file(file.filename, 'empleados'):
                        filename = secure_filename(file.filename)
                        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_")
                        filename = f"{empleado_id}_{timestamp}{filename}"
                        file_path = os.path.join(app.config['UPLOAD_FOLDER'], 'empleados', filename)
                        file.save(file_path)
                        archivo = filename
                
                # Generar ID
                nuevo_id = generar_id_siguiente('RecursosHumanos', 'RH', cursor)
                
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
                logger.info(f"Documento RH agregado para empleado {empleado_id} por {session.get('usuario')}")
                
            except Exception as e:
                conn.rollback()
                flash(f'Error agregando documento: {str(e)}', 'error')
                logger.error(f"Error agregando documento RH: {e}")
            finally:
                conn.close()
    
    # Obtener información del empleado
    conn = get_db_connection()
    empleado = None
    documentos = []
    
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute("""
                SELECT Nombre, Apellido_P, Apellido_M, Email 
                FROM Empleados WHERE ID_Empleado = ?
            """, (empleado_id,))
            empleado = cursor.fetchone()
            
            cursor.execute("""
                SELECT rh.*, e.Nombre + ' ' + e.Apellido_P as Responsable
                FROM RecursosHumanos rh
                JOIN Empleados e ON rh.ID_Responsable = e.ID_Empleado
                WHERE rh.ID_Empleado = ?
                ORDER BY rh.Fecha_Evento DESC
            """, (empleado_id,))
            documentos = cursor.fetchall()
            
        except Exception as e:
            flash(f'Error cargando datos: {str(e)}', 'error')
        finally:
            conn.close()
    
    return render_template('rh/documentos.html', empleado_id=empleado_id, empleado=empleado, documentos=documentos)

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
            WHERE e.Fecha_Inicio >= DATEADD(day, -90, GETDATE())
            ORDER BY e.Fecha_Inicio DESC
            """
            cursor.execute(query)
            eventos_list = cursor.fetchall()
        except Exception as e:
            flash(f'Error cargando eventos: {str(e)}', 'error')
            logger.error(f"Error en eventos: {e}")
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
                # Validar fechas
                fecha_inicio = datetime.strptime(request.form['fecha_inicio'], '%Y-%m-%dT%H:%M')
                fecha_fin = datetime.strptime(request.form['fecha_fin'], '%Y-%m-%dT%H:%M')
                
                if fecha_fin <= fecha_inicio:
                    flash('La fecha de fin debe ser posterior a la fecha de inicio', 'error')
                    return render_template('eventos/agregar.html')
                
                # Generar ID
                nuevo_id = generar_id_siguiente('Eventos', 'EVT', cursor)
                
                query = """
                INSERT INTO Eventos (ID_Evento, Nombre_Evento, Descripcion, Fecha_Inicio, 
                                   Fecha_Fin, Ubicacion, ID_Responsable, Presupuesto, Tipo_Evento)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
                cursor.execute(query, (
                    nuevo_id,
                    request.form['nombre_evento'],
                    request.form['descripcion'],
                    fecha_inicio,
                    fecha_fin,
                    request.form['ubicacion'],
                    request.form['responsable'],
                    float(request.form['presupuesto']) if request.form['presupuesto'] else 0.0,
                    request.form['tipo_evento']
                ))
                
                conn.commit()
                flash('Evento creado exitosamente', 'success')
                logger.info(f"Evento creado: {nuevo_id} por {session.get('usuario')}")
                return redirect(url_for('eventos'))
                
            except ValueError as e:
                flash('Error en el formato de fecha u hora', 'error')
            except Exception as e:
                conn.rollback()
                flash(f'Error creando evento: {str(e)}', 'error')
                logger.error(f"Error creando evento: {e}")
            finally:
                conn.close()
    
    # Obtener empleados para responsables
    conn = get_db_connection()
    empleados = []
    
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute("""
                SELECT e.ID_Empleado, e.Nombre + ' ' + e.Apellido_P + ' (' + d.Nombre + ')' as NombreCompleto 
                FROM Empleados e
                JOIN Departamentos d ON e.ID_Departamento = d.ID_Departamento
                WHERE e.Activo = 1
                ORDER BY e.Nombre
            """)
            empleados = cursor.fetchall()
        except Exception as e:
            flash(f'Error cargando empleados: {str(e)}', 'error')
        finally:
            conn.close()
    
    return render_template('eventos/agregar.html', empleados=empleados)

# ================================
# MÓDULO SISTEMAS
# ================================

@app.route('/sistemas')
@login_required
@department_required(['Sistemas'])
def sistemas():
    conn = get_db_connection()
    stats = {}
    
    if conn:
        cursor = conn.cursor()
        try:
            # Estadísticas de sistemas
            cursor.execute("SELECT COUNT(*) FROM InventarioTI WHERE Estado = 'Activo'")
            stats['equipos_activos'] = cursor.fetchone()[0]
            
            cursor.execute("SELECT COUNT(*) FROM InventarioTI WHERE Estado = 'Mantenimiento'")
            stats['equipos_mantenimiento'] = cursor.fetchone()[0]
            
            cursor.execute("""
                SELECT Tipo_Activo, COUNT(*) as Total
                FROM InventarioTI
                GROUP BY Tipo_Activo
                ORDER BY Total DESC
            """)
            stats['tipos_equipo'] = cursor.fetchall()
            
        except Exception as e:
            flash(f'Error cargando estadísticas de sistemas: {str(e)}', 'error')
        finally:
            conn.close()
    
    return render_template('sistemas/dashboard.html', stats=stats)

@app.route('/sistemas/tickets')
@login_required
@department_required(['Sistemas'])
def sistemas_tickets():
    conn = get_db_connection()
    tickets = []
    
    if conn:
        cursor = conn.cursor()
        try:
            # Usar InventarioTI como sistema básico de tickets
            query = """
            SELECT i.ID_Activo, i.Tipo_Activo, i.Estado, i.Ubicacion, 
                   i.Observaciones, ISNULL(e.Nombre + ' ' + e.Apellido_P, 'Sin asignar') as Usuario,
                   i.Fecha_Adquisicion as Fecha_Reporte
            FROM InventarioTI i
            LEFT JOIN Empleados e ON i.Usuario_Asignado = e.ID_Empleado
            WHERE i.Estado IN ('Mantenimiento', 'Baja')
            ORDER BY i.Fecha_Adquisicion DESC
            """
            cursor.execute(query)
            tickets = cursor.fetchall()
        except Exception as e:
            flash(f'Error cargando tickets: {str(e)}', 'error')
            logger.error(f"Error en tickets: {e}")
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
            SELECT i.*, ISNULL(e.Nombre + ' ' + e.Apellido_P, 'Sin asignar') as Usuario_Nombre,
                   d.Nombre as Departamento_Usuario
            FROM InventarioTI i
            LEFT JOIN Empleados e ON i.Usuario_Asignado = e.ID_Empleado
            LEFT JOIN Departamentos d ON e.ID_Departamento = d.ID_Departamento
            ORDER BY i.Fecha_Adquisicion DESC
            """
            cursor.execute(query)
            inventario = cursor.fetchall()
        except Exception as e:
            flash(f'Error cargando inventario TI: {str(e)}', 'error')
            logger.error(f"Error en inventario TI: {e}")
        finally:
            conn.close()
    
    return render_template('sistemas/inventario_ti.html', inventario=inventario)

@app.route('/sistemas/inventario_ti/agregar', methods=['GET', 'POST'])
@login_required
@department_required(['Sistemas'])
def agregar_inventario_ti():
    if request.method == 'POST':
        conn = get_db_connection()
        if conn:
            cursor = conn.cursor()
            try:
                # Generar ID
                nuevo_id = generar_id_siguiente('InventarioTI', 'TI', cursor)
                
                query = """
                INSERT INTO InventarioTI (ID_Activo, Tipo_Activo, Marca, Modelo, Numero_Serie, 
                                        Codigo_Interno, Sistema_Operativo, Fecha_Adquisicion, 
                                        Estado, Ubicacion, Usuario_Asignado, ID_Almacen, Observaciones)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
                
                cursor.execute(query, (
                    nuevo_id,
                    request.form['tipo_activo'],
                    request.form['marca'],
                    request.form['modelo'],
                    request.form.get('numero_serie'),
                    request.form['codigo_interno'],
                    request.form.get('sistema_operativo', 'No aplica'),
                    request.form['fecha_adquisicion'],
                    request.form['estado'],
                    request.form['ubicacion'],
                    request.form['usuario_asignado'] if request.form['usuario_asignado'] else None,
                    'ALM002',  # Almacén TI por defecto
                    request.form.get('observaciones', 'Sin observaciones')
                ))
                
                conn.commit()
                flash('Equipo agregado al inventario exitosamente', 'success')
                logger.info(f"Equipo TI agregado: {nuevo_id} por {session.get('usuario')}")
                return redirect(url_for('inventario_ti'))
                
            except Exception as e:
                conn.rollback()
                flash(f'Error agregando equipo: {str(e)}', 'error')
                logger.error(f"Error agregando equipo TI: {e}")
            finally:
                conn.close()
    
    # Obtener datos para el formulario
    conn = get_db_connection()
    empleados = []
    
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute("""
                SELECT e.ID_Empleado, e.Nombre + ' ' + e.Apellido_P + ' (' + d.Nombre + ')' as NombreCompleto 
                FROM Empleados e
                JOIN Departamentos d ON e.ID_Departamento = d.ID_Departamento
                WHERE e.Activo = 1
                ORDER BY e.Nombre
            """)
            empleados = cursor.fetchall()
        except Exception as e:
            flash(f'Error cargando empleados: {str(e)}', 'error')
        finally:
            conn.close()
    
    return render_template('sistemas/agregar_inventario.html', empleados=empleados)

# ================================
# RUTAS DE UTILIDADES Y APIs
# ================================

@app.route('/api/empleados/buscar')
@login_required
def api_buscar_empleados():
    query = request.args.get('q', '').strip()
    if len(query) < 2:
        return jsonify([])
    
    conn = get_db_connection()
    empleados = []
    
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute("""
                SELECT TOP 10 ID_Empleado, Nombre + ' ' + Apellido_P as NombreCompleto
                FROM Empleados 
                WHERE (Nombre LIKE ? OR Apellido_P LIKE ? OR Email LIKE ?) 
                AND Activo = 1
                ORDER BY Nombre
            """, (f'%{query}%', f'%{query}%', f'%{query}%'))
            
            empleados = [{'id': row[0], 'nombre': row[1]} for row in cursor.fetchall()]
        except Exception as e:
            logger.error(f"Error en búsqueda de empleados: {e}")
        finally:
            conn.close()
    
    return jsonify(empleados)

@app.route('/download/<path:filename>')
@login_required
def download_file(filename):
    try:
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        if os.path.exists(file_path):
            return send_file(file_path, as_attachment=True)
        else:
            flash('Archivo no encontrado', 'error')
            return redirect(url_for('dashboard'))
    except Exception as e:
        flash(f'Error descargando archivo: {str(e)}', 'error')
        return redirect(url_for('dashboard'))

@app.route('/mi_perfil')
@login_required
def mi_perfil():
    conn = get_db_connection()
    empleado = None
    
    if conn:
        cursor = conn.cursor()
        try:
            query = """
            SELECT e.*, d.Nombre as Departamento, 
                   ISNULL(j.Nombre + ' ' + j.Apellido_P, 'Sin asignar') as JefeInmediato
            FROM Empleados e
            JOIN Departamentos d ON e.ID_Departamento = d.ID_Departamento
            LEFT JOIN Empleados j ON e.JefeInmediato = j.ID_Empleado
            WHERE e.ID_Empleado = ?
            """
            cursor.execute(query, (session['empleado_id'],))
            empleado = cursor.fetchone()
            
        except Exception as e:
            flash(f'Error cargando perfil: {str(e)}', 'error')
        finally:
            conn.close()
    
    return render_template('empleados/mi_perfil.html', empleado=empleado)

# ================================
# MANEJO DE ERRORES
# ================================

@app.errorhandler(404)
def not_found_error(error):
    return render_template('errors/404.html'), 404

@app.errorhandler(403)
def forbidden_error(error):
    return render_template('errors/403.html'), 403

@app.errorhandler(500)
def internal_error(error):
    logger.error(f"Error interno: {error}")
    return render_template('errors/500.html'), 500

# ================================
# FUNCIONES DE CONTEXTO
# ================================

@app.context_processor
def utility_processor():
    return dict(
        formatear_fecha=formatear_fecha,
        formatear_fecha_hora=formatear_fecha_hora,
        calcular_edad=calcular_edad,
        datetime=datetime,
        len=len,
        str=str
    )

# ================================
# INICIALIZACIÓN DE LA APLICACIÓN
# ================================

def create_app():
    """Función factory para crear la aplicación"""
    logger.info("Iniciando Sistema de Administración Empresarial")
    return app

if __name__ == '__main__':
    # Verificar conexión a la base de datos al inicio
    conn = get_db_connection()
    if conn:
        logger.info("✅ Conexión a base de datos exitosa")
        conn.close()
        
        # Ejecutar la aplicación
        app.run(debug=True, host='0.0.0.0', port=5000)
    else:
        logger.error("❌ No se pudo conectar a la base de datos")
        print("Error: No se pudo conectar a la base de datos. Verifica la configuración en config.py")template('login.html')
        
        conn = get_db_connection()
        if conn:
            cursor = conn.cursor()
            try:
                # Verificar usuario y obtener información completa
                query = """
                SELECT u.ID_Usuario, u.Usuario, u.Contraseña, u.ID_Departamento, u.ID_Empleado,
                       e.Nombre, e.Apellido_P, e.Apellido_M, d.Nombre as Departamento,
                       e.JefeInmediato, e.Activo, u.Activo as Usuario_Activo
                FROM Usuarios u 
                JOIN Empleados e ON u.ID_Empleado = e.ID_Empleado
                JOIN Departamentos d ON u.ID_Departamento = d.ID_Departamento
                WHERE u.Usuario = ?
                """
                cursor.execute(query, (usuario,))
                user = cursor.fetchone()
                
                if not user:
                    flash('Usuario no encontrado', 'error')
                    logger.warning(f"Intento de login con usuario inexistente: {usuario}")
                    return render_template('login.html')
                
                if not user[11]:  # Usuario_Activo
                    flash('Usuario desactivado. Contacta al administrador', 'error')
                    logger.warning(f"Intento de login con usuario desactivado: {usuario}")
                    return render_template('login.html')
                
                if not user[10]:  # Empleado activo
                    flash('Empleado inactivo. Contacta a Recursos Humanos', 'error')
                    logger.warning(f"Intento de login con empleado inactivo: {usuario}")
                    return render_template('login.html')
                
                # Verificar contraseña
                if user[2] == hash_password(password):
                    # Login exitoso
                    session.permanent = True
                    session['user_id'] = user[0]
                    session['usuario'] = user[1]
                    session['empleado_id'] = user[4]
                    session['nombre_completo'] = f"{user[5]} {user[6]} {user[7] or ''}".strip()
                    session['departamento'] = user[8]
                    session['departamento_id'] = user[3]
                    session['jefe_inmediato'] = user[9]
                    session['login_time'] = datetime.now().isoformat()
                    
                    # Log del login exitoso
                    logger.info(f"Login exitoso - Usuario: {usuario}, Departamento: {user[8]}")
                    
                    flash(f'¡Bienvenido {session["nombre_completo"]}!', 'success')
                    return redirect(url_for('dashboard'))
                else:
                    flash('Contraseña incorrecta', 'error')
                    logger.warning(f"Contraseña incorrecta para usuario: {usuario}")
                    
            except Exception as e:
                flash(f'Error en el sistema: {str(e)}', 'error')
                logger.error(f"Error en login: {e}")
            finally:
                conn.close()
        else:
            flash('Error de conexión con la base de datos', 'error')
            logger.error("Error de conexión en login")
    
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    usuario = session.get('usuario', 'Desconocido')
    logger.info(f"Logout - Usuario: {usuario}")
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
            
            # Eventos próximos (próximos 30 días)
            cursor.execute("""
                SELECT TOP 5 Nombre_Evento, Fecha_Inicio, Ubicacion 
                FROM Eventos 
                WHERE Fecha_Inicio BETWEEN GETDATE() AND DATEADD(day, 30, GETDATE())
                AND Estado != 'Cancelado'
                ORDER BY Fecha_Inicio
            """)
            stats['proximos_eventos'] = cursor.fetchall()
            
            # Estadísticas específicas por departamento
            if session.get('departamento') == 'Sistemas':
                cursor.execute("SELECT COUNT(*) FROM InventarioTI WHERE Estado = 'Mantenimiento'")
                stats['tickets_pendientes'] = cursor.fetchone()[0]
                
                cursor.execute("SELECT COUNT(*) FROM InventarioTI WHERE Estado = 'Activo'")
                stats['equipos_activos'] = cursor.fetchone()[0]
                
            elif session.get('departamento') == 'Recursos Humanos':
                cursor.execute("""
                    SELECT COUNT(*) FROM RecursosHumanos 
                    WHERE MONTH(Fecha_Evento) = MONTH(GETDATE()) 
                    AND YEAR(Fecha_Evento) = YEAR(GETDATE())
                """)
                stats['documentos_mes'] = cursor.fetchone()[0]
                
            elif session.get('departamento') == 'Compras':
                cursor.execute("SELECT COUNT(*) FROM Compras WHERE Estado = 'Pendiente'")
                stats['compras_pendientes'] = cursor.fetchone()[0]
                
            elif session.get('departamento') == 'Marketing':
                cursor.execute("SELECT COUNT(*) FROM Campañas WHERE Estado = 'Activa'")
                stats['campanas_activas'] = cursor.fetchone()[0]
                
            # Actividad reciente del usuario
            cursor.execute("""
                SELECT TOP 5 'Login' as Actividad, GETDATE() as Fecha, 'Sistema' as Modulo
                UNION ALL
                SELECT TOP 3 'Evento creado' as Actividad, Fecha_Inicio as Fecha, 'Eventos' as Modulo
                FROM Eventos 
                WHERE ID_Responsable = ?
                ORDER BY Fecha DESC
            """, (session.get('empleado_id'),))
            stats['actividad_reciente'] = cursor.fetchall()
                
        except Exception as e:
            flash(f'Error cargando estadísticas: {str(e)}', 'error')
            logger.error(f"Error en dashboard: {e}")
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
                   e.Fecha_Ingreso, ISNULL(j.Nombre + ' ' + j.Apellido_P, 'Sin asignar') as JefeInmediato,
                   e.EquipoComputo, e.Red
            FROM Empleados e
            JOIN Departamentos d ON e.ID_Departamento = d.ID_Departamento
            LEFT JOIN Empleados j ON e.JefeInmediato = j.ID_Empleado
            ORDER BY e.Nombre, e.Apellido_P
            """
            cursor.execute(query)
            empleados_list = cursor.fetchall()
        except Exception as e:
            flash(f'Error cargando empleados: {str(e)}', 'error')
            logger.error(f"Error en empleados: {e}")
        finally:
            conn.close()
    
    return render_template('empleados/lista.html', empleados=empleados_list)

@app.route('/empleados/agregar', methods=['GET', 'POST'])
@login_required
@permission_required('puede_editar_empleados')
def agregar_empleado():
    if request.method == 'POST':
        conn = get_db_connection()
        if conn:
            cursor = conn.cursor()
            try:
                # Generar ID automático
                nuevo_id = generar_id_siguiente('Empleados', 'EMP', cursor)
                
                # Insertar empleado
                query = """
                INSERT INTO Empleados (ID_Empleado, Nombre, Apellido_P, Apellido_M, 
                                     Email, Telefono, ID_Departamento, JefeInmediato,
                                     EquipoComputo, Red)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
                cursor.execute(query, (
                    nuevo_id,
                    request.form['nombre'].strip(),
                    request.form['apellido_p'].strip(),
                    request.form['apellido_m'].strip(),
                    request.form['email'].strip(),
                    request.form['telefono'].strip(),
                    request.form['departamento'],
                    request.form['jefe_inmediato'] if request.form['jefe_inmediato'] else None,
                    request.form.get('equipo_computo', 'No asignado'),
                    request.form.get('red', 'Red_General')
                ))
                
                # Crear usuario automáticamente
                nombre_usuario = (request.form['nombre'].lower().replace(' ', '') + 
                                request.form['apellido_p'].lower().replace(' ', ''))[:20]
                password_default = "temp123"  # Contraseña temporal
                
                nuevo_user_id = generar_id_siguiente('Usuarios', 'USR', cursor)
                
                user_query = """
                INSERT INTO Usuarios (ID_Usuario, Usuario, Contraseña, ID_Departamento, 
                                    ID_Empleado, JefeInmediato, Descripcion_Accesos)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """
                cursor.execute(user_query, (
                    nuevo_user_id,
                    nombre_usuario,
                    hash_password(password_default),
                    request.form['departamento'],
                    nuevo_id,
                    request.form['jefe_inmediato'] if request.form['jefe_inmediato'] else None,
                    f"Usuario {request.form['nombre']} {request.form['apellido_p']}"
                ))
                
                conn.commit()
                flash(f'Empleado agregado exitosamente. Usuario: {nombre_usuario}, Contraseña temporal: {password_default}', 'success')
                logger.info(f"Empleado agregado: {nuevo_id} por {session.get('usuario')}")
                return redirect(url_for('empleados'))
                
            except Exception as e:
                conn.rollback()
                flash(f'Error agregando empleado: {str(e)}', 'error')
                logger.error(f"Error agregando empleado: {e}")
            finally:
                conn.close()
    
    # Obtener departamentos y jefes para el formulario
    conn = get_db_connection()
    departamentos = []
    jefes = []
    
    if conn:
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT ID_Departamento, Nombre FROM Departamentos WHERE Estatus = 1 ORDER BY Nombre")
            departamentos = cursor.fetchall()
            
            cursor.execute("""
                SELECT e.ID_Empleado, e.Nombre + ' ' + e.Apellido_P + ' (' + d.Nombre + ')' as NombreCompleto 
                FROM Empleados e
                JOIN Departamentos d ON e.ID_Departamento = d.ID_Departamento
                WHERE e.Activo = 1
                ORDER BY e.Nombre
            """)
            jefes = cursor.fetchall()
        except Exception as e:
            flash(f'Error cargando datos: {str(e)}', 'error')
            logger.error(f"Error cargando datos para agregar empleado: {e}")
        finally:
            conn.close()
    
    return render_# app.py - Sistema de Administración Empresarial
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