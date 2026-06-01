import os
from typing import Dict, Any, List, Optional
from urllib.parse import quote_plus
from datetime import datetime, timezone
import importlib

import requests
from flask import Flask, request, jsonify, send_from_directory

# ---- Optional: auto-load .env ----
try:
    dotenv = importlib.import_module("dotenv")
    dotenv.load_dotenv()
except Exception:
    pass

# ---- Config ----
TM_API_KEY   = os.getenv("TICKETMASTER_API_KEY", "").strip()
MAPS_API_KEY = os.getenv("MAPS_API_KEY", "").strip()

TM_BASE = "https://app.ticketmaster.com/discovery/v2"
SEGMENT_IDS: Dict[str, Optional[str]] = {
    "Music": "KZFzniwnSyZfZ7v7nJ",
    "Sports": "KZFzniwnSyZfZ7v7nE",
    "Arts & Theatre": "KZFzniwnSyZfZ7v7na",
    "Film": "KZFzniwnSyZfZ7v7nn",
    "Miscellaneous": "KZFzniwnSyZfZ7v7n1",
    "Default": None,
}

# ---- Pure-Python geohash (no extra deps) ----
_B32 = "0123456789bcdefghjkmnpqrstuvwxyz"
def geohash_encode(lat: float, lon: float, precision: int = 7) -> str:
    lat_i = [-90.0, 90.0]
    lon_i = [-180.0, 180.0]
    bits = [16, 8, 4, 2, 1]
    is_lon, bit, ch = True, 0, 0
    out = []
    while len(out) < precision:
        if is_lon:
            mid = (lon_i[0] + lon_i[1]) / 2
            if lon > mid:
                ch |= bits[bit]; lon_i[0] = mid
            else:
                lon_i[1] = mid
        else:
            mid = (lat_i[0] + lat_i[1]) / 2
            if lat > mid:
                ch |= bits[bit]; lat_i[0] = mid
            else:
                lat_i[1] = mid
        is_lon = not is_lon
        if bit < 4: bit += 1
        else:
            out.append(_B32[ch]); bit = 0; ch = 0
    return "".join(out)

# ---- App & static lookup ----
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CANDIDATE_DIRS = [
    BASE_DIR,
    os.path.join(BASE_DIR, "templates"),
    os.path.join(BASE_DIR, "static"),
    os.path.join(BASE_DIR, "public"),
    os.path.join(BASE_DIR, "frontend"),
]
app = Flask(__name__, static_folder=None)

def _find_dir_with(filename: str) -> Optional[str]:
    for d in CANDIDATE_DIRS:
        p = os.path.join(d, filename)
        if os.path.isfile(p):
            return d
    return None

@app.route("/")
def home():
    d = _find_dir_with("index.html")
    if not d:
        return "index.html not found in project root, templates/, static/, public/ or frontend/.", 404
    return send_from_directory(d, "index.html")

@app.route("/<path:filename>")
def assets(filename: str):
    d = _find_dir_with(filename)
    if not d:
        return "File not found.", 404
    return send_from_directory(d, filename)

@app.route("/favicon.ico")
def favicon():
    return ("", 204)

@app.route("/.well-known/<path:_rest>")
def well_known(_rest: str):
    return ("", 204)

# ---- Geocoding (typed address via Google) ----
@app.route("/api/geocode")
def api_geocode():
    address = request.args.get("address", "").strip()
    if not address:
        return jsonify({"error": "Missing address."}), 400
    if not MAPS_API_KEY:
        return jsonify({"error": "Server missing MAPS_API_KEY"}), 500
    try:
        resp = requests.get(
            "https://maps.googleapis.com/maps/api/geocode/json",
            params={"address": address, "key": MAPS_API_KEY, "region": "us"},
            timeout=8,
        )
        data = resp.json() if resp.ok else {}
    except requests.RequestException as e:
        return jsonify({"error": f"Geocoding request failed: {e}"}), 502
    status = data.get("status")
    results = data.get("results") or []
    if status != "OK" or not results:
        return jsonify({"error": "Geocoding failed", "status": status, "message": data.get("error_message")}), 502
    loc = results[0]["geometry"]["location"]
    return jsonify({
        "lat": str(loc["lat"]),
        "lon": str(loc["lng"]),
        "formatted_address": results[0].get("formatted_address"),
    })

