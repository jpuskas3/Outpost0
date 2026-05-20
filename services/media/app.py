"""
Outpost Media Service
Runs on port 5001 inside outpost-net.
Accessible externally via Nginx at /media-api/

Source registry: Redis hash media:sources
Each source: { id, name, type, url, config, active }

Source types:
  local_file    — file served from /app/data/media
  rtsp          — RTSP camera stream proxy
  hls           — HLS stream (m3u8)
  iframe        — external URL in iframe
  youtube       — YouTube embed
  twitch        — Twitch embed
  nmea          — NMEA GPS/instrument feed (future)
  ais           — AIS vessel tracking feed (future)
"""

from flask import Flask, request, jsonify, send_from_directory, Response
from flask_cors import CORS
import redis
import json
import uuid
import os
import logging

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app)

REDIS_HOST  = os.environ.get("REDIS_HOST", "host.docker.internal")
MEDIA_DIR   = "/app/data/media"
SOURCES_KEY = "media:sources"

def get_redis():
    return redis.Redis(host=REDIS_HOST, port=6379, db=0, decode_responses=True)

def get_all_sources():
    try:
        r = get_redis()
        raw = r.hgetall(SOURCES_KEY)
        sources = []
        for sid, sdata in raw.items():
            try:
                s = json.loads(sdata)
                sources.append(s)
            except Exception:
                pass
        return sorted(sources, key=lambda x: x.get("name", ""))
    except Exception as e:
        logger.error(f"Redis error: {e}")
        return []

def seed_default_sources():
    """Seed built-in sources if registry is empty."""
    try:
        r = get_redis()
        if r.hlen(SOURCES_KEY) == 0:
            defaults = [
                {
                    "id": "fishweather",
                    "name": "FishWeather",
                    "type": "iframe",
                    "url": "https://fishweather.com/map#39.119,-72.78,6,2",
                    "config": {},
                    "active": True,
                    "description": "Live wind and fishing weather map"
                },
                {
                    "id": "youtube",
                    "name": "YouTube",
                    "type": "iframe",
                    "url": "https://www.youtube.com",
                    "config": {},
                    "active": True,
                    "description": "YouTube video platform"
                }
            ]
            for s in defaults:
                r.hset(SOURCES_KEY, s["id"], json.dumps(s))
            logger.info("Seeded default media sources")
    except Exception as e:
        logger.error(f"Seed error: {e}")

# ── Routes ──

@app.route("/health")
def health():
    return jsonify({"status": "live", "service": "media", "port": 5001})

@app.route("/sources", methods=["GET"])
def list_sources():
    sources = get_all_sources()
    return jsonify({"sources": sources, "count": len(sources)})

@app.route("/sources/<source_id>", methods=["GET"])
def get_source(source_id):
    try:
        r = get_redis()
        raw = r.hget(SOURCES_KEY, source_id)
        if not raw:
            return jsonify({"error": "Source not found"}), 404
        return jsonify(json.loads(raw))
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/sources/register", methods=["POST"])
def register_source():
    """Register a new media source."""
    try:
        data = request.json
        if not data or not data.get("name") or not data.get("type"):
            return jsonify({"error": "name and type required"}), 400

        source_id = data.get("id") or str(uuid.uuid4())[:8]
        source = {
            "id":          source_id,
            "name":        data["name"],
            "type":        data["type"],
            "url":         data.get("url", ""),
            "config":      data.get("config", {}),
            "active":      data.get("active", True),
            "description": data.get("description", "")
        }

        r = get_redis()
        r.hset(SOURCES_KEY, source_id, json.dumps(source))
        logger.info(f"Registered source: {source_id} — {source['name']}")

        # Publish event so frontend knows registry changed
        r.publish("events:media", json.dumps({
            "event": "source_registered",
            "source_id": source_id,
            "name": source["name"],
            "type": source["type"]
        }))

        return jsonify({"status": "registered", "source": source})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/sources/<source_id>", methods=["DELETE"])
def remove_source(source_id):
    try:
        r = get_redis()
        if not r.hexists(SOURCES_KEY, source_id):
            return jsonify({"error": "Source not found"}), 404
        r.hdel(SOURCES_KEY, source_id)
        return jsonify({"status": "removed", "source_id": source_id})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/sources/<source_id>/toggle", methods=["POST"])
def toggle_source(source_id):
    try:
        r = get_redis()
        raw = r.hget(SOURCES_KEY, source_id)
        if not raw:
            return jsonify({"error": "Source not found"}), 404
        source = json.loads(raw)
        source["active"] = not source.get("active", True)
        r.hset(SOURCES_KEY, source_id, json.dumps(source))
        return jsonify({"status": "toggled", "active": source["active"]})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ── Local file serving ──

@app.route("/files", methods=["GET"])
def list_files():
    """List media files in the media directory."""
    try:
        if not os.path.exists(MEDIA_DIR):
            return jsonify({"files": []})
        files = []
        for f in os.listdir(MEDIA_DIR):
            path = os.path.join(MEDIA_DIR, f)
            if os.path.isfile(path):
                ext = f.rsplit(".", 1)[-1].lower() if "." in f else ""
                ftype = _classify_file(ext)
                files.append({
                    "name":  f,
                    "type":  ftype,
                    "size":  os.path.getsize(path),
                    "url":   f"/media-api/serve/{f}"
                })
        return jsonify({"files": sorted(files, key=lambda x: x["name"])})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/serve/<filename>")
def serve_file(filename):
    """Serve a local media file."""
    return send_from_directory(MEDIA_DIR, filename)

def _classify_file(ext):
    video = {"mp4","mkv","avi","mov","webm","m4v"}
    audio = {"mp3","wav","flac","aac","ogg","m4a"}
    image = {"jpg","jpeg","png","gif","webp","bmp"}
    if ext in video: return "video"
    if ext in audio: return "audio"
    if ext in image: return "image"
    return "file"

# ── RTSP proxy placeholder ──

@app.route("/stream/<source_id>")
def stream_proxy(source_id):
    """
    RTSP/HLS stream proxy.
    For RTSP: requires ffmpeg to transcode to HLS.
    For HLS: proxy the m3u8 and segments.
    Placeholder — returns source info for now.
    """
    try:
        r = get_redis()
        raw = r.hget(SOURCES_KEY, source_id)
        if not raw:
            return jsonify({"error": "Source not found"}), 404
        source = json.loads(raw)
        return jsonify({
            "status": "stream_proxy",
            "source": source,
            "note": "RTSP transcoding via ffmpeg — coming in next build"
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    seed_default_sources()
    app.run(host="0.0.0.0", port=5001, debug=False)