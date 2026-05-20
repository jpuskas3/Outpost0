"""
Outpost Library Service
Runs on port 5003 inside outpost-net.
Accessible externally via Nginx at /library-api/

Sections:
  data/       — compartmentalized domain databases (personal, business, homelab, spatial, media)
  files/      — file index and metadata store
  logs/       — system and service logs index
  ai/         — AI memory partition (tools, patterns, knowledge base, directive history)

All persistent data lives in /app/data/library/
Redis used for live index, pub/sub, and cache
"""

from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import redis
import json
import uuid
import os
import sqlite3
import logging
from datetime import datetime, timezone
from pathlib import Path

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app)

REDIS_HOST  = os.environ.get("REDIS_HOST", "host.docker.internal")
LIBRARY_DIR = Path("/app/data/library")
DB_DIR      = LIBRARY_DIR / "databases"
FILES_DIR   = LIBRARY_DIR / "files"
LOGS_DIR    = LIBRARY_DIR / "logs"
AI_DIR      = LIBRARY_DIR / "ai"

DOMAINS = ["personal", "business", "homelab", "spatial", "media", "system"]

def get_redis():
    return redis.Redis(host=REDIS_HOST, port=6379, db=0, decode_responses=True)

def get_db(domain):
    """Get SQLite connection for a domain database."""
    DB_DIR.mkdir(parents=True, exist_ok=True)
    db_path = DB_DIR / f"{domain}.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn

def init_domain_db(domain):
    """Initialize schema for a domain database."""
    with get_db(domain) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS entries (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                content TEXT,
                tags TEXT DEFAULT '[]',
                source TEXT,
                created_at TEXT,
                updated_at TEXT,
                meta TEXT DEFAULT '{}'
            );
            CREATE INDEX IF NOT EXISTS idx_entries_tags ON entries(tags);
            CREATE INDEX IF NOT EXISTS idx_entries_created ON entries(created_at);

            CREATE TABLE IF NOT EXISTS files (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                filepath TEXT,
                filetype TEXT,
                size INTEGER,
                domain TEXT,
                tags TEXT DEFAULT '[]',
                description TEXT,
                created_at TEXT,
                meta TEXT DEFAULT '{}'
            );

            CREATE TABLE IF NOT EXISTS logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                level TEXT,
                source TEXT,
                message TEXT,
                timestamp TEXT,
                meta TEXT DEFAULT '{}'
            );
            CREATE INDEX IF NOT EXISTS idx_logs_source ON logs(source);
            CREATE INDEX IF NOT EXISTS idx_logs_timestamp ON logs(timestamp);
        """)

def init_ai_db():
    """Initialize AI memory partition."""
    AI_DIR.mkdir(parents=True, exist_ok=True)
    db_path = AI_DIR / "ai_memory.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS tools (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            description TEXT,
            endpoint TEXT,
            method TEXT DEFAULT 'POST',
            parameters TEXT DEFAULT '{}',
            use_cases TEXT DEFAULT '[]',
            success_count INTEGER DEFAULT 0,
            failure_count INTEGER DEFAULT 0,
            last_used TEXT,
            authorized INTEGER DEFAULT 0,
            created_at TEXT,
            meta TEXT DEFAULT '{}'
        );

        CREATE TABLE IF NOT EXISTS patterns (
            id TEXT PRIMARY KEY,
            directive_type TEXT,
            domain TEXT,
            approach TEXT,
            outcome TEXT,
            tools_used TEXT DEFAULT '[]',
            duration_seconds REAL,
            directive_raw TEXT,
            resolved_at TEXT,
            tags TEXT DEFAULT '[]',
            meta TEXT DEFAULT '{}'
        );

        CREATE TABLE IF NOT EXISTS knowledge (
            id TEXT PRIMARY KEY,
            topic TEXT NOT NULL,
            content TEXT,
            source TEXT,
            confidence REAL DEFAULT 1.0,
            tags TEXT DEFAULT '[]',
            created_at TEXT,
            updated_at TEXT,
            meta TEXT DEFAULT '{}'
        );

        CREATE TABLE IF NOT EXISTS self_index (
            key TEXT PRIMARY KEY,
            value TEXT,
            updated_at TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_patterns_domain ON patterns(domain);
        CREATE INDEX IF NOT EXISTS idx_patterns_outcome ON patterns(outcome);
        CREATE INDEX IF NOT EXISTS idx_knowledge_topic ON knowledge(topic);
    """)
    conn.commit()
    conn.close()
    return sqlite3.connect(str(db_path))

