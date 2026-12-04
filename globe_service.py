"""Globe, aerei, satelliti, terremoti e punti geografici."""

import datetime
import json
import math
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen



runtime = None

def _globe_request(url, data=None, timeout=25):
    body = data.encode("utf-8") if data else None
    request = Request(
        url,
        data=body,
        headers={
            "User-Agent": "NOKK hub globe (github.com/MrFranz2010/ai)",
            "Accept": "application/json, text/plain;q=0.9",
            **(
                {"Content-Type": "application/x-www-form-urlencoded"}
                if body else {}
            ),
        },
    )
    with runtime.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", "replace")


def _globe_cached(key, builder, seconds=None):
    if seconds is None:
        seconds = runtime.GLOBE_CACHE_SECONDS
    now = runtime.time.time()
    with runtime.globe_cache_lock:
        cached = runtime.globe_cache.get(key)
        if cached and now - cached["at"] < seconds:
            return cached["value"]
    value = builder()
    with runtime.globe_cache_lock:
        runtime.globe_cache[key] = {"at": runtime.time.time(), "value": value}
    return value


def _globe_stale(key):
    """The last answer kept for this key, however old: a quota is not an outage."""
    with runtime.globe_cache_lock:
        cached = runtime.globe_cache.get(key)
    return cached["value"] if cached else None


def _globe_since_hours(value):
    """Time window for the dated layers: 1, 24 or 168 hours; 0 means all."""
    try:
        hours = int(value)
    except (TypeError, ValueError):
        return 0
    return hours if hours in (0, 1, 24, 168) else 0


def _globe_radius(value):
    try:
        radius = float(value)
    except (TypeError, ValueError):
        return runtime.GLOBE_DEFAULT_RADIUS_KM
    if not math.isfinite(radius) or radius <= 0:
        return runtime.GLOBE_DEFAULT_RADIUS_KM
    return min(radius, runtime.GLOBE_MAX_RADIUS_KM)


def _globe_center(values):
    """Where the globe is looking: explicit coordinates win over a city name."""
    city = str(values.get("city") or "").strip()
    raw_lat = values.get("lat")
    raw_lon = values.get("lon")
    if raw_lat in (None, "") or raw_lon in (None, ""):
        resolved = runtime.world_city(city or None)
        return resolved["latitude"], resolved["longitude"], resolved["name"]
    try:
        lat = float(raw_lat)
        lon = float(raw_lon)
    except (TypeError, ValueError):
        raise ValueError("Coordinate del globo non valide.") from None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Coordinate del globo fuori intervallo.")
    return lat, lon, city


def _globe_distance_km(lat1, lon1, lat2, lon2):
    """Great-circle distance, for filtering worldwide feeds by radius."""
    radius = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = phi2 - phi1
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    )
    return 2 * radius * math.asin(min(1.0, math.sqrt(a)))


def _globe_aircraft(rows, kind, limit=800):
    items = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        lat, lon = row.get("lat"), row.get("lon")
        if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
            continue
        title = str(row.get("flight") or row.get("hex") or "Aereo").strip()
        meta = []
        altitude = row.get("alt_baro")
        speed = row.get("gs")
        if isinstance(altitude, (int, float)):
            meta.append(f"{round(altitude * 0.3048)} m")
        if isinstance(speed, (int, float)):
            meta.append(f"{round(speed * 1.852)} km/h")
        model = row.get("t")
        if isinstance(model, str) and model.strip():
            meta.append(model.strip())
        item = {
            "lat": float(lat), "lon": float(lon),
            "title": title or "Aereo", "meta": " · ".join(meta),
            "kind": kind, "hex": str(row.get("hex") or ""),
        }
        # The speed in km/h, not only in the label: the globe draws the track
        # the plane has already flown from it, so a trail is there at once.
        if isinstance(speed, (int, float)) and math.isfinite(speed):
            item["speed"] = round(float(speed) * 1.852)
        # The way the aircraft is pointing: the globe draws a small arrow, so a
        # plane does not look like every other dot on the map.
        heading = row.get("track")
        if not isinstance(heading, (int, float)) and isinstance(row.get("true_heading"), (int, float)):
            heading = row.get("true_heading")
        if isinstance(heading, (int, float)) and math.isfinite(heading):
            item["heading"] = float(heading) % 360
        items.append(item)
        if len(items) >= limit:
            break
    return items


