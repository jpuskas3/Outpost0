"""
Outpost Spatial Service
Runs on port 5002 inside outpost-net.
Accessible externally via Nginx at /spatial-api/

Layer registry: Redis hash spatial:layers
Marker registry: Redis hash spatial:markers
Position store: Redis key spatial:position:{source}

Layer types:
  tile        — standard XYZ tile layer (OSM, NOAA charts, etc)
  overlay     — semi-transparent image overlay
  geojson     — GeoJSON feature layer
  ais         — AIS vessel tracking feed
  nmea        — NMEA GPS position feed
  heatmap     — density/activity heatmap
  weather     — weather data overlay (wind, temp, precip)
  track       — GPS track line from position history
"""

from flask import Flask, request, jsonify
from flask_cors import CORS
import redis
import json
import uuid
import os
import logging
from datetime import datetime, timezone

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

app = Flask(__name__)
CORS(app)

REDIS_HOST  = os.environ.get("REDIS_HOST", "host.docker.internal")
LAYERS_KEY  = "spatial:layers"
MARKERS_KEY = "spatial:markers"

def get_redis():
    return redis.Redis(host=REDIS_HOST, port=6379, db=0, decode_responses=True)

def seed_default_layers():
    try:
        r = get_redis()
        if r.hlen(LAYERS_KEY) == 0:
            defaults = [
                {
                    "id": "osm",
                    "name": "OpenStreetMap",
                    "type": "tile",
                    "url": "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",
                    "attribution": "© OpenStreetMap contributors",
                    "config": { "maxZoom": 19, "opacity": 1.0 },
                    "active": True,
                    "base": True,
                    "description": "Standard street map"
                },
                {
                    "id": "noaa_charts",
                    "name": "NOAA Nautical Charts",
                    "type": "tile",
                    "url": "https://tileservice.charts.noaa.gov/tiles/50000_1/{z}/{x}/{y}.png",
                    "attribution": "NOAA",
                    "config": { "maxZoom": 16, "opacity": 0.8 },
                    "active": False,
                    "base": False,
                    "description": "Official NOAA nautical charts"
                },
                {
                    "id": "weather_wind",
                    "name": "Wind",
                    "type": "weather",
                    "url": "https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current=wind_speed_10m,wind_direction_10m&wind_speed_unit=mph",
                    "attribution": "Open-Meteo",
                    "config": { "opacity": 0.8, "param": "wind" },
                    "active": False,
                    "base": False,
                    "description": "Live wind speed and direction overlay"
                },
                {
                    "id": "weather_precip",
                    "name": "Precipitation",
                    "type": "weather",
                    "url": "https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current=precipitation,weather_code&precipitation_unit=inch",
                    "attribution": "Open-Meteo",
                    "config": { "opacity": 0.8, "param": "precip" },
                    "active": False,
                    "base": False,
                    "description": "Live precipitation overlay"
                },
                {
                    "id": "weather_temp",
                    "name": "Temperature",
                    "type": "weather",
                    "url": "https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}&current=temperature_2m&temperature_unit=fahrenheit",
                    "attribution": "Open-Meteo",
                    "config": { "opacity": 0.8, "param": "temp" },
                    "active": False,
                    "base": False,
                    "description": "Live surface temperature overlay"
                },
                {
                    "id": "opentopomap",
                    "name": "Topo Map",
                    "type": "tile",
                    "url": "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
                    "attribution": "© OpenTopoMap contributors",
                    "config": { "maxZoom": 17, "opacity": 1.0 },
                    "active": False,
                    "base": True,
                    "description": "Topographic map with elevation contours"
                }
            ]
            for layer in defaults:
                r.hset(LAYERS_KEY, layer["id"], json.dumps(layer))
            logger.info("Seeded default spatial layers")
    except Exception as e:
        logger.error(f"Seed error: {e}")

# ── Routes ──

@app.route("/health")
def health():
    return jsonify({"status": "live", "service": "spatial", "port": 5002})