def get_ai_db():
    db_path = AI_DIR / "ai_memory.db"
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn

def seed_ai_self_index():
    """Seed the AI's self-knowledge index with initial entries."""
    try:
        with get_ai_db() as conn:
            existing = conn.execute("SELECT COUNT(*) FROM self_index").fetchone()[0]
            if existing == 0:
                now = datetime.now(timezone.utc).isoformat()
                entries = [
                    ("system_name", "Outpost", now),
                    ("primary_node", "Mac Mini 192.168.0.104", now),
                    ("compiler_node", "ASUS ROG 10.0.0.129", now),
                    ("gateway_node", "Samsung 192.168.0.105", now),
                    ("memory_store", "Redis + SQLite ledger", now),
                    ("directive_pipeline", "virtue_gate → task_engine → execution_engine → contemplation_engine", now),
                    ("available_services", "media_service:5001, spatial_service:5002, library_service:5003", now),
                    ("api_base", "http://192.168.0.104:8000", now),
                    ("version", "0.2.0", now),
                ]
                conn.executemany(
                    "INSERT OR IGNORE INTO self_index (key, value, updated_at) VALUES (?,?,?)",
                    entries
                )
                conn.commit()
                logger.info("Seeded AI self-index")
    except Exception as e:
        logger.error(f"Seed error: {e}")

# ── Health ──

@app.route("/health")
def health():
    return jsonify({"status": "live", "service": "library", "port": 5003})

# ── Data section ──

@app.route("/data/domains", methods=["GET"])
def list_domains():
    domains = []
    for domain in DOMAINS:
        db_path = DB_DIR / f"{domain}.db"
        count = 0
        if db_path.exists():
            try:
                with get_db(domain) as conn:
                    count = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
            except Exception:
                pass
        domains.append({"domain": domain, "entries": count, "exists": db_path.exists()})
    return jsonify({"domains": domains})