def _globe_opensky_aircraft(lat, lon, radius_km):
    """OpenSky as the second source: readsb-style rows from its states."""
    span = max(0.05, radius_km / 111.0)
    lon_span = span / max(0.1, math.cos(math.radians(lat)))
    payload = json.loads(runtime._globe_request(
        "https://opensky-network.org/api/states/all"
        f"?lamin={lat - span:.4f}&lamax={lat + span:.4f}"
        f"&lomin={lon - lon_span:.4f}&lomax={lon + lon_span:.4f}",
        timeout=20,
    ))
    rows = []
    for state in payload.get("states") or []:
        if not isinstance(state, list) or len(state) < 14:
            continue
        state_lon, state_lat = state[5], state[6]
        if not isinstance(state_lat, (int, float)) or not isinstance(state_lon, (int, float)):
            continue
        if runtime._globe_distance_km(lat, lon, state_lat, state_lon) > radius_km:
            continue
        altitude = state[13] if isinstance(state[13], (int, float)) else state[7]
        speed = state[9]
        rows.append({
            "lat": float(state_lat),
            "lon": float(state_lon),
            "flight": str(state[1] or "").strip() or str(state[0] or "").upper(),
            "hex": str(state[0] or ""),
            "alt_baro": altitude * 3.28084 if isinstance(altitude, (int, float)) else None,
            "gs": speed * 1.94384 if isinstance(speed, (int, float)) else None,
            "track": state[10] if isinstance(state[10], (int, float)) else None,
        })
    return runtime._globe_aircraft(rows, "plane")


def globe_flights(lat, lon, radius_km):
    nm = max(10, min(250, int(round(radius_km / 1.852))))
    key = ("flights", round(lat, 2), round(lon, 2), nm)

    def build():
        failures = []
        for name, template in runtime.GLOBE_PLANE_SOURCES:
            try:
                payload = json.loads(runtime._globe_request(template.format(
                    lat=lat, lon=lon, nm=nm,
                )))
                items = runtime._globe_aircraft(payload.get("ac"), "plane")
                if items:
                    return items
                failures.append(f"{name} non ha aerei in zona")
            except Exception as error:  # noqa: BLE001 - the next source may answer
                failures.append(f"{name}: {error}")
        try:
            return runtime._globe_opensky_aircraft(lat, lon, radius_km)
        except Exception as error:  # noqa: BLE001 - report the reason instead
            failures.append(f"OpenSky: {error}")
        raise RuntimeError("Aerei non disponibili: " + "; ".join(failures))

    try:
        return runtime._globe_cached(key, build)
    except RuntimeError:
        # A quota that ran out must not empty the globe: keep the last answer.
        stale = runtime._globe_stale(key)
        if stale is not None:
            return stale
        raise


def globe_military(lat, lon, radius_km):
    def build():
        payload = json.loads(runtime._globe_request("https://api.adsb.lol/v2/mil"))
        items = runtime._globe_aircraft(payload.get("ac"), "military")
        reach = max(radius_km, 400.0)
        return [
            item for item in items
            if runtime._globe_distance_km(lat, lon, item["lat"], item["lon"]) <= reach
        ]

    return runtime._globe_cached(("military", round(lat, 2), round(lon, 2)), build)


def globe_earthquakes(since_hours=0):
    hours = runtime._globe_since_hours(since_hours)
    feed = "2.5_hour" if hours == 1 else ("2.5_week" if hours >= 168 else "2.5_day")

    def build():
        payload = json.loads(runtime._globe_request(
            "https://earthquake.usgs.gov/earthquakes/feed/v1.0/"
            f"summary/{feed}.geojson"
        ))
        items = []
        for feature in payload.get("features") or []:
            if not isinstance(feature, dict):
                continue
            geometry = feature.get("geometry")
            coordinates = (geometry or {}).get("coordinates") or []
            if len(coordinates) < 2:
                continue
            try:
                lon, lat = float(coordinates[0]), float(coordinates[1])
            except (TypeError, ValueError):
                continue
            properties = feature.get("properties") or {}
            magnitude = properties.get("mag")
            meta = f"M {magnitude}" if isinstance(magnitude, (int, float)) else ""
            items.append({
                "lat": lat, "lon": lon, "kind": "quake",
                "title": str(properties.get("place") or "Terremoto"),
                "meta": meta, "magnitude": magnitude,
            })
        return items

    return runtime._globe_cached(("earthquakes", feed), build)


