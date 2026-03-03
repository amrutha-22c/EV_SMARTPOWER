from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify
import sqlite3
import os
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta, date, time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(APP_DIR, 'database.db')

app = Flask(__name__)
app.secret_key = 'change_this_secret_in_production'

def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    if not os.path.exists(DB_PATH):
        conn = get_db_connection()
        cur = conn.cursor()
        # Create tables
        cur.executescript('''
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL
        );

        CREATE TABLE locations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL
        );

        CREATE TABLE bays (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            location_id INTEGER,
            bay_name TEXT,
            connector_type TEXT,
            power_rating REAL,
            status TEXT,
            FOREIGN KEY(location_id) REFERENCES locations(id)
        );

        CREATE TABLE bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            bay_id INTEGER,
            date TEXT,
            start_time TEXT,
            duration INTEGER,
            vehicle_type TEXT,
            cost REAL,
            status TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id),
            FOREIGN KEY(bay_id) REFERENCES bays(id)
        );
        ''')
        conn.commit()
        seed_data(conn)
        conn.close()

def seed_data(conn):
    cur = conn.cursor()
    # Seed some locations
    locations = ['Downtown Charging Hub', 'Mall EV Station', 'Cityside Parking']
    for loc in locations:
        cur.execute('INSERT INTO locations (name) VALUES (?)', (loc,))

    # Seed bays for each location
    connectors = [
        ('A1','CCS2',50,'AVAILABLE'),
        ('A2','CHAdeMO',50,'AVAILABLE'),
        ('A3','AC Type-2',7.2,'AVAILABLE'),
        ('A4','Bharat AC',3.3,'AVAILABLE'),
        ('B1','CCS2',120,'AVAILABLE'),
        ('B2','AC Type-2',7.2,'AVAILABLE'),
        ('B3','CHAdeMO',100,'AVAILABLE'),
        ('B4','Bharat AC',3.3,'AVAILABLE')
    ]
    # assign to each location
    cur.execute('SELECT id FROM locations')
    loc_ids = [r['id'] for r in cur.fetchall()]
    for loc_id in loc_ids:
        for bay in connectors:
            bay_name, connector, power, status = bay
            # make unique bay names per location
            name = f"{bay_name}-{loc_id}"
            cur.execute('INSERT INTO bays (location_id, bay_name, connector_type, power_rating, status) VALUES (?,?,?,?,?)',
                        (loc_id, name, connector, power, status))
    conn.commit()

def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

@app.route('/')
def home():
    return render_template('home.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username'].strip()
        password = request.form['password']
        if not username or not password:
            flash('Username and password are required.', 'danger')
            return redirect(url_for('register'))
        conn = get_db_connection()
        cur = conn.cursor()
        try:
            hashed = generate_password_hash(password)
            cur.execute('INSERT INTO users (username, password) VALUES (?,?)', (username, hashed))
            conn.commit()
            flash('Registration successful. Please log in.', 'success')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('Username already taken.', 'danger')
        finally:
            conn.close()
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute('SELECT * FROM users WHERE username = ?', (username,))
        user = cur.fetchone()
        conn.close()
        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['username'] = user['username']
            flash('Logged in successfully.', 'success')
            return redirect(url_for('dashboard'))
        flash('Invalid credentials.', 'danger')
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('Logged out.', 'info')
    return redirect(url_for('home'))

@app.route('/dashboard', methods=['GET','POST'])
@login_required
def dashboard():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT * FROM locations')
    locations = cur.fetchall()

    selected_location = request.args.get('location')
    bays = []
    if selected_location:
        cur.execute('SELECT * FROM bays WHERE location_id = ?', (selected_location,))
        bays = cur.fetchall()
    conn.close()
    return render_template('dashboard.html', locations=locations, bays=bays, selected_location=selected_location)

@app.route('/bay/<int:bay_id>')
@login_required
def bay_detail(bay_id):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT * FROM bays WHERE id = ?', (bay_id,))
    bay = cur.fetchone()
    conn.close()
    if not bay:
        flash('Bay not found.', 'danger')
        return redirect(url_for('dashboard'))
    return jsonify(dict(bay))


@app.route('/api/bookings')
@login_required
def api_bookings():
    bay_id = request.args.get('bay_id')
    date_str = request.args.get('date')
    if not bay_id or not date_str:
        return jsonify([])
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT start_time, duration FROM bookings WHERE bay_id = ? AND date = ? AND status != "CANCELLED"', (bay_id, date_str))
    rows = cur.fetchall()
    conn.close()
    return jsonify([{'start_time': r['start_time'], 'duration': r['duration']} for r in rows])