# ---- Classification helpers ----
def _map_to_category(cls: Dict[str, Any]) -> str:
    """Map TM classification to one of our 5 categories"""
    names = []
    for k in ("segment", "genre", "type", "subGenre", "subType"):
        nm = (cls.get(k) or {}).get("name")
        if nm: names.append(nm.lower())

    def has(substr: str) -> bool:
        return any(substr in n for n in names)

    if has("music"): return "Music"
    if has("sport"): return "Sports"
    if has("arts & theatre") or has("arts & theater") or has("arts"): return "Arts & Theatre"
    if has("film") or has("movie") or has("cinema"): return "Film"
    return "Miscellaneous"

def _canon_category(name: Optional[str]) -> Optional[str]:
    """Canonicalize a category name to one of our 5"""
    if not name: return None
    n = name.strip().lower()
    if "music" in n: return "Music"
    if "sport" in n: return "Sports"
    if "film" in n or "movie" in n or "cinema" in n: return "Film"
    if "arts & theatre" in n or "arts & theater" in n or "arts" in n: return "Arts & Theatre"
    if "misc" in n: return "Miscellaneous"
    return None

# ---- API: Search ----
@app.route("/api/search")
def search_events():
    keyword = request.args.get("keyword", "").strip()
    lat = request.args.get("lat", "").strip()
    lon = request.args.get("lon", "").strip()
    radius = request.args.get("radius", "").strip() or "10"
    category = request.args.get("category", "Default").strip()
    
    if not keyword or not lat or not lon:
        return jsonify({"error": "Missing required params (keyword/lat/lon)."}), 400
    if not TM_API_KEY:
        return jsonify({"error": "Server missing TICKETMASTER_API_KEY"}), 500

    try:
        gp = geohash_encode(float(lat), float(lon), 7)
    except Exception:
        return jsonify({"error": "Invalid coordinates."}), 400

    params = {
        "apikey": TM_API_KEY,
        "keyword": keyword,
        "radius": radius,
        "unit": "miles",
        "geoPoint": gp,
        "sort": "date,asc",
        "size": 20,
    }
    seg = SEGMENT_IDS.get(category)
    if seg: 
        params["segmentId"] = seg

    try:
        resp = requests.get(f"{TM_BASE}/events.json", params=params, timeout=12)
        data = resp.json() if resp.ok else {}
    except Exception:
        data = {}

    events: List[Dict[str, Any]] = []
    for e in data.get("_embedded", {}).get("events", []):
        start = (e.get("dates") or {}).get("start") or {}
        local_date = start.get("localDate") or ""
        local_time = start.get("localTime") or ""

        venue_name = ""
        vens = (e.get("_embedded") or {}).get("venues") or []
        if vens:
            venue_name = (vens[0] or {}).get("name") or ""

        cls = (e.get("classifications") or [{}])[0] or {}
        cat = _map_to_category(cls)

        icon = ""
        for im in e.get("images") or []:
            if im.get("url"): 
                icon = im["url"]
                break

        events.append({
            "id": e.get("id"),
            "name": e.get("name"),
            "date": local_date,
            "time": local_time,
            "icon": icon,
            "genre": cat,
            "venue": venue_name,
            "url": e.get("url"),
        })

    return jsonify({"count": len(events), "events": events})

