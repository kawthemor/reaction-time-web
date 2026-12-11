from flask import Flask, render_template, request, jsonify
import sqlite3
import os
import time
from datetime import datetime

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.path.join(BASE_DIR, "reaction_game.db")

# เก็บสถานะเรียลไทม์สำหรับสื่อสารกับบอร์ด ESP8266 ทั้ง 5 ตัว
DEVICE_STATE = {
    "lights": {"1": "none", "2": "none", "3": "none", "4": "none", "5": "none"},
    "round_token": 0,
    "in_game": False,
    "last_seen": {1: 0, 2: 0, 3: 0, 4: 0, 5: 0},
    "hit_counter": 0,
    "last_hit": None
}

def init_db():
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS athletes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                sport_type TEXT DEFAULT 'ทั่วไป',
                created_at TEXT
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                athlete_id INTEGER,
                mode TEXT NOT NULL,
                total_lights INTEGER DEFAULT 5,
                total_hits INTEGER DEFAULT 0,
                errors INTEGER DEFAULT 0,
                avg_time_ms REAL,
                best_time_ms REAL,
                created_at TEXT,
                FOREIGN KEY (athlete_id) REFERENCES athletes (id)
            )
        ''')
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER,
                round_no INTEGER,
                light_number INTEGER,
                response_time_ms REAL,
                status TEXT DEFAULT 'valid',
                FOREIGN KEY (session_id) REFERENCES sessions (id)
            )
        ''')
        conn.commit()

@app.route('/')
def index():
    return render_template('index.html')

# ==================== API สำหรับบอร์ด ESP8266 ====================

# 1. ESP8266 เรียกถามสถานะสีไฟของตัวเอง
@app.route('/api/device/state/<int:node_id>', methods=['GET'])
def device_get_state(node_id):
    if 1 <= node_id <= 5:
        DEVICE_STATE["last_seen"][node_id] = time.time()
    color = DEVICE_STATE["lights"].get(str(node_id), "none")
    return jsonify({
        "color": color,
        "round_token": DEVICE_STATE["round_token"],
        "in_game": DEVICE_STATE["in_game"]
    })

# 2. ESP8266 ส่งค่าเวลาตอบสนองเมื่อถูกกดปุ่มจริง
@app.route('/api/device/hit', methods=['POST'])
def device_report_hit():
    data = request.json or {}
    node_id = int(data.get("node_id", 0))
    reaction_time_ms = int(data.get("reaction_time_ms", 0))
    round_token = int(data.get("round_token", 0))

    if 1 <= node_id <= 5:
        DEVICE_STATE["last_seen"][node_id] = time.time()
        DEVICE_STATE["lights"][str(node_id)] = "none"
        DEVICE_STATE["hit_counter"] += 1
        DEVICE_STATE["last_hit"] = {
            "hit_id": DEVICE_STATE["hit_counter"],
            "node_id": node_id,
            "reaction_time_ms": reaction_time_ms,
            "round_token": round_token
        }
    return jsonify({"status": "ok"})

# 3. หน้าเว็บสั่งอัปเดตสีไฟของทั้ง 5 ปุ่ม
@app.route('/api/device/set_lights', methods=['POST'])
def web_set_lights():
    data = request.json or {}
    lights = data.get("lights", {})
    round_token = int(data.get("round_token", 0))
    for i in range(1, 6):
        DEVICE_STATE["lights"][str(i)] = lights.get(str(i), "none")
    DEVICE_STATE["round_token"] = round_token
    if "in_game" in data:
        DEVICE_STATE["in_game"] = bool(data["in_game"])
    return jsonify({"status": "ok"})

# 4. หน้าเว็บเช็กสถานะออนไลน์ของบอร์ด 1-5 และรับค่าการกดล่าสุด
@app.route('/api/device/status', methods=['GET'])
def web_device_status():
    now = time.time()
    online = {str(i): (now - DEVICE_STATE["last_seen"][i] < 3.0) for i in range(1, 6)}
    return jsonify({
        "online": online,
        "last_hit": DEVICE_STATE["last_hit"]
    })