@app.route('/api/bays')
@login_required
def api_bays():
    location = request.args.get('location')
    if not location:
        return jsonify([])
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT id, bay_name, connector_type, power_rating, status FROM bays WHERE location_id = ?', (location,))
    rows = cur.fetchall()
    conn.close()
    result = []
    for r in rows:
        # derive slot id display (remove location suffix if present)
        bay_label = r['bay_name']
        if '-' in bay_label:
            bay_label = bay_label.split('-')[0]
        result.append({
            'id': r['id'],
            'label': bay_label,
            'bay_name': r['bay_name'],
            'connector': r['connector_type'],
            'power': r['power_rating'],
            'status': r['status']
        })
    return jsonify(result)


@app.route('/api/book', methods=['POST'])
@login_required
def api_book():
    data = request.get_json() or {}
    bay_id = data.get('bay_id')
    date_str = data.get('date')
    start_time = data.get('start_time')
    duration_mins = int(data.get('duration') or 0)
    vehicle_type = data.get('vehicle_type')

    if not (bay_id and date_str and start_time and duration_mins and vehicle_type):
        return jsonify({'success': False, 'error': 'Missing booking information.'}), 400

    try:
        booking_date = datetime.strptime(date_str, '%Y-%m-%d').date()
    except ValueError:
        return jsonify({'success': False, 'error': 'Invalid date format.'}), 400

    if booking_date < date.today():
        return jsonify({'success': False, 'error': 'Cannot book past dates.'}), 400

    try:
        start_dt = datetime.strptime(start_time, '%H:%M')
    except ValueError:
        return jsonify({'success': False, 'error': 'Invalid time format.'}), 400

    end_dt = start_dt + timedelta(minutes=duration_mins)
    earliest = datetime.combine(date.today(), time(8,0))
    latest = datetime.combine(date.today(), time(21,0))
    if start_dt.time() < earliest.time() or end_dt.time() > latest.time():
        return jsonify({'success': False, 'error': 'Selected time outside allowed hours (8:00-21:00).'}), 400

    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT * FROM bays WHERE id = ?', (bay_id,))
    bay = cur.fetchone()
    if not bay:
        conn.close()
        return jsonify({'success': False, 'error': 'Selected bay not found.'}), 404

    cur.execute('SELECT * FROM bookings WHERE bay_id = ? AND date = ? AND status != "CANCELLED"', (bay_id, date_str))
    existing = cur.fetchall()
    for e in existing:
        e_start = datetime.strptime(e['start_time'], '%H:%M')
        e_end = e_start + timedelta(minutes=e['duration'])
        if overlaps(e_start, e_end, start_dt, end_dt):
            conn.close()
            return jsonify({'success': False, 'error': 'Selected time overlaps existing booking.'}), 409

    power = bay['power_rating']
    connector = bay['connector_type']
    duration_hours = duration_mins / 60.0
    if connector in ['AC Type-2', 'Bharat AC']:
        rate = 10
    else:
        rate = 18
    cost = round(power * rate * duration_hours, 2)

    user_id = session['user_id']
    cur.execute('INSERT INTO bookings (user_id, bay_id, date, start_time, duration, vehicle_type, cost, status) VALUES (?,?,?,?,?,?,?,?)',
                (user_id, bay_id, date_str, start_time, duration_mins, vehicle_type, cost, 'CONFIRMED'))
    booking_id = cur.lastrowid
    cur.execute('UPDATE bays SET status = ? WHERE id = ?', ('OCCUPIED', bay_id))
    conn.commit()
    conn.close()

    return jsonify({'success': True, 'booking_id': booking_id, 'cost': cost})

def parse_time_str(tstr):
    return datetime.strptime(tstr, '%H:%M')

def overlaps(existing_start, existing_end, new_start, new_end):
    return not (new_end <= existing_start or new_start >= existing_end)

