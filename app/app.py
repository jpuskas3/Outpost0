from flask import Flask, render_template, request, redirect, url_for, session, jsonify
from models import db, User
import os
import logging
import requests as http_requests

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.secret_key = os.environ.get('FLASK_SECRET_KEY', 'super-secret-key')
db_path = '/app/instance/user.db'

app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{db_path}'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db.init_app(app)

OUTPOST_API = os.environ.get('OUTPOST_API', 'http://host.docker.internal:8000')

with app.app_context():
    try:
        if not os.path.exists(db_path):
            raise FileNotFoundError(f"Database file {db_path} not found")
        db.create_all()
        logger.info("Database tables created or verified")
    except Exception as e:
        logger.error(f"Failed to initialize database: {str(e)}")
        raise

# ── Dynamic API base URL ──────────────────────────────────────────────────────
# When request comes through Samsung gateway it carries X-Outpost-User header.
# Remote clients use relative URLs so all calls route through the gateway proxy.
# Local clients use the full address to reach the Mac mini API directly.

def get_api_base():
    if request.headers.get('X-Outpost-User'):
        return ''
    return OUTPOST_API

def get_ws_base():
    if request.headers.get('X-Outpost-User'):
        return '/ws'
    return 'ws://host.docker.internal:8000/ws'

# ── Auth ──────────────────────────────────────────────────────────────────────

def verify_gateway_token(token):
    try:
        res = http_requests.get(
            f'{OUTPOST_API}/health',
            headers={'Authorization': f'Bearer {token}'},
            timeout=3
        )
        import base64, json as _json
        parts = token.split('.')
        if len(parts) >= 2:
            padded = parts[1] + '=' * (4 - len(parts[1]) % 4)
            payload = _json.loads(base64.urlsafe_b64decode(padded))
            return payload.get('sub') or payload.get('user_id') or payload.get('username')
    except Exception as e:
        logger.debug(f"Gateway token verify failed: {e}")
    return None

def establish_gateway_session():
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return False
    token = auth_header[7:]
    if not token:
        return False
    if session.get('api_token') == token and session.get('user'):
        return True
    username = verify_gateway_token(token)
    if username:
        session['user'] = username
        session['api_token'] = token
        logger.info(f"Gateway session established for {username}")
        return True
    return False

def login_required(f):
    from functools import wraps
    @wraps(f)
    def decorated(*args, **kwargs):
        if 'user' in session:
            return f(*args, **kwargs)
        if establish_gateway_session():
            return f(*args, **kwargs)
        return redirect(url_for('login'))
    return decorated

def fetch_api_token(username, password):
    try:
        res = http_requests.post(
            f'{OUTPOST_API}/api/v1/login',
            json={'username': username, 'password': password},
            timeout=5
        )
        if res.ok:
            data = res.json()
            return data.get('token')
    except Exception as e:
        logger.error(f"Token fetch failed: {e}")
    return None

# ── Auth routes ───────────────────────────────────────────────────────────────

@app.route('/', methods=['GET', 'POST'])
def login():
    # Login page always shown — no auto-bypass
    # Username and password required every session

    if request.method == 'POST':
        try:
            uname = request.form.get('username')
            pword = request.form.get('password')
            if not uname or not pword:
                return render_template('index.html', error='Please provide both username and password')
            current_user_file = '/app/tmp/current_user.txt'
            if os.path.exists(current_user_file):
                with open(current_user_file, 'r') as f:
                    current_user = f.read().strip()
                if current_user != uname:
                    return render_template('index.html', error=f'Username does not match current user ({current_user})')
            user = User.query.filter_by(username=uname).first()
            if user and user.password == pword:
                session['user'] = uname
                token = fetch_api_token(uname, pword)
                if token:
                    session['api_token'] = token
                    logger.info(f"JWT token stored for {uname}")
                else:
                    logger.warning(f"Could not fetch JWT for {uname} — AI features limited")
                return redirect(url_for('home'))
            else:
                return render_template('index.html', error='Invalid username or password')
        except Exception as e:
            return render_template('index.html', error=f'Server error: {str(e)}'), 500
    return render_template('index.html')

@app.route('/session/token')
@login_required
def session_token():
    token = session.get('api_token', '')
    return jsonify({'token': token, 'user': session.get('user', '')})

# ── Home / Portal ─────────────────────────────────────────────────────────────

