import sqlite3
import os
from datetime import datetime
from flask import Flask, render_template, request, url_for, redirect, session, flash, g
from werkzeug.security import generate_password_hash, check_password_hash 

# -----------------
# 1) CONFIGURACIÓN INICIAL
# -----------------
app = Flask(__name__)
# ¡IMPORTANTE! Cambia esta clave secreta por seguridad
app.secret_key = 'clave_secreta_super_segura_debes_cambiarla' 
DATABASE = 'tareas.db' # Nombre del archivo de base de datos SQLite3

# -----------------
# Funciones de Conexión a DB
# -----------------

def get_db():
    # Establece la conexión a la base de datos
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row # Permite acceder a las columnas por nombre
    return db

@app.teardown_appcontext
def close_connection(exception):
    # Cierra la conexión a la DB
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db():
    # Inicializa las tablas de la DB
    with app.app_context():
        db = get_db()
        # Abre el archivo schema.sql para crear las tablas
        with app.open_resource('schema.sql', mode='r') as f:
            db.cursor().executescript(f.read())
        db.commit()

# -----------------
# Funciones de Autenticación
# -----------------

@app.before_request
def load_logged_in_user():
    # Carga el usuario logueado antes de cada solicitud y lo guarda en g.user
    user_id = session.get('user_id')

    if user_id is None:
        g.user = None
    else:
        g.user = get_db().execute(
            'SELECT * FROM users WHERE id = ?', (user_id,)
        ).fetchone()

def login_required(view):
    # Decorador para proteger rutas (solo usuarios logueados)
    def wrapped_view(*args, **kwargs):
        if g.user is None:
            flash('Debes iniciar sesión para acceder a esta sección.', 'warning')
            return redirect(url_for('login'))
        return view(*args, **kwargs)
    
    wrapped_view.__name__ = view.__name__
    return wrapped_view

# -----------------
# 2) AUTENTICACIÓN: Rutas
# -----------------

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        db = get_db()
        error = None

        if not username or not password:
            error = 'Nombre de usuario y contraseña son requeridos.'
        
        # Validación: Revisar si el usuario ya existe
        elif db.execute('SELECT id FROM users WHERE username = ?', (username,)).fetchone() is not None:
            error = f"El usuario {username} ya está registrado."

        if error is None:
            # Almacenar la contraseña hasheada
            password_hash = generate_password_hash(password)
            db.execute(
                'INSERT INTO users (username, password_hash) VALUES (?, ?)',
                (username, password_hash)
            )
            db.commit()
            flash('✅ Registro exitoso. ¡Ahora puedes iniciar sesión!', 'success')
            return redirect(url_for('login'))
        
        flash(error, 'danger')

    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    # Redirigir a /dashboard si el usuario ya está logueado
    if g.user:
        return redirect(url_for('dashboard'))
    
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        db = get_db()
        error = None
        
        user = db.execute(
            'SELECT * FROM users WHERE username = ?', (username,)
        ).fetchone()

        if user is None:
            error = '❌ Nombre de usuario incorrecto.'
        # Verificar contraseñas
        elif not check_password_hash(user['password_hash'], password):
            error = '❌ Contraseña incorrecta.'

        if error is None:
            # Inicio de sesión exitoso
            session.clear()
            session['user_id'] = user['id']
            flash(f'👋 ¡Bienvenido, {user["username"]}!', 'success')
            return redirect(url_for('dashboard'))

        flash(error, 'danger')

    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('🚪 Has cerrado sesión exitosamente.', 'info')
    return redirect(url_for('index'))

# -----------------
# 3) GESTIÓN DE TAREAS: Rutas (CRUD)
# -----------------

@app.route('/')
def index():
    # Muestra todas las tareas almacenadas (ruta principal /)
    db = get_db()
    tasks = db.execute('''
        SELECT t.id, t.title, t.description, t.completed, u.username as author 
        FROM tasks t
        JOIN users u ON t.user_id = u.id
        ORDER BY t.created_at DESC
    ''').fetchall()
    
    return render_template('index.html', tasks=tasks)