@app.route('/book', methods=['POST'])
@login_required
def book():
    # Receive bay_id, date, start_time, duration, vehicle_type
    bay_id = request.form.get('bay_id')
    date_str = request.form.get('date')
    start_time = request.form.get('start_time')
    duration_mins = int(request.form.get('duration'))
    vehicle_type = request.form.get('vehicle_type')

    if not (bay_id and date_str and start_time and duration_mins and vehicle_type):
        flash('Missing booking information.', 'danger')
        return redirect(url_for('dashboard'))

    # validate date
    try:
        booking_date = datetime.strptime(date_str, '%Y-%m-%d').date()
    except ValueError:
        flash('Invalid date format.', 'danger')
        return redirect(url_for('dashboard'))

    if booking_date < date.today():
        flash('Cannot book past dates.', 'danger')
        return redirect(url_for('dashboard'))

    # time validation
    try:
        start_dt = datetime.strptime(start_time, '%H:%M')
    except ValueError:
        flash('Invalid time format.', 'danger')
        return redirect(url_for('dashboard'))

    end_dt = start_dt + timedelta(minutes=duration_mins)

    # check working hours 08:00 to 21:00
    earliest = datetime.combine(date.today(), time(8,0))
    latest = datetime.combine(date.today(), time(21,0))
    # compare only times
    if start_dt.time() < earliest.time() or end_dt.time() > latest.time():
        flash('Selected time outside allowed hours (8:00-21:00).', 'danger')
        return redirect(url_for('dashboard', location=request.form.get('location_id')))

    conn = get_db_connection()
    cur = conn.cursor()
    # check bay exists
    cur.execute('SELECT * FROM bays WHERE id = ?', (bay_id,))
    bay = cur.fetchone()
    if not bay:
        conn.close()
        flash('Selected bay not found.', 'danger')
        return redirect(url_for('dashboard'))

    # check for overlapping bookings on same date and bay
    cur.execute('SELECT * FROM bookings WHERE bay_id = ? AND date = ? AND status != "CANCELLED"', (bay_id, date_str))
    existing = cur.fetchall()
    for e in existing:
        e_start = datetime.strptime(e['start_time'], '%H:%M')
        e_end = e_start + timedelta(minutes=e['duration'])
        if overlaps(e_start, e_end, start_dt, end_dt):
            conn.close()
            flash('Selected time overlaps existing booking. Please choose another slot.', 'danger')
            return redirect(url_for('dashboard', location=request.form.get('location_id')))

    # calculate cost
    power = bay['power_rating']
    connector = bay['connector_type']
    duration_hours = duration_mins / 60.0
    if connector in ['AC Type-2', 'Bharat AC']:
        rate = 10
    else:
        rate = 18
    cost = round(power * rate * duration_hours, 2)

    # Save booking with status CONFIRMED
    user_id = session['user_id']
    cur.execute('INSERT INTO bookings (user_id, bay_id, date, start_time, duration, vehicle_type, cost, status) VALUES (?,?,?,?,?,?,?,?)',
                (user_id, bay_id, date_str, start_time, duration_mins, vehicle_type, cost, 'CONFIRMED'))
    booking_id = cur.lastrowid

    # Update bay status to OCCUPIED
    cur.execute('UPDATE bays SET status = ? WHERE id = ?', ('OCCUPIED', bay_id))
    conn.commit()
    conn.close()

    return render_template('booking_summary.html', booking={
        'id': booking_id,
        'bay_id': bay['bay_name'],
        'connector_type': connector,
        'power_rating': power,
        'date': date_str,
        'start_time': start_time,
        'duration_mins': duration_mins,
        'vehicle_type': vehicle_type,
        'cost': cost
    })

@app.route('/confirm/<int:booking_id>', methods=['POST'])
@login_required
def confirm(booking_id):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT * FROM bookings WHERE id = ?', (booking_id,))
    booking = cur.fetchone()
    if not booking:
        conn.close()
        flash('Booking not found.', 'danger')
        return redirect(url_for('dashboard'))
    # Already CONFIRMED — keep as is and show message
    flash('Booking Confirmed Successfully ✅', 'success')
    conn.close()
    return render_template('confirmation.html', booking=booking)


@app.route('/booking/<int:booking_id>')
@login_required
def booking_page(booking_id):
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('''
        SELECT b.*, u.username, ba.bay_name, ba.connector_type, ba.power_rating
        FROM bookings b
        JOIN users u ON b.user_id = u.id
        JOIN bays ba ON b.bay_id = ba.id
        WHERE b.id = ?
    ''', (booking_id,))
    b = cur.fetchone()
    conn.close()
    if not b:
        flash('Booking not found.', 'danger')
        return redirect(url_for('dashboard'))
    # Render a confirmation/summary page
    booking = {
        'id': b['id'],
        'bay_id': b['bay_name'],
        'connector_type': b['connector_type'],
        'power_rating': b['power_rating'],
        'date': b['date'],
        'start_time': b['start_time'],
        'duration_mins': b['duration'],
        'vehicle_type': b['vehicle_type'],
        'cost': b['cost']
    }
    return render_template('booking_summary.html', booking=booking)

@app.route('/admin')
def admin():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute('SELECT COUNT(*) as total FROM bookings')
    total = cur.fetchone()['total']
    today_str = date.today().isoformat()
    cur.execute('SELECT COUNT(*) as active FROM bookings WHERE date >= ? AND status = "CONFIRMED"', (today_str,))
    active = cur.fetchone()['active']
    cur.execute('SELECT SUM(cost) as revenue FROM bookings WHERE status = "CONFIRMED"')
    rev = cur.fetchone()['revenue'] or 0
    cur.execute('''
        SELECT b.id, u.username, ba.bay_name, b.date, b.start_time, b.duration, b.status
        FROM bookings b
        JOIN users u ON b.user_id = u.id
        JOIN bays ba ON b.bay_id = ba.id
        ORDER BY b.date DESC, b.start_time DESC
    ''')
    rows = cur.fetchall()
    conn.close()
    return render_template('admin.html', total=total, active=active, revenue=rev, bookings=rows)

if __name__ == '__main__':
    init_db()
    app.run(debug=True)