@app.route("/data/<domain>/entries", methods=["GET"])
def list_entries(domain):
    if domain not in DOMAINS:
        return jsonify({"error": "Unknown domain"}), 400
    try:
        init_domain_db(domain)
        limit  = int(request.args.get("limit", 20))
        offset = int(request.args.get("offset", 0))
        search = request.args.get("search", "")
        with get_db(domain) as conn:
            if search:
                rows = conn.execute(
                    "SELECT * FROM entries WHERE title LIKE ? OR content LIKE ? OR tags LIKE ? ORDER BY created_at DESC LIMIT ? OFFSET ?",
                    (f"%{search}%", f"%{search}%", f"%{search}%", limit, offset)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM entries ORDER BY created_at DESC LIMIT ? OFFSET ?",
                    (limit, offset)
                ).fetchall()
            total = conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0]
        return jsonify({
            "domain": domain,
            "entries": [dict(r) for r in rows],
            "total": total,
            "limit": limit,
            "offset": offset
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/data/<domain>/entries", methods=["POST"])
def add_entry(domain):
    if domain not in DOMAINS:
        return jsonify({"error": "Unknown domain"}), 400
    try:
        data = request.json
        if not data or not data.get("title"):
            return jsonify({"error": "title required"}), 400
        init_domain_db(domain)
        entry_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with get_db(domain) as conn:
            conn.execute(
                "INSERT INTO entries (id, title, content, tags, source, created_at, updated_at, meta) VALUES (?,?,?,?,?,?,?,?)",
                (
                    entry_id,
                    data["title"],
                    data.get("content", ""),
                    json.dumps(data.get("tags", [])),
                    data.get("source", ""),
                    now, now,
                    json.dumps(data.get("meta", {}))
                )
            )
            conn.commit()
        r = get_redis()
        r.publish("events:library", json.dumps({
            "event": "entry_added",
            "domain": domain,
            "entry_id": entry_id,
            "title": data["title"]
        }))
        return jsonify({"status": "added", "entry_id": entry_id})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/data/<domain>/entries/<entry_id>", methods=["DELETE"])
def delete_entry(domain, entry_id):
    if domain not in DOMAINS:
        return jsonify({"error": "Unknown domain"}), 400
    try:
        with get_db(domain) as conn:
            conn.execute("DELETE FROM entries WHERE id=?", (entry_id,))
            conn.commit()
        return jsonify({"status": "deleted"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ── Files section ──

@app.route("/files", methods=["GET"])
def list_files():
    try:
        FILES_DIR.mkdir(parents=True, exist_ok=True)
        domain  = request.args.get("domain", "")
        search  = request.args.get("search", "")
        files   = []
        for f in FILES_DIR.rglob("*"):
            if f.is_file():
                rel = str(f.relative_to(FILES_DIR))
                files.append({
                    "name":     f.name,
                    "path":     rel,
                    "size":     f.stat().st_size,
                    "type":     f.suffix.lstrip("."),
                    "modified": datetime.fromtimestamp(f.stat().st_mtime, timezone.utc).isoformat()
                })
        if search:
            files = [f for f in files if search.lower() in f["name"].lower()]
        return jsonify({"files": files, "count": len(files)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/files/serve/<path:filepath>")
def serve_file(filepath):
    return send_from_directory(str(FILES_DIR), filepath)

# ── Logs section ──

@app.route("/logs", methods=["GET"])
def list_logs():
    try:
        source = request.args.get("source", "")
        limit  = int(request.args.get("limit", 50))
        logs   = []
        log_files = list(Path("/app/data/logs").glob("*.log")) if Path("/app/data/logs").exists() else []
        for log_file in log_files[:5]:
            try:
                with open(log_file, "r") as f:
                    lines = f.readlines()[-limit:]
                for line in lines:
                    logs.append({
                        "source": log_file.stem,
                        "message": line.strip(),
                        "file": log_file.name
                    })
            except Exception:
                pass
        if source:
            logs = [l for l in logs if source in l["source"]]
        return jsonify({"logs": logs[-limit:], "count": len(logs)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ── AI memory section ──

@app.route("/ai/self", methods=["GET"])
def ai_self():
    """Return the AI's self-knowledge index."""
    try:
        with get_ai_db() as conn:
            rows = conn.execute("SELECT key, value, updated_at FROM self_index").fetchall()
        return jsonify({"self_index": {r["key"]: r["value"] for r in rows}})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/ai/self", methods=["POST"])
def update_ai_self():
    """Update an entry in the AI's self-knowledge index."""
    try:
        data = request.json
        if not data or not data.get("key"):
            return jsonify({"error": "key required"}), 400
        now = datetime.now(timezone.utc).isoformat()
        with get_ai_db() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO self_index (key, value, updated_at) VALUES (?,?,?)",
                (data["key"], data.get("value", ""), now)
            )
            conn.commit()
        return jsonify({"status": "updated"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/ai/tools", methods=["GET"])
def list_tools():
    try:
        with get_ai_db() as conn:
            rows = conn.execute("SELECT * FROM tools ORDER BY success_count DESC").fetchall()
        return jsonify({"tools": [dict(r) for r in rows]})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/ai/tools", methods=["POST"])
def register_tool():
    try:
        data = request.json
        if not data or not data.get("name"):
            return jsonify({"error": "name required"}), 400
        tool_id = data.get("id") or str(uuid.uuid4())[:8]
        now = datetime.now(timezone.utc).isoformat()
        with get_ai_db() as conn:
            conn.execute("""
                INSERT OR REPLACE INTO tools
                (id, name, description, endpoint, method, parameters, use_cases,
                 success_count, failure_count, authorized, created_at, meta)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                tool_id,
                data["name"],
                data.get("description", ""),
                data.get("endpoint", ""),
                data.get("method", "POST"),
                json.dumps(data.get("parameters", {})),
                json.dumps(data.get("use_cases", [])),
                data.get("success_count", 0),
                data.get("failure_count", 0),
                1 if data.get("authorized") else 0,
                now,
                json.dumps(data.get("meta", {}))
            ))
            conn.commit()
        return jsonify({"status": "registered", "tool_id": tool_id})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/ai/patterns", methods=["GET"])
def list_patterns():
    try:
        domain  = request.args.get("domain", "")
        outcome = request.args.get("outcome", "")
        limit   = int(request.args.get("limit", 20))
        with get_ai_db() as conn:
            if domain and outcome:
                rows = conn.execute(
                    "SELECT * FROM patterns WHERE domain=? AND outcome=? ORDER BY resolved_at DESC LIMIT ?",
                    (domain, outcome, limit)
                ).fetchall()
            elif domain:
                rows = conn.execute(
                    "SELECT * FROM patterns WHERE domain=? ORDER BY resolved_at DESC LIMIT ?",
                    (domain, limit)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM patterns ORDER BY resolved_at DESC LIMIT ?",
                    (limit,)
                ).fetchall()
        return jsonify({"patterns": [dict(r) for r in rows]})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/ai/patterns", methods=["POST"])
def add_pattern():
    """Called by execution engine after directive resolution."""
    try:
        data = request.json
        if not data:
            return jsonify({"error": "data required"}), 400
        pattern_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with get_ai_db() as conn:
            conn.execute("""
                INSERT INTO patterns
                (id, directive_type, domain, approach, outcome, tools_used,
                 duration_seconds, directive_raw, resolved_at, tags, meta)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """, (
                pattern_id,
                data.get("directive_type", ""),
                data.get("domain", ""),
                data.get("approach", ""),
                data.get("outcome", ""),
                json.dumps(data.get("tools_used", [])),
                data.get("duration_seconds"),
                data.get("directive_raw", ""),
                now,
                json.dumps(data.get("tags", [])),
                json.dumps(data.get("meta", {}))
            ))
            conn.commit()
        # Update tool success/failure counts
        for tool_id in data.get("tools_used", []):
            field = "success_count" if data.get("outcome") == "success" else "failure_count"
            with get_ai_db() as conn:
                conn.execute(
                    f"UPDATE tools SET {field}={field}+1, last_used=? WHERE id=?",
                    (now, tool_id)
                )
                conn.commit()
        return jsonify({"status": "recorded", "pattern_id": pattern_id})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/ai/knowledge", methods=["GET"])
def list_knowledge():
    try:
        search = request.args.get("search", "")
        limit  = int(request.args.get("limit", 20))
        with get_ai_db() as conn:
            if search:
                rows = conn.execute(
                    "SELECT * FROM knowledge WHERE topic LIKE ? OR content LIKE ? OR tags LIKE ? ORDER BY created_at DESC LIMIT ?",
                    (f"%{search}%", f"%{search}%", f"%{search}%", limit)
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM knowledge ORDER BY created_at DESC LIMIT ?",
                    (limit,)
                ).fetchall()
        return jsonify({"knowledge": [dict(r) for r in rows]})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/ai/knowledge", methods=["POST"])
def add_knowledge():
    try:
        data = request.json
        if not data or not data.get("topic"):
            return jsonify({"error": "topic required"}), 400
        entry_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc).isoformat()
        with get_ai_db() as conn:
            conn.execute("""
                INSERT INTO knowledge
                (id, topic, content, source, confidence, tags, created_at, updated_at, meta)
                VALUES (?,?,?,?,?,?,?,?,?)
            """, (
                entry_id,
                data["topic"],
                data.get("content", ""),
                data.get("source", ""),
                data.get("confidence", 1.0),
                json.dumps(data.get("tags", [])),
                now, now,
                json.dumps(data.get("meta", {}))
            ))
            conn.commit()
        return jsonify({"status": "added", "entry_id": entry_id})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/ai/context", methods=["GET"])
def ai_context():
    """
    Single endpoint that returns everything the AI needs to know about itself
    and the system at directive time. Called by execution engine before processing.
    """
    try:
        with get_ai_db() as conn:
            self_index = {r["key"]: r["value"] for r in
                         conn.execute("SELECT key, value FROM self_index").fetchall()}
            tools = [dict(r) for r in
                    conn.execute("SELECT * FROM tools WHERE authorized=1 ORDER BY success_count DESC LIMIT 20").fetchall()]
            recent_patterns = [dict(r) for r in
                               conn.execute("SELECT * FROM patterns ORDER BY resolved_at DESC LIMIT 10").fetchall()]
            knowledge_count = conn.execute("SELECT COUNT(*) FROM knowledge").fetchone()[0]

        return jsonify({
            "self": self_index,
            "tools": tools,
            "recent_patterns": recent_patterns,
            "knowledge_entries": knowledge_count,
            "retrieved_at": datetime.now(timezone.utc).isoformat()
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    # Initialize all domain databases
    for domain in DOMAINS:
        try:
            init_domain_db(domain)
        except Exception as e:
            logger.error(f"Failed to init {domain} db: {e}")
    # Initialize AI memory
    try:
        init_ai_db()
        seed_ai_self_index()
    except Exception as e:
        logger.error(f"Failed to init AI db: {e}")
    app.run(host="0.0.0.0", port=5003, debug=False)