@app.route("/layers", methods=["GET"])
def list_layers():
    try:
        r = get_redis()
        raw = r.hgetall(LAYERS_KEY)
        layers = []
        for lid, ldata in raw.items():
            try:
                layers.append(json.loads(ldata))
            except Exception:
                pass
        # Base layers first, then overlays
        layers.sort(key=lambda x: (not x.get("base", False), x.get("name", "")))
        return jsonify({"layers": layers, "count": len(layers)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/layers/register", methods=["POST"])
def register_layer():
    try:
        data = request.json
        if not data or not data.get("name") or not data.get("type"):
            return jsonify({"error": "name and type required"}), 400
        layer_id = data.get("id") or str(uuid.uuid4())[:8]
        layer = {
            "id":          layer_id,
            "name":        data["name"],
            "type":        data["type"],
            "url":         data.get("url", ""),
            "attribution": data.get("attribution", ""),
            "config":      data.get("config", {}),
            "active":      data.get("active", False),
            "base":        data.get("base", False),
            "description": data.get("description", "")
        }
        r = get_redis()
        r.hset(LAYERS_KEY, layer_id, json.dumps(layer))
        r.publish("events:spatial", json.dumps({
            "event": "layer_registered",
            "layer_id": layer_id,
            "name": layer["name"],
            "type": layer["type"]
        }))
        return jsonify({"status": "registered", "layer": layer})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/layers/<layer_id>", methods=["DELETE"])
def remove_layer(layer_id):
    try:
        r = get_redis()
        if not r.hexists(LAYERS_KEY, layer_id):
            return jsonify({"error": "Layer not found"}), 404
        r.hdel(LAYERS_KEY, layer_id)
        return jsonify({"status": "removed", "layer_id": layer_id})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/layers/<layer_id>/toggle", methods=["POST"])
def toggle_layer(layer_id):
    try:
        r = get_redis()
        raw = r.hget(LAYERS_KEY, layer_id)
        if not raw:
            return jsonify({"error": "Layer not found"}), 404
        layer = json.loads(raw)
        layer["active"] = not layer.get("active", False)
        r.hset(LAYERS_KEY, layer_id, json.dumps(layer))
        return jsonify({"status": "toggled", "active": layer["active"]})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ── Markers ──

@app.route("/markers", methods=["GET"])
def list_markers():
    try:
        r = get_redis()
        raw = r.hgetall(MARKERS_KEY)
        markers = []
        for mid, mdata in raw.items():
            try:
                markers.append(json.loads(mdata))
            except Exception:
                pass
        return jsonify({"markers": markers, "count": len(markers)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/markers/add", methods=["POST"])
def add_marker():
    try:
        data = request.json
        if not data or data.get("lat") is None or data.get("lng") is None:
            return jsonify({"error": "lat and lng required"}), 400
        marker_id = str(uuid.uuid4())[:8]
        marker = {
            "id":        marker_id,
            "lat":       data["lat"],
            "lng":       data["lng"],
            "label":     data.get("label", ""),
            "note":      data.get("note", ""),
            "type":      data.get("type", "point"),
            "color":     data.get("color", "#009578"),
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        r = get_redis()
        r.hset(MARKERS_KEY, marker_id, json.dumps(marker))
        return jsonify({"status": "added", "marker": marker})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/markers/<marker_id>", methods=["DELETE"])
def remove_marker(marker_id):
    try:
        r = get_redis()
        if not r.hexists(MARKERS_KEY, marker_id):
            return jsonify({"error": "Marker not found"}), 404
        r.hdel(MARKERS_KEY, marker_id)
        return jsonify({"status": "removed"})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# ── Position tracking ──

@app.route("/position/<source>", methods=["GET"])
def get_position(source):
    try:
        r = get_redis()
        raw = r.get(f"spatial:position:{source}")
        if not raw:
            return jsonify({"error": "No position data"}), 404
        return jsonify(json.loads(raw))
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/position/<source>", methods=["POST"])
def update_position(source):
    try:
        data = request.json
        if not data or data.get("lat") is None or data.get("lng") is None:
            return jsonify({"error": "lat and lng required"}), 400
        position = {
            "source":     source,
            "lat":        data["lat"],
            "lng":        data["lng"],
            "altitude":   data.get("altitude"),
            "speed":      data.get("speed"),
            "heading":    data.get("heading"),
            "accuracy":   data.get("accuracy"),
            "timestamp":  datetime.now(timezone.utc).isoformat(),
            "raw":        data.get("raw", {})
        }
        r = get_redis()
        r.set(f"spatial:position:{source}", json.dumps(position), ex=3600)
        # Append to track history
        r.lpush(f"spatial:track:{source}", json.dumps(position))
        r.ltrim(f"spatial:track:{source}", 0, 999)  # Keep last 1000 positions
        r.publish("events:spatial", json.dumps({
            "event": "position_updated",
            "source": source,
            "lat": data["lat"],
            "lng": data["lng"]
        }))
        return jsonify({"status": "updated", "position": position})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/track/<source>", methods=["GET"])
def get_track(source):
    try:
        r = get_redis()
        raw = r.lrange(f"spatial:track:{source}", 0, 99)
        track = []
        for item in raw:
            try:
                track.append(json.loads(item))
            except Exception:
                pass
        return jsonify({"source": source, "track": track, "count": len(track)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == "__main__":
    seed_default_layers()
    app.run(host="0.0.0.0", port=5002, debug=False)