def globe_cameras(lat, lon, radius_km):
    # A node-only query in a city-sized box: asking for ways and relations over
    # a wider area is what made every public mirror answer 502 or time out, and
    # the layer stayed empty.
    delta, limit = runtime._camera_box(radius_km)
    bbox = f"{lat - delta:.4f},{lon - delta:.4f},{lat + delta:.4f},{lon + delta:.4f}"
    query = (
        '[out:json][timeout:30];('
        + "".join(f"{tag}({bbox});" for tag in runtime.CAMERA_QUERY_TAGS)
        + f");out center {limit};"
    )
    key = ("cameras", round(lat, 2), round(lon, 2), delta, limit)

    def build():
        # The query itself needs longer than the other layers: it scans the box
        # for eight tags, and a wide one takes half a minute on a busy mirror.
        payload = runtime._overpass_race(query, timeout=28)
        items = []
        seen = set()
        for element in payload.get("elements") or []:
            if not isinstance(element, dict):
                continue
            tags = element.get("tags") or {}
            point = element.get("center") or {}
            clat = element.get("lat", point.get("lat"))
            clon = element.get("lon", point.get("lon"))
            if not isinstance(clat, (int, float)) or not isinstance(clon, (int, float)):
                continue
            stream = runtime._camera_stream(tags, tags.get("man_made") == "surveillance")
            if not stream or stream in seen:
                continue
            seen.add(stream)
            meta = tags.get("surveillance:type") or tags.get("operator") or "OSM"
            items.append({
                "lat": float(clat), "lon": float(clon), "kind": "camera",
                "title": str(tags.get("name") or "Telecamera"),
                "meta": str(meta), "stream": stream,
            })
        # The radius has to mean something to the list too: the nearest cameras
        # are checked first, and a camera farther than the radius is not shown.
        distanced = sorted(
            ((runtime._globe_distance_km(lat, lon, item["lat"], item["lon"]), item)
             for item in items),
            key=lambda pair: pair[0],
        )
        items = [item for distance, item in distanced if distance <= radius_km]
        # An address on a node is a promise, not a picture: a pole can point at
        # the operator's home page, a switched-off camera or a page built by
        # scripts. Only the ones that hand back a frame are kept.
        live = runtime.camera_live_links([item["stream"] for item in items])
        return [item for item in items if item["stream"] in live]

    try:
        # OSM changes slowly and every check of the pictures costs a fetch: an
        # answer is kept half an hour.
        return runtime._globe_cached(key, build, seconds=1800)
    except RuntimeError:
        # A busy mirror must not empty the layer once it has an answer.
        stale = runtime._globe_stale(key)
        if stale is not None:
            return stale
        raise


def _globe_point_coordinate(value, limit):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError("Coordinate non valide.") from None
    if not math.isfinite(number) or abs(number) > limit:
        raise ValueError("Coordinate non valide.")
    return number


def globe_point(lat, lon):
    """What is at these coordinates: the address the geocoder knows and the
    height of the ground. A geocoder that is busy must not empty the panel, so
    the coordinates are always the answer and the rest arrives when it can."""
    key = ("point", round(lat, 4), round(lon, 4))

    def build():
        place = {
            "lat": lat, "lon": lon, "address": "", "place": "",
            "road": "", "postcode": "", "region": "", "country": "",
            "kind": "", "osm": "", "elevation": None,
        }
        try:
            payload = json.loads(runtime._globe_request(
                runtime.GLOBE_POINT_REVERSE_URL + "?" + urlencode({
                    "format": "jsonv2", "lat": f"{lat:.6f}", "lon": f"{lon:.6f}",
                    "zoom": 18, "addressdetails": 1, "accept-language": "it",
                }),
                timeout=12,
            ))
        except Exception:  # noqa: BLE001 - the coordinates are still an answer
            payload = None
        if isinstance(payload, dict):
            tags = payload.get("address") or {}
            place["address"] = str(payload.get("display_name") or "").strip()
            place["place"] = str(
                tags.get("village") or tags.get("town") or tags.get("city")
                or tags.get("hamlet") or tags.get("municipality") or ""
            ).strip()
            place["road"] = str(tags.get("road") or "").strip()
            place["postcode"] = str(tags.get("postcode") or "").strip()
            place["region"] = str(tags.get("state") or tags.get("county") or "").strip()
            place["country"] = str(tags.get("country") or "").strip()
            place["kind"] = str(
                payload.get("type") or payload.get("category") or ""
            ).replace("_", " ").strip()
            if payload.get("osm_id"):
                place["osm"] = (
                    "https://www.openstreetmap.org/"
                    f"{payload.get('osm_type')}/{payload.get('osm_id')}"
                )
        try:
            heights = json.loads(runtime._globe_request(
                runtime.GLOBE_POINT_ELEVATION_URL + "?" + urlencode({
                    "latitude": f"{lat:.4f}", "longitude": f"{lon:.4f}",
                }),
                timeout=8,
            ))
            values = heights.get("elevation") if isinstance(heights, dict) else None
            if isinstance(values, list) and values and isinstance(values[0], (int, float)):
                place["elevation"] = float(values[0])
        except Exception:  # noqa: BLE001 - a missing height is not a failure
            pass
        return place

    # A place does not move: one call per fifty metres is enough for an hour.
    return runtime._globe_cached(key, build, seconds=3600)