# ---- API: Event details ----
@app.route("/api/event")
def event_details():
    event_id = request.args.get("id", "").strip()
    sel_cat  = request.args.get("cat", "").strip()
    
    if not event_id:
        return jsonify({"error": "Missing event id."}), 400
    if not TM_API_KEY:
        return jsonify({"error": "Server missing TICKETMASTER_API_KEY"}), 500

    try:
        resp = requests.get(
            f"{TM_BASE}/events/{event_id}.json", 
            params={"apikey": TM_API_KEY}, 
            timeout=12
        )
        data = resp.json() if resp.ok else {}
    except Exception:
        data = {}

    # Extract basic fields
    out: Dict[str, Any] = {
        "title": data.get("name"),
        "buyUrl": data.get("url"),  # Always include if TM provides it
        "status": "",
        "seatmap": (data.get("seatmap") or {}).get("staticUrl"),
        "date": "",
        "artists": [],
        "venue": "",
        "genres": "",
        "priceRange": None,
    }

    # Status code normalization
    status_raw = ((data.get("dates") or {}).get("status") or {}).get("code")
    if status_raw:
        # Normalize "cancelled" to "canceled"
        out["status"] = status_raw.lower().strip().replace("cancelled", "canceled")

    # Date
    start = (data.get("dates") or {}).get("start") or {}
    ld, lt = start.get("localDate"), start.get("localTime")
    out["date"] = f"{ld} {lt}" if ld and lt else (ld or "")

    # Artists/Attractions
    for a in (data.get("_embedded") or {}).get("attractions") or []:
        nm, u = a.get("name"), a.get("url")
        if nm: 
            out["artists"].append({"name": nm, "url": u})

    # Venue
    vens = (data.get("_embedded") or {}).get("venues") or []
    if vens:
        out["venue"] = (vens[0] or {}).get("name") or ""

    # Genres: primary = selected dropdown (if not Default) else infer from classifications
    # secondary = first specific type that doesn't duplicate the category
    cls_list = data.get("classifications") or []
    names: List[str] = []
    cats_found: List[str] = []
    
    for cls in cls_list:
        for key in ("subGenre", "genre", "type", "subType", "segment"):
            nm = ((cls or {}).get(key) or {}).get("name")
            if nm:
                nm = nm.strip()
                names.append(nm)
                canon = _canon_category(nm)
                if canon:
                    cats_found.append(canon)

    # Determine primary category
    sel_cat_norm = _canon_category(sel_cat) if sel_cat else None
    primary = None
    
    if sel_cat_norm and sel_cat.lower() != "default":
        primary = sel_cat_norm
    else:
        # Prefer categories in this order
        for preferred in ("Music", "Sports", "Arts & Theatre", "Film", "Miscellaneous"):
            if preferred in cats_found:
                primary = preferred
                break
    
    if not primary:
        primary = "Miscellaneous"

    # Determine secondary (specific type)
    secondary = None
    for nm in names:
        low = nm.lower()
        if low in ("other", "undefined"): 
            continue
        if _canon_category(nm) == primary: 
            continue
        secondary = nm
        break

    out["genres"] = f"{primary} | {secondary}" if secondary else primary

    # Price range
    pr = (data.get("priceRanges") or [])
    if pr:
        first_pr = pr[0] or {}
        mn, mx, cur = first_pr.get("min"), first_pr.get("max"), first_pr.get("currency")
        if mn is not None and mx is not None and cur:
            out["priceRange"] = f"{mn} - {mx} {cur}"

    return jsonify(out)

# ---- API: Venue details ----
@app.route("/api/venue")
def venue_details():
    name = request.args.get("name", "").strip()
    if not name:
        return jsonify({"error": "Missing venue name."}), 400
    if not TM_API_KEY:
        return jsonify({"error": "Server missing TICKETMASTER_API_KEY"}), 500
        
    try:
        resp = requests.get(
            f"{TM_BASE}/venues.json", 
            params={"apikey": TM_API_KEY, "keyword": name}, 
            timeout=12
        )
        data = resp.json() if resp.ok else {}
    except Exception:
        data = {}

    venues = (data.get("_embedded") or {}).get("venues") or []
    if not venues:
        return jsonify({"found": False})

    v = venues[0] or {}
    addr = v.get("address", {}) or {}
    city = (v.get("city") or {}).get("name") or ""
    state = (v.get("state") or {}).get("stateCode") or ""
    postal = v.get("postalCode") or ""
    line1 = addr.get("line1") or ""
    
    # Build Google Maps link
    maps_q = " ".join([p for p in [v.get("name"), line1, city, state, postal] if p])
    maps_link = f"https://www.google.com/maps/search/?api=1&query={quote_plus(maps_q)}"
    
    # More events link - prefer venue URL, fallback to TM search
    venue_url = v.get("url")
    more_events_link = venue_url or f"https://www.ticketmaster.com/search?q={quote_plus(name)}"

    # Venue image/logo
    img_url = None
    for im in (v.get("images") or []):
        u = im.get("url")
        if u: 
            img_url = u
            break

    return jsonify({
        "found": True,
        "name": v.get("name") or name,
        "address": line1 or None,
        "cityState": (f"{city}, {state}".strip(", ") if (city or state) else None),
        "postalCode": postal or None,
        "mapsUrl": maps_link,
        "moreEventsUrl": more_events_link,
        "imageUrl": img_url,
    })

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080, debug=True)