@app.route('/home')
@login_required
def home():
    return render_template('javelin.html',
                           user=session['user'],
                           api_token=session.get('api_token', ''),
                           api_base=get_api_base(),
                           ws_base=get_ws_base())

@app.route('/project')
@login_required
def project():
    return render_template('project.html',
                           api_token=session.get('api_token', ''),
                           api_base=get_api_base(),
                           ws_base=get_ws_base())

# ── Dash face ─────────────────────────────────────────────────────────────────

@app.route('/dash_profile')
@login_required
def dash_profile():
    return render_template('dash_profile.html',
                           api_base=get_api_base(),
                           ws_base=get_ws_base())

@app.route('/dash_office')
@login_required
def dash_office():
    return render_template('dash_office.html',
                           api_base=get_api_base(),
                           ws_base=get_ws_base())

@app.route('/dash_settings')
@login_required
def dash_settings():
    return render_template('dash_settings.html',
                           api_base=get_api_base(),
                           ws_base=get_ws_base())

# ── Library face ──────────────────────────────────────────────────────────────

@app.route('/library')
@login_required
def library():
    return render_template('library.html',
                           api_base=get_api_base(),
                           ws_base=get_ws_base())

@app.route('/lib_volumes')
@login_required
def lib_volumes():
    return render_template('lib_volumes.html',
                           api_base=get_api_base())

@app.route('/lib_actions')
@login_required
def lib_actions():
    return render_template('lib_actions.html',
                           api_base=get_api_base())

# ── Labs face ─────────────────────────────────────────────────────────────────

@app.route('/labs')
@login_required
def labs():
    return render_template('labs.html',
                           api_base=get_api_base(),
                           ws_base=get_ws_base())

@app.route('/lab_containers')
@login_required
def lab_containers():
    return render_template('lab_containers.html',
                           api_base=get_api_base())

@app.route('/lab_build')
@login_required
def lab_build():
    return render_template('lab_build.html',
                           api_base=get_api_base())

@app.route('/lab_actions')
@login_required
def lab_actions():
    return render_template('lab_actions.html',
                           api_base=get_api_base())

@app.route('/lab_outputs')
@login_required
def lab_outputs():
    return render_template('lab_outputs.html',
                           api_base=get_api_base(),
                           ws_base=get_ws_base())

# ── Networks face ─────────────────────────────────────────────────────────────

@app.route('/networks')
@login_required
def networks():
    return render_template('networks.html',
                           api_base=get_api_base(),
                           ws_base=get_ws_base())

# ── Media face ────────────────────────────────────────────────────────────────

@app.route('/media')
@login_required
def media():
    return render_template('media.html',
                           api_base=get_api_base())

@app.route('/media_player')
@login_required
def media_player():
    return render_template('media.html',
                           api_base=get_api_base())

@app.route('/media_sources')
@login_required
def media_sources():
    return render_template('media_sources.html',
                           api_base=get_api_base())

@app.route('/media_options')
@login_required
def media_options():
    return render_template('media_options.html',
                           api_base=get_api_base())

# ── Maps face ─────────────────────────────────────────────────────────────────

@app.route('/maps')
@login_required
def maps():
    return render_template('maps.html',
                           api_base=get_api_base())

@app.route('/map_overlays')
@login_required
def map_overlays():
    return render_template('map_overlays.html',
                           api_base=get_api_base())

@app.route('/map_key')
@login_required
def map_key():
    return render_template('map_key.html',
                           api_base=get_api_base())

@app.route('/map_actions')
@login_required
def map_actions():
    return render_template('map_actions.html',
                           api_base=get_api_base())

# ── Data API ──────────────────────────────────────────────────────────────────

@app.route('/data/files')
@login_required
def data_files():
    import json
    data_dir = '/app/data'
    try:
        files = [f for f in os.listdir(data_dir) if f.endswith('.json')]
        return json.dumps({'files': files})
    except Exception:
        return json.dumps({'files': []})

@app.route('/data/<filename>')
@login_required
def data_file(filename):
    import json
    data_dir = '/app/data'
    try:
        filepath = os.path.join(data_dir, filename)
        if not os.path.exists(filepath):
            return json.dumps({'error': 'File not found'}), 404
        with open(filepath, 'r') as f:
            return json.dumps(json.load(f))
    except Exception as e:
        return json.dumps({'error': str(e)}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)