def globe_radio(lat, lon):
    def build():
        payload = json.loads(runtime._globe_request(
            "https://de1.api.radio-browser.info/json/stations/search?"
            + urlencode({
                "geo_lat": f"{lat:.4f}", "geo_long": f"{lon:.4f}",
                "limit": 12, "hidebroken": "true", "order": "distance",
            })
        ))
        items = []
        for station in payload or []:
            if not isinstance(station, dict):
                continue
            stream = station.get("url_resolved") or station.get("url")
            if not isinstance(stream, str) or not stream.startswith(("http://", "https://")):
                continue
            meta = " · ".join(filter(None, (
                str(station.get("country") or "").strip(),
                f"{station.get('bitrate')} kbps" if station.get("bitrate") else "",
                str(station.get("tags") or "").replace(",", " · ")[:60],
            )))
            items.append({
                "title": str(station.get("name") or "Radio").strip(),
                "meta": meta, "url": stream, "kind": "station",
                "uuid": str(station.get("stationuuid") or ""),
            })
        return items

    return runtime._globe_cached(("radio", round(lat, 1), round(lon, 1)), build)


def globe_satellites(group="stations"):
    """TLE from CelesTrak: the station catalogue or the Starlink shell."""
    group = "starlink" if group == "starlink" else "stations"
    limit = 160 if group == "starlink" else 80

    def build():
        text = runtime._globe_request(
            "https://celestrak.org/NORAD/elements/gp.php"
            f"?GROUP={group}&FORMAT=tle"
        )
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        items = []
        index = 0
        while index + 2 < len(lines) and len(items) < limit:
            name, line1, line2 = lines[index:index + 3]
            if line1.startswith("1 ") and line2.startswith("2 "):
                items.append({"title": name, "line1": line1, "line2": line2})
                index += 3
            else:
                index += 1
        return items

    return runtime._globe_cached(
        ("satellites", group), build, seconds=runtime.GLOBE_CACHE_SECONDS * 10
    )


def globe_events(since_hours=0):
    """Natural events worldwide, from NASA EONET (no key needed)."""
    hours = runtime._globe_since_hours(since_hours)
    cutoff = None
    if hours:
        cutoff = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=hours)

    def build():
        payload = json.loads(runtime._globe_request(
            "https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=400"
        ))
        items = []
        for event in payload.get("events") or []:
            if not isinstance(event, dict):
                continue
            geometry = (event.get("geometry") or [{}])[-1]
            if not isinstance(geometry, dict):
                continue
            coordinates = geometry.get("coordinates") or []
            lat = lon = None
            if geometry.get("type") == "Point":
                if len(coordinates) >= 2:
                    lon, lat = coordinates[0], coordinates[1]
            elif geometry.get("type") == "Polygon":
                ring = coordinates[0] if coordinates else []
                point = ring[0] if ring else []
                if len(point) >= 2:
                    lon, lat = point[0], point[1]
            if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
                continue
            categories = event.get("categories") or []
            category = ""
            if categories and isinstance(categories[0], dict):
                category = str(categories[0].get("title") or "")
            raw_date = str(geometry.get("date") or "")
            if cutoff is not None:
                try:
                    seen = datetime.datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if seen < cutoff:
                    continue
            date = raw_date[:10]
            meta = " · ".join(filter(None, (category, date)))
            items.append({
                "lat": float(lat), "lon": float(lon), "kind": "event",
                "title": str(event.get("title") or "Evento naturale"),
                "meta": meta,
            })
            if len(items) >= 400:
                break
        return items

    return runtime._globe_cached(("events", hours), build, seconds=300)