@app.route('/dashboard')
@login_required # Accesible solo si el usuario ha iniciado sesión
def dashboard():
    # Muestra las tareas SOLO del usuario logueado
    db = get_db()
    user_id = g.user['id']
    tasks = db.execute(
        'SELECT id, title, description, completed FROM tasks WHERE user_id = ? ORDER BY created_at DESC',
        (user_id,)
    ).fetchall()
    return render_template('dashboard.html', tasks=tasks)

@app.route('/create', methods=['GET', 'POST'])
@login_required
def create_task():
    # Crear nuevas tareas
    if request.method == 'POST':
        title = request.form['title']
        description = request.form['description']
        user_id = g.user['id']
        error = None

        if not title:
            error = 'El título es obligatorio.'

        if error is None:
            db = get_db()
            db.execute(
                'INSERT INTO tasks (title, description, user_id) VALUES (?, ?, ?)',
                (title, description, user_id)
            )
            db.commit()
            flash('✨ Tarea creada exitosamente!', 'success')
            return redirect(url_for('dashboard'))
        
        flash(error, 'danger')
    
    return render_template('create_edit_task.html', task=None)

@app.route('/<int:task_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_task(task_id):
    # Editar tareas
    db = get_db()
    # Asegura que el usuario solo edite sus propias tareas
    task = db.execute('SELECT * FROM tasks WHERE id = ? AND user_id = ?', (task_id, g.user['id'])).fetchone()

    if task is None:
        flash('Tarea no encontrada o no tienes permiso.', 'danger')
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        title = request.form['title']
        description = request.form['description']
        # Si el checkbox está marcado, request.form.get('completed') es 'on', de lo contrario es None
        completed = request.form.get('completed') == 'on' 
        error = None

        if not title:
            error = 'El título es obligatorio.'

        if error is None:
            db.execute(
                'UPDATE tasks SET title = ?, description = ?, completed = ? WHERE id = ?',
                (title, description, completed, task_id)
            )
            db.commit()
            flash('📝 Tarea actualizada correctamente.', 'info')
            return redirect(url_for('dashboard'))
        
        flash(error, 'danger')

    return render_template('create_edit_task.html', task=task)

@app.route('/<int:task_id>/delete', methods=['POST'])
@login_required
def delete_task(task_id):
    # Eliminar tareas
    db = get_db()
    # Borra solo si la tarea pertenece al usuario logueado
    db.execute('DELETE FROM tasks WHERE id = ? AND user_id = ?', (task_id, g.user['id']))
    db.commit()
    flash('🗑️ Tarea eliminada permanentemente.', 'warning')
    return redirect(url_for('dashboard'))

@app.route('/<int:task_id>/toggle', methods=['POST'])
@login_required
def toggle_task(task_id):
    # Marcar como completada/pendiente
    db = get_db()
    task = db.execute('SELECT completed FROM tasks WHERE id = ? AND user_id = ?', (task_id, g.user['id'])).fetchone()

    if task is None:
        flash('Tarea no encontrada o no tienes permiso.', 'danger')
    else:
        new_status = not task['completed']
        db.execute('UPDATE tasks SET completed = ? WHERE id = ?', (new_status, task_id))
        db.commit()
        if new_status:
             flash('✅ ¡Tarea completada! Bien hecho.', 'success')
        else:
             flash('🔄 Tarea marcada como pendiente.', 'secondary')
             
    return redirect(url_for('dashboard'))

if __name__ == '__main__':
    # ⬇️ Bloque de ejecución: crea la DB si no existe ⬇️
    if not os.path.exists(DATABASE):
        init_db()
        print("Base de Datos 'tareas.db' creada e inicializada.")
    
    app.run(debug=True)