# ==================== API ฐานข้อมูลหลัก ====================

@app.route('/api/athletes', methods=['GET'])
def get_athletes():
    with sqlite3.connect(DB_NAME) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("SELECT id, name FROM athletes ORDER BY name ASC")
        return jsonify([dict(row) for row in cursor.fetchall()])

@app.route('/api/dashboard', methods=['GET'])
def get_dashboard():
    with sqlite3.connect(DB_NAME) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute('''
            SELECT s.id, a.name as athlete_name, s.mode,
                   s.total_hits, s.errors, s.avg_time_ms, s.best_time_ms, s.created_at,
                   (SELECT COUNT(*) FROM logs l WHERE l.session_id = s.id AND l.status = 'timeout') as timeout_count,
                   (SELECT COUNT(*) FROM logs l WHERE l.session_id = s.id AND l.status = 'error') as wrong_count
            FROM sessions s
            LEFT JOIN athletes a ON s.athlete_id = a.id
            ORDER BY s.id DESC
        ''')
        sessions = [dict(row) for row in cursor.fetchall()]

        cursor.execute('''
            SELECT AVG(avg_time_ms) as overall_avg,
                   MIN(best_time_ms) as overall_best
            FROM sessions
            WHERE avg_time_ms > 0
        ''')
        summary = dict(cursor.fetchone())
        cursor.execute("SELECT COUNT(*) as total FROM sessions")
        summary["total"] = cursor.fetchone()["total"]
        cursor.execute("SELECT COUNT(*) as total_players FROM athletes")
        summary["total_players"] = cursor.fetchone()["total_players"]
        return jsonify({"summary": summary, "sessions": sessions})

@app.route('/api/sessions/<int:session_id>/logs', methods=['GET'])
def get_session_logs(session_id):
    with sqlite3.connect(DB_NAME) as conn:
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM logs WHERE session_id = ? ORDER BY round_no ASC, id ASC", (session_id,))
        return jsonify([dict(row) for row in cursor.fetchall()])

@app.route('/api/save_game', methods=['POST'])
def save_game():
    data = request.json
    player_name = (data.get('player_name') or '').strip()
    sport_type = (data.get('sport_type') or 'ทั่วไป').strip()
    mode = data.get('mode', 'Choice Reaction')
    total_lights = data.get('total_lights', 5)
    errors = data.get('errors', 0)
    logs = data.get('logs', [])

    if not player_name:
        return jsonify({"status": "error", "message": "กรุณาระบุชื่อผู้เล่น"}), 400

    valid_times = [item['response_time_ms'] for item in logs if item.get('status') == 'valid']
    avg_time = round(sum(valid_times) / len(valid_times), 2) if valid_times else 0
    best_time = round(min(valid_times), 2) if valid_times else 0
    total_hits = len(valid_times)
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM athletes WHERE LOWER(name) = LOWER(?)", (player_name,))
        row = cursor.fetchone()
        if row:
            athlete_id = row[0]
            if sport_type and sport_type != 'ทั่วไป':
                cursor.execute("UPDATE athletes SET sport_type = ? WHERE id = ?", (sport_type, athlete_id))
        else:
            cursor.execute(
                "INSERT INTO athletes (name, sport_type, created_at) VALUES (?, ?, ?)",
                (player_name, sport_type, now_str)
            )
            athlete_id = cursor.lastrowid

        cursor.execute('''
            INSERT INTO sessions (athlete_id, mode, total_lights, total_hits, errors, avg_time_ms, best_time_ms, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (athlete_id, mode, total_lights, total_hits, errors, avg_time, best_time, now_str))
        session_id = cursor.lastrowid

        for item in logs:
            cursor.execute('''
                INSERT INTO logs (session_id, round_no, light_number, response_time_ms, status)
                VALUES (?, ?, ?, ?, ?)
            ''', (session_id, item['round_no'], item['light_number'], item['response_time_ms'], item.get('status', 'valid')))
        conn.commit()

    return jsonify({
        "status": "success",
        "session_id": session_id,
        "avg_time_ms": avg_time,
        "best_time_ms": best_time
    })

init_db()

if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)