def globe_radar():
    """The latest RainViewer radar frame: a raster overlay, not points."""
    def build():
        payload = json.loads(runtime._globe_request(
            "https://api.rainviewer.com/public/weather-maps.json"
        ))
        past = ((payload.get("radar") or {}).get("past")) or []
        if not past:
            raise RuntimeError("Il radar meteo non ha frame disponibili.")
        frame = past[-1] or {}
        host = str(payload.get("host") or "https://tilecache.rainviewer.com").rstrip("/")
        path = str(frame.get("path") or "")
        if not host.startswith("https://") or not path.startswith("/"):
            raise RuntimeError("Il radar meteo ha risposto in modo inatteso.")
        steps = []
        for entry in past[-13:]:
            entry = entry if isinstance(entry, dict) else {}
            entry_path = str(entry.get("path") or "")
            if not entry_path.startswith("/"):
                continue
            steps.append({
                "time": entry.get("time"),
                "tiles": f"{host}{entry_path}/256/{{z}}/{{x}}/{{y}}/2/1_1.png",
            })
        return {
            "tiles": f"{host}{path}/256/{{z}}/{{x}}/{{y}}/2/1_1.png",
            "time": frame.get("time"),
            "frames": len(past),
            "steps": steps,
        }

    return runtime._globe_cached(("radar",), build, seconds=300)


def globe_nearby(values):
    """What is happening around home: one answer for the hub widget."""
    saved = runtime.load_config_file()
    city = str(values.get("city") or saved.get("weather_city") or "").strip()
    raw_lat, raw_lon = values.get("lat"), values.get("lon")
    if raw_lat in (None, "") or raw_lon in (None, ""):
        if not city:
            return {
                "action": "nearby",
                "configured": False,
                "center": {"lat": None, "lon": None, "name": ""},
                "radius_km": 0,
                "count": 0,
                "items": [],
                "viewport": "city",
            }
        lat, lon, name = runtime._globe_center({"city": city})
    else:
        lat, lon, name = runtime._globe_center(values)
    radius = runtime._globe_radius(values.get("radius") or runtime.GLOBE_DEFAULT_RADIUS_KM)

    def near(entries):
        return [
            item for item in entries
            if runtime._globe_distance_km(lat, lon, item["lat"], item["lon"]) <= radius
        ]

    def build():
        rows = []
        for kind, label in (
            ("flights", "Aerei"),
            ("earthquakes", "Terremoti"),
            ("events", "Eventi"),
        ):
            try:
                if kind == "flights":
                    entries = runtime.globe_flights(lat, lon, radius)
                elif kind == "earthquakes":
                    entries = near(runtime.globe_earthquakes(168))
                else:
                    entries = near(runtime.globe_events(168))
            except Exception:  # noqa: BLE001 - one broken feed must not hide the others
                continue
            rows.append({
                "kind": kind,
                "title": label,
                "meta": str(len(entries)),
                "count": len(entries),
                "sample": str(entries[0].get("title") or "") if entries else "",
            })
        return rows

    items = runtime._globe_cached(
        ("nearby", round(lat, 2), round(lon, 2), int(radius)), build, seconds=120,
    )
    return {
        "action": "nearby",
        "configured": True,
        "center": {"lat": lat, "lon": lon, "name": name},
        "radius_km": radius,
        "count": len(items),
        "items": items,
        "viewport": "city",
    }


def globe_data(values):
    """One answer for every native layer of the hub's globe."""
    action = str(values.get("action") or "flights").strip().lower()
    if action not in runtime.GLOBE_ACTIONS:
        raise ValueError(
            "Scegli aerei, militari, satelliti, telecamere, terremoti o radio."
        )
    if action == "nearby":
        return runtime.globe_nearby(values)
    since = runtime._globe_since_hours(values.get("since"))
    lat, lon, name = runtime._globe_center(values)
    radius = runtime._globe_radius(values.get("radius"))
    world_wide = action in ("satellites", "starlink", "earthquakes", "events", "radar")
    if action == "flights":
        items = runtime.globe_flights(lat, lon, radius)
    elif action == "military":
        items = runtime.globe_military(lat, lon, radius)
    elif action == "earthquakes":
        items = runtime.globe_earthquakes(since)
    elif action == "events":
        items = runtime.globe_events(since)
    elif action == "cameras":
        items = runtime.globe_cameras(lat, lon, radius)
    elif action == "radio":
        items = runtime.globe_radio(lat, lon)
    elif action == "starlink":
        items = runtime.globe_satellites("starlink")
    elif action == "radar":
        items = []
    else:
        items = runtime.globe_satellites()
    result = {
        "action": action,
        "center": {"lat": lat, "lon": lon, "name": name},
        "radius_km": radius,
        "viewport": "world" if world_wide else "city",
        "count": len(items),
        "items": items,
    }
    if action == "radar":
        radar = runtime.globe_radar()
        result.update(
            tiles=radar["tiles"],
            time=radar["time"],
            frames=radar["frames"],
            steps=radar["steps"],
        )
        result["count"] = radar["frames"]
    return result
