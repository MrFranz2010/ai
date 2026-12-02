"use strict";

/* Occhio di dio, pagina a sé: il globo è nativo (MapLibre + satellite.js
   inclusi), i dati arrivano dalle fonti pubbliche lette dal server NOKK.
   God's Eye View resta un'integrazione opzionale. */

const STORAGE_KEY = "nokk-globe-v1";
const IMAGERY_TILES =
  "https://server.arcgisonline.com/ArcGIS/rest/services/"
  + "World_Imagery/MapServer/tile/{z}/{y}/{x}";
/* The imagery is a photograph: it carries no names at all. The names come from
   the vector tiles of OpenFreeMap (OpenStreetMap data, no key): the cities are
   drawn on the canvas (see drawPlaceNames), the water and the streets by two
   style layers. Sized by zoom, so a town has a name at every distance. */
const LABEL_TILES = "https://tiles.openfreemap.org/planet";
const LABEL_GLYPHS = "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf";
const LABEL_FONTS = ["Noto Sans Regular"];
const LABEL_HALO = "rgba(4, 8, 14, .92)";
const LABEL_WATER_LAYER = {
  id: "globe-water-label",
  type: "symbol",
  source: "labels",
  "source-layer": "water_name",
  /* From the first zoom, not from the fourth: a source loads the tiles only
     for the layers that want them, and the city names are read back from those
     very tiles. With every symbol layer starting at z4, a globe seen from far
     away had no tile at all and therefore no name. */
  minzoom: 1,
  filter: ["has", "name"],
  layout: {
    "text-field": ["coalesce", ["get", "name:it"], ["get", "name"]],
    "text-font": LABEL_FONTS,
    "text-size": ["interpolate", ["linear"], ["zoom"], 5, 11, 12, 15],
    "text-letter-spacing": 0.08,
  },
  paint: {
    "text-color": "#dbefff",
    "text-halo-color": LABEL_HALO,
    "text-halo-width": 1.5,
  },
};
const LABEL_STREET_LAYER = {
  id: "globe-street-label",
  type: "symbol",
  source: "labels",
  "source-layer": "transportation_name",
  minzoom: 15,
  filter: ["has", "name"],
  layout: {
    "text-field": ["coalesce", ["get", "name:it"], ["get", "name"]],
    "text-font": LABEL_FONTS,
    "text-size": ["interpolate", ["linear"], ["zoom"], 15, 10, 19, 13],
    "symbol-placement": "line",
    "text-rotation-alignment": "map",
    "text-pitch-alignment": "map",
  },
  paint: {
    "text-color": "#ffffff",
    "text-halo-color": LABEL_HALO,
    "text-halo-width": 1.5,
  },
};
const LABEL_LAYERS = [LABEL_WATER_LAYER.id, LABEL_STREET_LAYER.id];
/* Esri serves its imagery down to z19 in most cities: the old z6 cap was what
   made every zoom past the wide view pixelated. */
const IMAGERY_MAX_ZOOM = 19;
const SATELLITE_REFRESH_MS = 3000;
const DEFAULT_VIEW = { center: [9.19, 45.46], zoom: 2.2 };

const LAYERS = [
  {
    action: "flights", label: "Aerei", source: "adsb.lol",
    color: "--accent", radius: 4,
    empty: "Nessun aereo ricevuto adesso.",
  },
  {
    action: "military", label: "Militari", source: "adsb.lol",
    color: "--hub-danger", radius: 5,
    empty: "Nessun traffico militare in zona.",
  },
  {
    action: "satellites", label: "Satelliti", source: "CelesTrak",
    color: "--text", radius: 3,
    empty: "Nessun satellite dal catalogo.",
  },
  {
    action: "cameras", label: "Telecamere", source: "OpenStreetMap",
    /* Amber on purpose: grey 3px dots disappear on satellite imagery. */
    color: "--globe-camera", radius: 4,
    empty: "Nessuna telecamera in diretta qui: allarga il raggio.",
  },
  {
    action: "earthquakes", label: "Terremoti", source: "USGS",
    color: "--hub-danger", radius: 4,
    empty: "Nessun terremoto nelle ultime 24 ore.",
  },
  {
    action: "radio", label: "Radio", source: "Radio Browser",
    color: "--accent", radius: 4,
    empty: "Nessuna stazione trovata.",
  },
  {
    action: "events", label: "Eventi", source: "NASA EONET",
    color: "--hub-danger", radius: 5,
    empty: "Nessun evento naturale aperto.",
  },
  {
    action: "radar", label: "Radar meteo", source: "RainViewer",
    color: "--accent", radius: 0, raster: true,
    empty: "Radar non disponibile.",
  },
];

const SATELLITE_ACTIONS = ["satellites", "starlink"];
/* These layers read a worldwide feed: the city and the radius cannot change
   what they show, so their fields are hidden instead of lying to the user. */
const WORLD_ACTIONS = ["satellites", "starlink", "earthquakes", "events", "radar"];
const DATED_ACTIONS = ["events", "earthquakes"];
const REFRESH_ACTIONS = ["flights", "military", "events", "radar"];
const REFRESH_MS = 60 * 1000;
const RADAR_REFRESH_MS = 5 * 60 * 1000;
const refreshTimers = new Map();
let here = null;
/* Where the person really is, once the browser has said it. It survives
   typing a city: the globe may look elsewhere, the dot stays on the person. */
let myPosition = null;
let lastCenter = null;

/* One entry per thing: the planes are the "Aerei" layer and the cameras are
   the "Telecamere" layer, so they are not repeated here as tools. */
const TOOLS = [
  { action: "images", label: "Immagini", source: "Wikipedia" },
  { action: "measure", label: "Misura", source: "Righello" },
  { action: "gev_embed", label: "God's Eye View", source: "MCP locale" },
];

const els = {
  map: document.getElementById("globe-map"),
  readout: document.getElementById("globe-readout"),
  hint: document.getElementById("globe-hint"),
  city: document.getElementById("globe-city"),
  cityField: document.getElementById("globe-city-field"),
  radius: document.getElementById("globe-radius"),
  radiusField: document.getElementById("globe-radius-field"),
  since: document.getElementById("globe-since"),
  sinceField: document.getElementById("globe-since-field"),
  radarBar: document.getElementById("radar-bar"),
  radarPlay: document.getElementById("radar-play"),
  radarRange: document.getElementById("radar-range"),
  radarTime: document.getElementById("radar-time"),
  show: document.getElementById("globe-show"),
  here: document.getElementById("globe-here"),
  locate: document.getElementById("globe-locate"),
  query: document.getElementById("globe-query"),
  queryField: document.getElementById("globe-query-field"),
  layerList: document.getElementById("layer-list"),
  toolList: document.getElementById("tool-list"),
  sourceList: document.getElementById("source-list"),
  sourceCheck: document.getElementById("source-check"),
  panel: document.getElementById("globe-panel"),
  panelTitle: document.getElementById("panel-title"),
  panelBody: document.getElementById("panel-body"),
  panelClose: document.getElementById("panel-close"),
  settings: document.getElementById("globe-settings"),
  settingsButton: document.getElementById("settings-button"),
  settingsClose: document.getElementById("settings-close"),
  godseyeUrl: document.getElementById("godseye-url"),
  godseyeSave: document.getElementById("godseye-save"),
  godseyeStatus: document.getElementById("godseye-status"),
  godseyeOpen: document.getElementById("godseye-open"),
  streamUrl: document.getElementById("stream-url"),
  streamName: document.getElementById("stream-name"),
  streamPlay: document.getElementById("stream-play"),
  streamStatus: document.getElementById("stream-status"),
  themeSelect: document.getElementById("theme-select"),
  audio: document.getElementById("player"),
  measureBar: document.getElementById("measure-bar"),
  measureTotal: document.getElementById("measure-total"),
  measureUndo: document.getElementById("measure-undo"),
  measureClear: document.getElementById("measure-clear"),
  viewer: document.getElementById("globe-viewer"),
  viewerTitle: document.getElementById("viewer-title"),
  viewerMeta: document.getElementById("viewer-meta"),
  viewerNote: document.getElementById("viewer-note"),
  viewerImage: document.getElementById("viewer-image"),
  viewerEmpty: document.getElementById("viewer-empty"),
  viewerClose: document.getElementById("viewer-close"),
  viewerPrev: document.getElementById("viewer-prev"),
  viewerNext: document.getElementById("viewer-next"),
  viewerRefresh: document.getElementById("viewer-refresh"),
  viewerLink: document.getElementById("viewer-link"),
};

let map = null;
let layersReady = false;
/* Several layers can be on at once, and none at all: the rail's rows are
   switches, not a selection. `activeAction` is only the one whose list leads
   the panel, and the one the city field reloads around. */
let enabledActions = ["flights"];
let activeAction = "flights";
let activeTool = null;
const loadTokens = new Map();
/* The last answer of each layer, so the panel can list them all together. */
const layerViews = new Map();
let satelliteTles = [];
let satelliteTimer = null;
let cameraTimer = null;
let cameraIndex = -1;
let satelliteItems = [];
let focusedSatellite = null;
let layerSummary = "";
let lastView = null;
let lastInsetKey = "";
let resizeTimer = null;
let stream = { url: "", name: "" };
let inspectedPoint = null;
let panelPinned = false;
/* The ruler: a path of any length. Two points are the usual case, more are
   allowed because a route is a path, not a line. */
let measureActive = false;
let measurePoints = [];

/* Settings kept on this device: the chosen layer, the city and the radius. */

function loadPrefs() {
  try {
    const stored = JSON.parse(localStorage.getItem(STORAGE_KEY) || "null");
    return stored && typeof stored === "object" ? stored : {};
  } catch {
    return {};
  }
}

function savePrefs() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify({
      action: activeAction,
      actions: enabledActions,
      city: els.city.value.trim(),
      radius: els.radius.value,
    }));
  } catch {
    /* private mode: the choice lasts for the session */
  }
}

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function setStatus(text) {
  els.readout.textContent = text;
}

function escapeHtml(value) {
  return String(value || "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[character]));
}

function cssVar(name, fallback) {
  const value = getComputedStyle(document.documentElement)
    .getPropertyValue(name).trim();
  return value || fallback;
}

function layerFor(action) {
  return LAYERS.find((layer) => layer.action === action) || null;
}

/* Map: Esri imagery on a real globe, points on top. */

function createMap() {
  if (map || typeof maplibregl === "undefined") return map;
  map = new maplibregl.Map({
    container: els.map,
    style: {
      version: 8,
      projection: { type: "globe" },
      glyphs: LABEL_GLYPHS,
      sources: {
        imagery: {
          type: "raster",
          tiles: [IMAGERY_TILES],
          tileSize: 256,
          minzoom: 0,
          maxzoom: IMAGERY_MAX_ZOOM,
          attribution: "Imagery © Esri",
        },
        labels: {
          type: "vector",
          url: LABEL_TILES,
          attribution: "Nomi © OpenStreetMap contributors · OpenFreeMap",
        },
      },
      layers: [
        { id: "imagery", type: "raster", source: "imagery" },
        LABEL_WATER_LAYER,
        LABEL_STREET_LAYER,
      ],
    },
    center: DEFAULT_VIEW.center,
    zoom: DEFAULT_VIEW.zoom,
    minZoom: 1,
    maxZoom: IMAGERY_MAX_ZOOM,
    maxPitch: 0,
    dragRotate: false,
    attributionControl: { compact: true },
  });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
  map.addControl(new maplibregl.ScaleControl({ maxWidth: 110, unit: "metric" }), "bottom-right");
  /* The points never wait for the style: they live on the canvas above. Only
     the radar tiles need a real style layer, and on iPad Safari the load event
     can arrive before the style is ready, so it is watched instead. */
  map.on("load", () => {
    map.resize();
    schedulePins();
  });
  const markStyleReady = () => {
    if (layersReady || !map) return;
    try {
      if (!map.isStyleLoaded()) return;
    } catch {
      return;
    }
    layersReady = true;
    placeNamesAt = 0;
    map.resize();
    if (activeAction === "radar" && lastView && lastView.data) {
      showRadar(lastView.data);
    }
  };
  const styleWatcher = window.setInterval(() => {
    markStyleReady();
    if (layersReady) window.clearInterval(styleWatcher);
  }, 300);
  map.on("render", schedulePins);
  /* The panel and the rail resize the stage: the canvas has to follow, or the
     points stay off the visible part of the map. */
  if (typeof ResizeObserver !== "undefined" && els.map.parentElement) {
    new ResizeObserver(() => scheduleResize()).observe(els.map.parentElement);
  }
  window.addEventListener("resize", scheduleResize);
  map.on("click", handleMapClick);
  map.on("idle", () => {
    els.hint.hidden = true;
  });
  map.on("error", (event) => {
    const message = String((event && event.error && event.error.message) || "");
    if (!message || /abort/i.test(message)) return;
    if (/tile|fetch|network/i.test(message)) {
      setStatus("Immagini non raggiungibili: controllo la connessione.");
    }
  });
  return map;
}

/* The points are drawn on a 2D canvas over the map, not as MapLibre layers.
   A style layer only exists once the style has loaded, and on iPad Safari the
   load event can arrive before that: the layers were never built, so the globe
   stayed empty while the panel listed every point. A canvas has no such
   dependency: it follows the map and draws whatever the last answer was. */

const pinCanvas = document.getElementById("globe-pins");
const pinItems = new Map();
let pinFrame = 0;
let projectedPins = [];

function schedulePins() {
  if (pinFrame) return;
  pinFrame = window.requestAnimationFrame(() => {
    pinFrame = 0;
    drawPins();
  });
}

function angularDistance(lat1, lon1, lat2, lon2) {
  const radians = Math.PI / 180;
  const dLat = (lat2 - lat1) * radians;
  const dLon = (lon2 - lon1) * radians;
  const a = Math.sin(dLat / 2) ** 2
    + Math.cos(lat1 * radians) * Math.cos(lat2 * radians) * Math.sin(dLon / 2) ** 2;
  return 2 * Math.asin(Math.min(1, Math.sqrt(a))) / radians;
}

function pinRadius(radius) {
  const zoom = map ? map.getZoom() : 3;
  return Math.max(3.2, radius * Math.min(2, Math.max(1, zoom / 5)));
}

/* Where a point really is on this screen, or nothing.

   On a globe the far half of the world is hidden by the sphere, but it still
   projects onto the very same pixels as the near half. Only the angular
   distance was checked, and only while zoomed out, so zooming in made pins on
   the other side of the planet clickable over empty ocean. Unprojecting the
   pixel tells which place MapLibre thinks it is drawing there: when it is not
   the point's own place, the point is behind the horizon. */
function projectVisible(item, width, height) {
  if (!map || !item || !Number.isFinite(item.lat) || !Number.isFinite(item.lon)) {
    return null;
  }
  const centre = map.getCenter();
  if (angularDistance(centre.lat, centre.lng, item.lat, item.lon) > 86) return null;
  let point;
  try {
    point = map.project([item.lon, item.lat]);
  } catch {
    return null;
  }
  if (!Number.isFinite(point.x) || !Number.isFinite(point.y)) return null;
  if (point.x < -30 || point.y < -30 || point.x > width + 30 || point.y > height + 30) {
    return null;
  }
  let under;
  try {
    under = map.unproject(point);
  } catch {
    return null;
  }
  if (!under || !Number.isFinite(under.lat) || !Number.isFinite(under.lng)) return null;
  if (angularDistance(under.lat, under.lng, item.lat, item.lon) > 5) return null;
  return point;
}

/* City names on the canvas.
   The names come from the same OpenFreeMap vector tiles, but they are drawn
   here, beside the pins, instead of by a style symbol layer: on some devices
   the symbol layers never arrived and the globe kept the imagery with no name
   at all. The canvas is redrawn on every frame, so a name cannot be lost the
   same way. */
const PLACE_STYLES = {
  /* A country name is a landmark of the wide view: once a region is on the
     map, a continent-sized "Italia" across the towns is only noise. */
  country: { priority: 0, minZoom: 1, maxZoom: 5.6, size: 15, weight: 700 },
  city: { priority: 1, minZoom: 1, size: 14, weight: 600 },
  town: { priority: 2, minZoom: 5, size: 12, weight: 500 },
  island: { priority: 3, minZoom: 4, size: 12, weight: 500 },
  state: { priority: 4, minZoom: 4.2, maxZoom: 8, size: 12, weight: 600 },
  village: { priority: 5, minZoom: 7.5, size: 11, weight: 500 },
  suburb: { priority: 6, minZoom: 9.5, size: 11, weight: 500 },
  hamlet: { priority: 6, minZoom: 9.5, size: 11, weight: 500 },
  neighbourhood: { priority: 7, minZoom: 10.5, size: 11, weight: 500 },
};
const PLACE_MAX = 70;
const PLACE_REFRESH_MS = 900;
let placeNames = [];
let placeNamesAt = 0;

function refreshPlaceNames() {
  if (!map) return;
  placeNamesAt = Date.now();
  let features = [];
  try {
    features = map.querySourceFeatures("labels", { sourceLayer: "place" });
  } catch {
    return;
  }
  const zoom = map.getZoom();
  const seen = new Set();
  const list = [];
  for (const feature of features) {
    const props = feature.properties || {};
    const style = PLACE_STYLES[props.class];
    if (!style || zoom < style.minZoom) continue;
    if (style.maxZoom && zoom > style.maxZoom) continue;
    const name = props["name:it"] || props.name;
    const coordinates = feature.geometry && feature.geometry.coordinates;
    if (!name || !Array.isArray(coordinates)) continue;
    const lon = coordinates[0];
    const lat = coordinates[1];
    if (!Number.isFinite(lon) || !Number.isFinite(lat)) continue;
    const key = `${name}|${props.class}`;
    if (seen.has(key)) continue;
    seen.add(key);
    const capital = Number(props.capital) || 0;
    list.push({
      name: String(name), cls: props.class, lon, lat,
      rank: Number(props.rank) || 99,
      /* A capital goes before an ordinary city of the same class. */
      priority: style.priority - capital * 0.5,
    });
  }
  list.sort((a, b) => (a.priority - b.priority) || (a.rank - b.rank)
    || a.name.localeCompare(b.name));
  placeNames = list.slice(0, 500);
}

function placeSize(place, zoom) {
  const style = PLACE_STYLES[place.cls] || PLACE_STYLES.town;
  if (place.cls !== "city") return style.size;
  if (zoom >= 10) return 18;
  if (zoom >= 6) return 16;
  if (zoom >= 4) return 14.5;
  return 13;
}

/* Placed in priority order, each name taking the room it measured: a capital or
   a city keeps its name even when a region would like to sit on it. */
function drawPlaceNames(context, width, height) {
  if (!placeNames.length || !map) return;
  const zoom = map.getZoom();
  const boxes = [];
  let drawn = 0;
  context.save();
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.lineJoin = "round";
  for (const place of placeNames) {
    if (drawn >= PLACE_MAX) break;
    const point = projectVisible(place, width, height);
    if (!point) continue;
    const style = PLACE_STYLES[place.cls] || PLACE_STYLES.town;
    const size = placeSize(place, zoom);
    context.font = `${style.weight} ${size}px system-ui, -apple-system, sans-serif`;
    const wide = context.measureText(place.name).width;
    const box = {
      x: point.x - wide / 2 - 3, y: point.y - size * 0.72 - 2,
      w: wide + 6, h: size * 1.44 + 4,
    };
    if (box.x < 2 || box.y < 2
      || box.x + box.w > width - 2 || box.y + box.h > height - 2) {
      continue;
    }
    const clash = boxes.some((other) => (
      box.x < other.x + other.w && other.x < box.x + box.w
      && box.y < other.y + other.h && other.y < box.y + box.h
    ));
    if (clash) continue;
    boxes.push(box);
    context.lineWidth = Math.max(2.6, size * 0.2);
    context.strokeStyle = "rgba(4, 8, 14, .9)";
    context.strokeText(place.name, point.x, point.y);
    context.fillStyle = place.cls === "country"
      ? "rgba(255, 255, 255, .82)" : "#ffffff";
    context.fillText(place.name, point.x, point.y);
    drawn += 1;
  }
  context.restore();
}

/* Aircraft trails, like the fading line God's Eye View leaves behind a plane.
   The feed only says where a plane is now, so the line is the path this page
   has seen it fly: it grows while the layer stays open and it is dropped after
   ten minutes without a sighting. */
const PLANE_TRAIL_POINTS = 40;
const PLANE_TRAIL_STALE_MS = 10 * 60 * 1000;
const PLANE_TRAIL_LAYERS = ["flights", "military"];
const planeTrails = new Map();

function trackPlanes(action, items) {
  if (!PLANE_TRAIL_LAYERS.includes(action)) return;
  const now = Date.now();
  const seen = new Set();
  for (const item of items) {
    if (!Number.isFinite(item.lat) || !Number.isFinite(item.lon)) continue;
    const id = String(item.hex || item.title || "").trim();
    if (!id) continue;
    seen.add(id);
    let trail = planeTrails.get(id);
    if (!trail) {
      trail = [];
      planeTrails.set(id, trail);
    }
    const last = trail[trail.length - 1];
    /* A fix that did not move is the same sighting, not a new point. */
    if (!last || angularDistance(last.lat, last.lon, item.lat, item.lon) > 0.004) {
      trail.push({
        lat: item.lat, lon: item.lon, at: now,
        heading: item.heading, speed: item.speed,
      });
      if (trail.length > PLANE_TRAIL_POINTS) trail.shift();
    }
  }
  for (const [id, trail] of planeTrails) {
    if (seen.has(id)) continue;
    const last = trail[trail.length - 1];
    if (!last || now - last.at > PLANE_TRAIL_STALE_MS) planeTrails.delete(id);
  }
}

function offsetBearing(point, distanceKm, bearing) {
  const radians = Math.PI / 180;
  const dLat = (distanceKm / 111) * Math.cos(bearing * radians);
  const dLon = (distanceKm / (111 * Math.max(0.15, Math.cos(point.lat * radians))))
    * Math.sin(bearing * radians);
  return { lat: point.lat + dLat, lon: point.lon + dLon };
}

/* The feed only says where a plane is now. The first time it is seen there is
   no recorded path yet, so the line behind it is the ground it has just
   covered, from its own speed and heading: the trail is there at once, and it
   becomes the real path as soon as a second sighting arrives. */
function planTrailPoints(trail) {
  if (trail.length >= 2) return trail;
  const last = trail[trail.length - 1];
  if (!last || !Number.isFinite(last.heading) || !Number.isFinite(last.speed)) {
    return trail;
  }
  if (last.speed < 60) return trail;
  const minutes = 1.5;
  const legs = 6;
  const points = [];
  for (let step = legs; step >= 1; step -= 1) {
    points.push(offsetBearing(
      last, (last.speed * minutes / 60) * (step / legs),
      (last.heading + 180) % 360,
    ));
  }
  points.push(last);
  return points;
}

function drawTrails(context, width, height) {
  const shown = PLANE_TRAIL_LAYERS.filter((action) => enabledActions.includes(action));
  if (!shown.length || !planeTrails.size) return;
  const color = cssVar("--globe-plane", "#7fd4ff");
  context.save();
  context.lineCap = "round";
  for (const trail of planeTrails.values()) {
    if (!trail.length) continue;
    const points = planTrailPoints(trail);
    if (points.length < 2) continue;
    for (let index = 1; index < points.length; index += 1) {
      const from = points[index - 1];
      const to = points[index];
      /* A trail that jumps across an ocean is two sightings, not a route. */
      if (angularDistance(from.lat, from.lon, to.lat, to.lon) > 4) continue;
      const start = projectVisible(from, width, height);
      const end = projectVisible(to, width, height);
      if (!start || !end) continue;
      const fade = index / points.length;
      context.globalAlpha = 0.22 + 0.7 * fade;
      context.strokeStyle = color;
      context.lineWidth = 1.2 + 1.9 * fade;
      context.beginPath();
      context.moveTo(start.x, start.y);
      context.lineTo(end.x, end.y);
      context.stroke();
    }
  }
  context.restore();
}

function drawArrow(context, point, radius, heading, color) {
  if (!Number.isFinite(heading)) return;
  const length = radius * 2.6;
  const radians = (heading - 90) * (Math.PI / 180);
  context.save();
  context.translate(point.x, point.y);
  context.rotate(radians);
  context.beginPath();
  context.moveTo(length, 0);
  context.lineTo(length * 0.35, -length * 0.42);
  context.lineTo(length * 0.35, length * 0.42);
  context.closePath();
  context.fillStyle = color;
  context.globalAlpha = 0.9;
  context.fill();
  context.restore();
}

/* A small dark plaque on the canvas, so a white label stays readable over
   snow, sea and forest alike. */
function canvasBadge(context, text, x, y, color, size = 12) {
  context.font = `600 ${size}px system-ui, -apple-system, sans-serif`;
  context.textAlign = "center";
  context.textBaseline = "middle";
  const wide = context.measureText(text).width + 12;
  context.fillStyle = "rgba(6, 8, 12, .8)";
  context.fillRect(x - wide / 2, y - size * 0.8, wide, size * 1.6);
  context.fillStyle = color;
  context.fillText(text, x, y);
}

/* The ruler: every leg with its own distance, and the points numbered so the
   list in the panel matches what is on the map. */
function drawMeasure(context) {
  if (!measurePoints.length) return;
  const color = cssVar("--globe-camera", "#f4b23c");
  const projected = measurePoints.map((point) => projectVisible(point, 1e5, 1e5));
  context.save();
  context.strokeStyle = color;
  context.lineWidth = 1.8;
  context.setLineDash([7, 5]);
  for (let index = 1; index < projected.length; index += 1) {
    const from = projected[index - 1];
    const to = projected[index];
    if (!from || !to) continue;
    context.beginPath();
    context.moveTo(from.x, from.y);
    context.lineTo(to.x, to.y);
    context.stroke();
  }
  context.setLineDash([]);
  projected.forEach((point, index) => {
    if (!point) return;
    context.beginPath();
    context.arc(point.x, point.y, 9, 0, Math.PI * 2);
    context.fillStyle = "rgba(6, 8, 12, .85)";
    context.fill();
    context.lineWidth = 2;
    context.stroke();
    context.fillStyle = color;
    context.font = "600 11px system-ui, -apple-system, sans-serif";
    context.textAlign = "center";
    context.textBaseline = "middle";
    context.fillText(String(index + 1), point.x, point.y);
  });
  for (let index = 1; index < projected.length; index += 1) {
    const from = projected[index - 1];
    const to = projected[index];
    if (!from || !to) continue;
    /* A leg shorter than a finger width has no room for a plaque. */
    if (Math.hypot(to.x - from.x, to.y - from.y) < 48) continue;
    canvasBadge(
      context,
      formatDistance(globeDistanceKm(measurePoints[index - 1], measurePoints[index])),
      (from.x + to.x) / 2, (from.y + to.y) / 2, color,
    );
  }
  context.restore();
}

/* The place whose panel is open gets its own ring, in a colour no layer uses:
   the markers of a layer all look the same, so without it a tapped point was
   indistinguishable from its neighbours. */
function drawSelected(context) {
  if (!inspectedPoint) return;
  const point = projectVisible(inspectedPoint, 1e5, 1e5);
  if (!point) return;
  const color = cssVar("--globe-selected", "#3cf0d4");
  context.save();
  context.beginPath();
  context.arc(point.x, point.y, 17, 0, Math.PI * 2);
  context.lineWidth = 2.5;
  context.strokeStyle = color;
  context.stroke();
  /* Four ticks outside the ring: a crosshair, to read as "this is the one". */
  context.lineWidth = 2;
  context.lineCap = "round";
  for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
    context.beginPath();
    context.moveTo(point.x + dx * 21, point.y + dy * 21);
    context.lineTo(point.x + dx * 27, point.y + dy * 27);
    context.stroke();
  }
  context.beginPath();
  context.arc(point.x, point.y, 4.5, 0, Math.PI * 2);
  context.fillStyle = color;
  context.fill();
  context.lineWidth = 1.6;
  context.strokeStyle = "rgba(6, 8, 12, .9)";
  context.stroke();
  context.restore();
}

/* The blue dot of a map that knows where its reader is. */
function drawHere(context) {
  if (!myPosition) return;
  const point = projectVisible(myPosition, 1e5, 1e5);
  if (!point) return;
  const color = cssVar("--globe-here", "#5aa9ff");
  context.save();
  context.beginPath();
  context.arc(point.x, point.y, 15, 0, Math.PI * 2);
  context.fillStyle = color;
  context.globalAlpha = 0.22;
  context.fill();
  context.globalAlpha = 1;
  context.beginPath();
  context.arc(point.x, point.y, 7.5, 0, Math.PI * 2);
  context.fillStyle = color;
  context.fill();
  context.lineWidth = 2.5;
  context.strokeStyle = "#ffffff";
  context.stroke();
  if (map && map.getZoom() >= 5) {
    canvasBadge(context, "Tu", point.x + 26, point.y - 16, "#e8f1ff", 11);
  }
  context.restore();
}

function drawPins() {
  if (!pinCanvas || !map) return;
  const stage = els.map.parentElement || els.map;
  const box = stage.getBoundingClientRect();
  const width = Math.round(box.width);
  const height = Math.round(box.height);
  if (!width || !height) return;
  const ratio = Math.min(2, window.devicePixelRatio || 1);
  const pixelsWide = Math.round(width * ratio);
  const pixelsHigh = Math.round(height * ratio);
  if (pinCanvas.width !== pixelsWide || pinCanvas.height !== pixelsHigh) {
    pinCanvas.width = pixelsWide;
    pinCanvas.height = pixelsHigh;
  }
  const context = pinCanvas.getContext("2d");
  if (!context) return;
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.clearRect(0, 0, width, height);
  projectedPins = [];
  /* The names are rebuilt now and then, from whatever tiles are loaded: a zoom
     or a pan that brings new tiles is followed within the second. */
  if (Date.now() - placeNamesAt > PLACE_REFRESH_MS) refreshPlaceNames();
  drawPlaceNames(context, width, height);
  const shown = LAYERS.filter(
    (entry) => !entry.raster && enabledActions.includes(entry.action),
  );
  context.save();
  /* The trails and the ruler do not depend on a layer having anything: a
     measure stays on the map while the layers under it are empty. */
  drawTrails(context, width, height);
  drawMeasure(context);
  for (const layer of shown) {
    const items = pinItems.get(layer.action) || [];
    const color = cssVar(layer.color, "#9b8cff");
    for (const item of items) {
      const point = projectVisible(item, width, height);
      if (!point) continue;
      const radius = pinRadius(layer.radius || 4);
      projectedPins.push({ x: point.x, y: point.y, item, action: layer.action });
      if (Number.isFinite(item.heading)) {
        drawArrow(context, point, radius, item.heading, color);
      }
      context.beginPath();
      context.arc(point.x, point.y, radius, 0, Math.PI * 2);
      context.fillStyle = color;
      context.fill();
      context.lineWidth = 1.6;
      context.strokeStyle = "rgba(6, 8, 12, .9)";
      context.stroke();
      if (focusedSatellite && item.title === focusedSatellite) {
        context.beginPath();
        context.arc(point.x, point.y, radius + 7, 0, Math.PI * 2);
        context.lineWidth = 2;
        context.strokeStyle = cssVar("--accent", "#f2639f");
        context.stroke();
      }
    }
  }
  drawHere(context);
  drawSelected(context);
  context.restore();
}

function applyData(action, items) {
  const list = Array.isArray(items) ? items : [];
  pinItems.set(action, list);
  trackPlanes(action, list);
  schedulePins();
}

function applyVisibility() {
  schedulePins();
  if (!enabledActions.includes("radar")) hideRadar();
}

/* Kept for the theme switch: the pins read the colours on every draw. */
function applyLayerColors() {
  schedulePins();
}

/* The marker under a screen point, if any. The radius is wider while the
   ruler is on: a finger is not a pen, and measuring to a camera means the
   camera, not the pixel half a centimetre beside it. */
function nearestPin(point, limit) {
  let nearest = null;
  let nearestDistance = limit;
  for (const pin of projectedPins) {
    const distance = Math.hypot(pin.x - point.x, pin.y - point.y);
    if (distance <= nearestDistance) {
      nearest = pin;
      nearestDistance = distance;
    }
  }
  return nearest;
}

/* A tap finds the pin under the finger on the canvas, not a style feature.
   A tap on empty ground is a place to ask about, not nothing to do. */
function handleMapClick(event) {
  if (!map) return;
  const lat = event.lngLat.lat;
  const lon = normalizeLongitude(event.lngLat.lng);
  const pin = nearestPin(event.point, measureActive ? 34 : 22);
  if (measureActive) {
    addMeasurePoint(pin
      ? { lat: pin.item.lat, lon: normalizeLongitude(pin.item.lon) }
      : { lat, lon });
    return;
  }
  if (!pin) {
    inspectPoint({ lat, lon });
    return;
  }
  const item = pin.item;
  if (SATELLITE_ACTIONS.includes(pin.action)) focusSatellite(item.title);
  inspectPoint({ lat: item.lat, lon: item.lon, item });
}

function focusPoint(lat, lon, zoom = 12) {
  if (!map) return;
  map.flyTo({ center: [lon, lat], zoom: Math.max(map.getZoom(), zoom), duration: 800 });
}

/* The inspector: what is under the finger, to the metre.

   Coordinates are always known; the address and the height come from the hub,
   because a browser call to a public geocoder is blocked on cross-origin and
   the hub keeps the answers. */

function normalizeLongitude(lon) {
  return ((lon + 540) % 360) - 180;
}

function globeDistanceKm(from, to) {
  return angularDistance(from.lat, from.lon, to.lat, to.lon) * 111.195;
}

function bearingDegrees(from, to) {
  const radians = Math.PI / 180;
  const dLon = (to.lon - from.lon) * radians;
  const y = Math.sin(dLon) * Math.cos(to.lat * radians);
  const x = Math.cos(from.lat * radians) * Math.sin(to.lat * radians)
    - Math.sin(from.lat * radians) * Math.cos(to.lat * radians) * Math.cos(dLon);
  return (Math.atan2(y, x) / radians + 360) % 360;
}

function compassPoint(degrees) {
  const names = [
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSO", "SO", "OSO", "O", "ONO", "NO", "NNO",
  ];
  return names[Math.round((((degrees % 360) + 360) % 360) / 22.5) % 16];
}

function formatDistance(km) {
  if (km < 1) return `${Math.round(km * 1000)} m`;
  if (km < 10) return `${km.toFixed(2)} km`;
  return `${Math.round(km)} km`;
}

function formatDms(value, positive, negative) {
  const hemisphere = value >= 0 ? positive : negative;
  const absolute = Math.abs(value);
  const degrees = Math.floor(absolute);
  const minutes = Math.floor((absolute - degrees) * 60);
  const seconds = ((absolute - degrees) * 60 - minutes) * 60;
  return `${degrees}° ${String(minutes).padStart(2, "0")}′ `
    + `${seconds.toFixed(1).padStart(4, "0")}″ ${hemisphere}`;
}

function factsList() {
  return element("dl", "globe-facts");
}

function addFacts(list, rows) {
  for (const [label, value] of rows) {
    if (value === undefined || value === null || value === "") continue;
    list.append(element("dt", null, label), element("dd", null, String(value)));
  }
}

function copyText(text) {
  const done = () => setStatus(`Copiato: ${text}`);
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(text).then(done).catch(() => fallbackCopy(text, done));
    return;
  }
  fallbackCopy(text, done);
}

function fallbackCopy(text, done) {
  const field = document.createElement("textarea");
  field.value = text;
  field.setAttribute("readonly", "");
  field.style.position = "fixed";
  field.style.opacity = "0";
  document.body.append(field);
  field.select();
  try {
    document.execCommand("copy");
    done();
  } catch {
    setStatus("Copia non disponibile: seleziona il testo a mano.");
  }
  field.remove();
}

function panelButton(label, onClick) {
  const button = element("button", "globe-secondary", label);
  button.type = "button";
  button.addEventListener("click", onClick);
  return button;
}

function panelLink(label, href) {
  const link = document.createElement("a");
  link.className = "globe-link";
  link.href = href;
  link.target = "_blank";
  link.rel = "noreferrer noopener";
  link.textContent = label;
  return link;
}

function backToList() {
  panelPinned = false;
  inspectedPoint = null;
  schedulePins();
  renderLayersPanel();
}

function inspectPoint({ lat, lon, item }) {
  if (!Number.isFinite(lat) || !Number.isFinite(lon)) return;
  const lon180 = normalizeLongitude(lon);
  inspectedPoint = { lat, lon: lon180, item: item || null };
  schedulePins();
  stopCameraStream();
  openPanel(item && item.title ? item.title : "Punto sul globo", { pin: true });
  els.panelBody.replaceChildren();
  els.panelBody.append(panelButton("← Elenco", backToList));
  if (item && item.meta) els.panelBody.append(element("p", "globe-note", item.meta));
  const coords = `${lat.toFixed(5)}, ${lon180.toFixed(5)}`;
  const facts = factsList();
  addFacts(facts, [
    ["Coordinate", coords],
    ["Latitudine", formatDms(lat, "N", "S")],
    ["Longitudine", formatDms(lon180, "E", "O")],
  ]);
  const fromMe = myPosition || here;
  if (fromMe) {
    const bearing = bearingDegrees(fromMe, { lat, lon: lon180 });
    addFacts(facts, [["Da te", `${formatDistance(globeDistanceKm(fromMe, { lat, lon: lon180 }))}`
      + ` · ${compassPoint(bearing)}`]]);
  }
  els.panelBody.append(facts);
  const status = element("p", "globe-note", "Cerco l'indirizzo…");
  els.panelBody.append(status);
  const actions = element("div", "globe-actions");
  actions.append(
    panelButton("Copia coordinate", () => copyText(coords)),
    panelButton("Misura da qui", () => startMeasure({ lat, lon: lon180 })),
  );
  if (item && typeof item.stream === "string") {
    actions.append(panelButton("Guarda la telecamera", () => showCameraStream(item)));
  }
  els.panelBody.append(actions);
  const links = element("div", "globe-actions");
  links.append(panelLink("Apri in OpenStreetMap",
    `https://www.openstreetmap.org/#map=18/${lat.toFixed(5)}/${lon180.toFixed(5)}`));
  links.append(panelLink("Street View",
    "https://www.google.com/maps/@?api=1&map_action=pano"
    + `&viewpoint=${lat.toFixed(5)},${lon180.toFixed(5)}`));
  els.panelBody.append(links);
  setStatus(`Punto: ${coords}`);

  fetch(`/api/point?lat=${lat.toFixed(6)}&lon=${lon180.toFixed(6)}`, { cache: "no-store" })
    .then((response) => response.json().catch(() => ({}))
      .then((data) => ({ ok: response.ok, data })))
    .then(({ ok, data }) => {
      if (!inspectedPoint || inspectedPoint.lat !== lat || inspectedPoint.lon !== lon180) return;
      if (!ok) throw new Error(data.error || "Indirizzo non disponibile.");
      addFacts(facts, [
        ["Indirizzo", data.address || "Nessun indirizzo qui."],
        ["Luogo", data.place],
        ["Via", data.road],
        ["CAP", data.postcode],
        ["Regione", data.region],
        ["Paese", data.country],
        ["Quota", data.elevation === null || data.elevation === undefined
          ? "" : `${Math.round(data.elevation)} m`],
        ["Tipo di luogo", data.kind],
      ]);
      status.textContent = "";
      if (data.osm && !els.panelBody.querySelector("[data-osm]")) {
        const extra = panelLink("Scheda su OpenStreetMap", data.osm);
        extra.dataset.osm = "1";
        els.panelBody.append(extra);
      }
    })
    .catch((error) => {
      status.textContent = error.message || "Indirizzo non disponibile.";
    });
}

/* The ruler: mark two or more points and read every leg and the whole path.

   It is a tool of its own in the rail and it never asks for a drag or a
   handle: each tap adds a point, the last one can be taken back, and the two
   controls sit in a bar at the top with a finger-sized target. */

function measureTotalKm() {
  let total = 0;
  for (let index = 1; index < measurePoints.length; index += 1) {
    total += globeDistanceKm(measurePoints[index - 1], measurePoints[index]);
  }
  return total;
}

function measureSummary() {
  const lines = measurePoints.map((point, index) =>
    `${index + 1}. ${point.lat.toFixed(5)}, ${point.lon.toFixed(5)}`);
  if (measurePoints.length > 1) {
    lines.push(`Totale: ${formatDistance(measureTotalKm())}`);
  }
  return lines.join("\n");
}

function updateMeasureBar() {
  if (!els.measureBar) return;
  els.measureBar.hidden = !measureActive;
  if (!measureActive) return;
  const total = measureTotalKm();
  if (!measurePoints.length) {
    els.measureTotal.textContent = "Tocca il primo punto";
  } else if (measurePoints.length === 1) {
    els.measureTotal.textContent = "1 punto · tocca il secondo";
  } else {
    els.measureTotal.textContent =
      `${measurePoints.length} punti · ${formatDistance(total)}`;
  }
  els.measureUndo.disabled = !measurePoints.length;
}

function startMeasure(point) {
  measureActive = true;
  measurePoints = [];
  stopCameraStream();
  if (point && Number.isFinite(point.lat) && Number.isFinite(point.lon)) {
    measurePoints.push({ lat: point.lat, lon: normalizeLongitude(point.lon) });
  }
  renderMeasurePanel();
  markRail();
  schedulePins();
  updateMeasureBar();
  setStatus(measurePoints.length
    ? "Misura: tocca il punto successivo."
    : "Misura: tocca il primo punto sul globo.");
}

/* The whole path has to be on screen, from the first town to the last: after
   every point the camera steps back until both ends are in view, with room for
   the panel and for the bar. Without this a route leaving the view was cut in
   half and only its middle could be seen. */
function fitMeasure() {
  if (!map || measurePoints.length < 2) return;
  const lats = measurePoints.map((point) => point.lat);
  let lons = measurePoints.map((point) => normalizeLongitude(point.lon));
  let west = Math.min(...lons);
  let east = Math.max(...lons);
  if (east - west > 180) {
    /* The short way round crosses the antimeridian: MapLibre understands
       longitudes past 180, so the path stays in one piece. */
    lons = lons.map((lon) => (lon < 0 ? lon + 360 : lon));
    west = Math.min(...lons);
    east = Math.max(...lons);
  }
  const south = Math.min(...lats);
  const north = Math.max(...lats);
  const inset = mapInset();
  map.fitBounds([[west, south], [east, north]], {
    padding: {
      top: 84,
      bottom: Math.round(inset.bottom) + 40,
      left: 40,
      right: Math.round(inset.right) + 40,
    },
    maxZoom: 10,
    duration: 650,
  });
}

function addMeasurePoint(point) {
  if (!point || !Number.isFinite(point.lat) || !Number.isFinite(point.lon)) return;
  measurePoints.push({ lat: point.lat, lon: normalizeLongitude(point.lon) });
  renderMeasurePanel();
  fitMeasure();
  schedulePins();
  updateMeasureBar();
  const total = measureTotalKm();
  setStatus(measurePoints.length > 1
    ? `Misura: ${measurePoints.length} punti, ${formatDistance(total)} in tutto.`
    : "Misura: primo punto segnato.");
}

function removeLastMeasurePoint() {
  measurePoints.pop();
  renderMeasurePanel();
  fitMeasure();
  schedulePins();
  updateMeasureBar();
  setStatus(measurePoints.length
    ? "Misura: ultimo punto tolto."
    : "Misura: tocca il primo punto sul globo.");
}

function clearMeasure() {
  measureActive = false;
  measurePoints = [];
  markRail();
  updateMeasureBar();
  schedulePins();
  setStatus("Misura cancellata.");
  closePanel();
}

function renderMeasurePanel() {
  openPanel("Misura", { pin: true });
  els.panelBody.replaceChildren();
  els.panelBody.append(element("p", "globe-note", measurePoints.length
    ? "Ogni tocco aggiunge un punto: la distanza è quella del percorso, punto dopo punto."
    : "Tocca il primo punto sul globo, poi il secondo. Puoi segnarne quanti vuoi."));
  const facts = factsList();
  measurePoints.forEach((point, index) => {
    addFacts(facts, [[`Punto ${index + 1}`,
      `${point.lat.toFixed(5)}, ${normalizeLongitude(point.lon).toFixed(5)}`]]);
  });
  for (let index = 1; index < measurePoints.length; index += 1) {
    addFacts(facts, [[`Da ${index} a ${index + 1}`,
      formatDistance(globeDistanceKm(measurePoints[index - 1], measurePoints[index]))]]);
  }
  if (measurePoints.length > 1) {
    addFacts(facts, [["Totale", formatDistance(measureTotalKm())]]);
    const first = measurePoints[0];
    const last = measurePoints[measurePoints.length - 1];
    const bearing = bearingDegrees(first, last);
    addFacts(facts, [["Rotta dal primo all'ultimo",
      `${Math.round(bearing)}° ${compassPoint(bearing)}`]]);
  }
  els.panelBody.append(facts);
  const actions = element("div", "globe-actions");
  if (measurePoints.length) {
    actions.append(panelButton("Togli l'ultimo", removeLastMeasurePoint));
  }
  if (measurePoints.length > 1) {
    actions.append(panelButton("Copia i punti", () => copyText(measureSummary())));
  }
  actions.append(panelButton("Fine", clearMeasure));
  els.panelBody.append(actions);
}

/* Satellites: SGP4 in the browser, on a timer that owns its layer. */

let satelliteAction = "satellites";

function satelliteTick() {
  if (!map || !enabledActions.includes(satelliteAction)) return;
  if (typeof satellite === "undefined") return;
  const now = new Date();
  const gmst = satellite.gstime(now);
  const items = [];
  for (const tle of satelliteTles) {
    try {
      const record = satellite.twoline2satrec(tle.line1, tle.line2);
      const position = satellite.propagate(record, now).position;
      if (!position) continue;
      const point = satellite.eciToGeodetic(position, gmst);
      items.push({
        lat: satellite.degreesLat(point.latitude),
        lon: satellite.degreesLong(point.longitude),
        title: tle.title,
        meta: "Satellite",
        kind: "satellite",
      });
    } catch {
      /* a bad TLE must not stop the layer */
    }
  }
  satelliteItems = items;
  applyData(satelliteAction, items);
  followFocusedSatellite();
}

function startSatellites(tles, action = "satellites") {
  stopSatellites({ clear: false });
  satelliteAction = SATELLITE_ACTIONS.includes(action) ? action : "satellites";
  satelliteTles = Array.isArray(tles) ? tles : [];
  satelliteTick();
  satelliteTimer = window.setInterval(satelliteTick, SATELLITE_REFRESH_MS);
}

function stopSatellites({ clear = true } = {}) {
  if (satelliteTimer) window.clearInterval(satelliteTimer);
  satelliteTimer = null;
  satelliteTles = [];
  satelliteItems = [];
  stopSatelliteFocus();
  if (clear) applyData(satelliteAction, []);
}

/* A satellite moves: without a ring and a follow the point leaves the screen
   before the eye finds it. The list names become the way to reach it. */

function formatCoords(lat, lon) {
  const north = lat >= 0 ? "N" : "S";
  const east = lon >= 0 ? "E" : "O";
  return `${Math.abs(lat).toFixed(1)}°${north} ${Math.abs(lon).toFixed(1)}°${east}`;
}

/* The results panel covers the lower part of the stage: the followed satellite
   has to sit in the part of the map the panel leaves visible. */
function focusPadding() {
  if (!els.panel || els.panel.hidden || !els.map) return { top: 0, bottom: 0, left: 0, right: 0 };
  const stage = els.map.getBoundingClientRect();
  const panel = els.panel.getBoundingClientRect();
  const overlap = Math.max(0, Math.round(stage.bottom - panel.top));
  return {
    top: 0,
    bottom: Math.min(overlap, Math.round(stage.height * 0.65)),
    left: 0,
    right: 0,
  };
}

function summaryText(action, summary) {
  return SATELLITE_ACTIONS.includes(action)
    ? `${summary} Tocca un nome per seguirlo.`
    : summary;
}

/* The ring around the followed satellite is drawn with the other pins. */
function setFocusPoint() {
  schedulePins();
}

function followFocusedSatellite() {
  if (!focusedSatellite) return;
  const item = satelliteItems.find((entry) => entry.title === focusedSatellite);
  if (!item) return;
  setFocusPoint(item);
  setStatus(`${item.title} · ${formatCoords(item.lat, item.lon)}`);
  if (map) {
    map.easeTo({
      center: [item.lon, item.lat],
      padding: focusPadding(),
      duration: 900,
      easing: (step) => step,
    });
  }
}

function focusSatellite(title) {
  if (!title) return;
  if (focusedSatellite === title) {
    stopSatelliteFocus();
    return;
  }
  const item = satelliteItems.find((entry) => entry.title === title);
  if (!item) return;
  focusedSatellite = title;
  setFocusPoint(item);
  if (map) {
    map.flyTo({
      center: [item.lon, item.lat],
      zoom: Math.max(map.getZoom(), 4.5),
      padding: focusPadding(),
      duration: 900,
    });
  }
  setStatus(`${item.title} · ${formatCoords(item.lat, item.lon)}`);
}

function stopSatelliteFocus() {
  if (!focusedSatellite) return;
  focusedSatellite = null;
  setFocusPoint(null);
  setStatus(statusForLayers());
}

/* Selecting a layer */

function markRail() {
  for (const button of els.layerList.querySelectorAll("[data-action]")) {
    button.setAttribute(
      "aria-pressed", String(enabledActions.includes(button.dataset.action)),
    );
  }
  for (const button of els.toolList.querySelectorAll("[data-action]")) {
    button.removeAttribute("aria-pressed");
  }
  const measureButton = els.toolList.querySelector('[data-action="measure"]');
  if (measureButton) {
    measureButton.setAttribute("aria-pressed", String(measureActive));
  }
  els.queryField.hidden = activeTool !== "images";
  els.sinceField.hidden = !enabledActions.some((action) => DATED_ACTIONS.includes(action));
  /* The city and the radius matter as long as one layer looks around a place:
     a globe of only satellites and earthquakes keeps them out of the way. */
  const needsPlace = !enabledActions.length
    || enabledActions.some((action) => !WORLD_ACTIONS.includes(action));
  els.cityField.hidden = !needsPlace;
  els.radiusField.hidden = !needsPlace;
}

/* Each row in the rail is a switch: a tap turns that layer on and leaves the
   others as they are, another tap takes it away. Every layer off is a bare
   globe, which is a legitimate way to look at the imagery. */
function setLayer(action, { run = true } = {}) {
  const layer = layerFor(action);
  if (!layer) return;
  activeTool = null;
  const wasOn = enabledActions.includes(action);
  if (wasOn) {
    enabledActions = enabledActions.filter((entry) => entry !== action);
    /* Taking a layer away takes its points with it, and stops whatever it was
       asking on a timer. */
    if (SATELLITE_ACTIONS.includes(action)) stopSatellites();
    else if (action === "radar") hideRadar();
    else applyData(action, []);
    stopRefresh(action);
    layerViews.delete(action);
    setLayerCount(action, "");
    if (activeAction === action) {
      activeAction = enabledActions[enabledActions.length - 1] || "";
    }
    stopCameraStream();
  } else {
    enabledActions = [...enabledActions, action];
    activeAction = action;
  }
  applyVisibility();
  markRail();
  savePrefs();
  if (!wasOn && run) {
    /* A new layer lands in view only when it is alone: pulling the camera on
       every switch would hide the layers already on. */
    loadLayer(action, { focus: enabledActions.length === 1 });
    /* The panel lists it at once: the radar has no rows to wait for, and the
       list would otherwise still show only the layer switched on before. */
    if (!panelPinned) renderLayersPanel();
    return;
  }
  if (!panelPinned) renderLayersPanel();
  setStatus(statusForLayers());
}

/* The city and the radius belong to every layer that looks around a place: a
   new city asks them all again, not just the last one touched. */
function reloadLayers() {
  for (const action of enabledActions) {
    if (WORLD_ACTIONS.includes(action)) continue;
    loadLayer(action, { focus: enabledActions.length === 1 });
  }
}

/* One line for the readout: what is on, and how much of it. */
function statusForLayers() {
  if (!enabledActions.length) return "Nessun livello attivo.";
  return enabledActions.map((action) => {
    const layer = layerFor(action);
    if (!layer) return "";
    if (action === "radar") return layer.label;
    const view = layerViews.get(action);
    const count = view && Array.isArray(view.items) ? view.items.length : "…";
    return `${layer.label} ${count}`;
  }).filter(Boolean).join(" · ");
}

/* The rail asks the server for a layer every time it is picked. A camera list
   costs an Overpass round trip, so an answer already seen in this session is
   drawn at once instead of asking again. */
const LAYER_CACHE_MS = 5 * 60 * 1000;
const layerCache = new Map();

function layerParams(action) {
  const params = new URLSearchParams({ action });
  const city = els.city.value.trim();
  if (here) {
    params.set("lat", here.lat.toFixed(4));
    params.set("lon", here.lon.toFixed(4));
  } else if (city) {
    params.set("city", city);
  } else if (lastCenter) {
    /* Switching layer keeps looking where the last result was, not where a
       world layer happened to move the globe. */
    params.set("lat", lastCenter.lat.toFixed(4));
    params.set("lon", lastCenter.lon.toFixed(4));
  } else if (map) {
    const center = map.getCenter();
    params.set("lat", center.lat.toFixed(4));
    params.set("lon", center.lng.toFixed(4));
  }
  if (els.radius.value) params.set("radius", els.radius.value);
  if (DATED_ACTIONS.includes(action) && els.since.value) params.set("since", els.since.value);
  return params;
}

async function loadLayer(action, { fresh = false, focus = true } = {}) {
  const layer = layerFor(action);
  if (!layer) return;
  /* One token per layer: with several asking at once, a shared counter made
     the slower answer look stale and it was thrown away. */
  const token = (loadTokens.get(action) || 0) + 1;
  loadTokens.set(action, token);
  const url = `/api/globe?${layerParams(action).toString()}`;
  const saved = layerCache.get(url);
  /* A timed refresh is asking on purpose: the session cache would hand back
     the same positions, and the aircraft would never draw their trail. */
  const cached = Boolean(!fresh && saved && Date.now() - saved.at < LAYER_CACHE_MS);
  if (!cached) setStatus(`Cerco ${layer.label.toLowerCase()}…`);
  try {
    let data;
    if (cached) {
      data = saved.data;
    } else {
      const response = await fetch(url, { cache: "no-store" });
      data = await response.json().catch(() => ({}));
      if (token !== loadTokens.get(action)) return;
      if (!response.ok) throw new Error(data.error || "Dati non disponibili.");
      layerCache.set(url, { at: Date.now(), data });
    }
    const items = Array.isArray(data.items) ? data.items : [];
    /* Switched off while the answer was on its way: the points of a layer that
       is no longer on must not appear over the map. */
    if (!enabledActions.includes(action)) return;
    if (action === "radar") {
      showRadar(data);
      setStatus(
        data.time
          ? `Radar meteo: ultimo frame delle ${new Date(data.time * 1000).toLocaleTimeString("it-IT", { hour: "2-digit", minute: "2-digit" })}. Le macchie compaiono dove piove.`
          : "Radar meteo aggiornato. Le macchie compaiono dove piove.",
      );
      setLayerCount(action, "");
      scheduleRefresh(action);
      return;
    }
    if (SATELLITE_ACTIONS.includes(action)) startSatellites(items, action);
    else applyData(action, items);
    layerViews.set(action, { data, items });
    /* A point being inspected or a camera being watched is not replaced by a
       refresh every minute: the panel belongs to the person until they close
       it. A plain list is refreshed as before. */
    if (!panelPinned) {
      /* The panel opens first: the points are then fitted in the space it leaves. */
      renderLayersPanel();
      if (focus) focusOn(data, items, action);
    }
    if (!SATELLITE_ACTIONS.includes(action)) {
      lastView = { action, data, items };
    }
    if (data.center && Number.isFinite(data.center.lat) && Number.isFinite(data.center.lon)) {
      lastCenter = { lat: data.center.lat, lon: data.center.lon };
    }
    layerSummary = summary(data, layer);
    setStatus(enabledActions.length === 1
      ? summaryText(action, layerSummary)
      : statusForLayers());
    setLayerCount(action, items.length);
    scheduleRefresh(action);
  } catch (error) {
    if (token !== loadTokens.get(action)) return;
    const message = error.message || "Dati non disponibili.";
    layerViews.set(action, { data: {}, items: [], error: message });
    setStatus(message);
    if (!panelPinned) renderLayersPanel();
  }
}

/* Overpass is the slow source of the rail: asked once in the background after
   the first layer is on screen, the cameras open instantly when picked. */
async function prefetchCameras() {
  if (!layerFor("cameras")) return;
  const url = `/api/globe?${layerParams("cameras").toString()}`;
  if (layerCache.has(url)) return;
  try {
    const response = await fetch(url, { cache: "no-store" });
    if (!response.ok) return;
    layerCache.set(url, { at: Date.now(), data: await response.json() });
  } catch {
    /* the layer asks again when it is picked */
  }
}

function summary(data, layer) {
  const place = data.center && data.center.name ? ` intorno a ${data.center.name}` : "";
  return `${data.count || 0} ${layer.label.toLowerCase()}${place}.`;
}

function panelInset() {
  const none = { right: 0, bottom: 0 };
  if (!els.panel || els.panel.hidden) return none;
  const box = els.panel.getBoundingClientRect();
  if (!box.width || !box.height) return none;
  /* On a phone the panel is a bottom sheet, not a column on the right. */
  if (box.width > window.innerWidth * 0.6) {
    return { right: 0, bottom: Math.min(Math.round(box.height) + 24, Math.round(window.innerHeight * 0.45)) };
  }
  return { right: Math.round(box.width) + 24, bottom: 0 };
}

/* The inset the map really gets: the panel may never eat more than half of
   the stage, or the centre lands outside the canvas and every point with it. */
function mapInset() {
  const inset = panelInset();
  if (!map) return inset;
  const stage = map.getContainer().getBoundingClientRect();
  if (!stage.width || !stage.height) return inset;
  return {
    right: Math.min(inset.right, Math.round(stage.width * 0.45)),
    bottom: Math.min(inset.bottom, Math.round(stage.height * 0.55)),
  };
}

function focusOn(data, items, action) {
  if (!map) return;
  const center = data.center || {};
  const inset = mapInset();
  const points = items.filter(
    (item) => Number.isFinite(item.lat) && Number.isFinite(item.lon),
  );
  if (action === "radio" || SATELLITE_ACTIONS.includes(action)) {
    if (Number.isFinite(center.lat) && Number.isFinite(center.lon)) {
      map.flyTo({
        center: [center.lon, center.lat],
        zoom: data.viewport === "world" ? 2 : 8,
        duration: 700,
      });
    }
    return;
  }
  if (!points.length) {
    if (Number.isFinite(center.lat) && Number.isFinite(center.lon)) {
      map.flyTo({ center: [center.lon, center.lat], zoom: 7, duration: 700 });
    }
    return;
  }
  if (data.viewport === "world") {
    /* fitBounds is unreliable on the globe projection, so the sphere is
       centred on the data and sized to the space the panel leaves free. */
    let sin = 0;
    let cos = 0;
    for (const point of points) {
      const rad = (point.lon * Math.PI) / 180;
      sin += Math.sin(rad);
      cos += Math.cos(rad);
    }
    const lon = (Math.atan2(sin / points.length, cos / points.length) * 180) / Math.PI;
    const lat = points.reduce((sum, point) => sum + point.lat, 0) / points.length;
    const stage = map.getContainer().getBoundingClientRect();
    const free = Math.max(
      200,
      Math.min(stage.width - inset.right - 80, stage.height - inset.bottom - 100),
    );
    const zoom = Math.max(0.8, Math.min(4, Math.log2((free * 0.82) / 81.5)));
    map.flyTo({ center: [lon, lat], zoom, duration: 800 });
    return;
  }
  if (points.length === 1) {
    focusPoint(points[0].lat, points[0].lon, 11);
    return;
  }
  map.flyTo({ ...globeCamera(points, inset, 12), duration: 800 });
}

/* MapLibre's fitBounds throws on the globe projection as soon as the panel
   leaves little room ("Cannot read properties of undefined (reading
   'center')"), so the camera is computed here: the sphere is centred on the
   points and sized to the part of the stage the panel does not cover. */
function globeCamera(points, inset, maxZoom) {
  let sin = 0;
  let cos = 0;
  let latSum = 0;
  for (const point of points) {
    const rad = (point.lon * Math.PI) / 180;
    sin += Math.sin(rad);
    cos += Math.cos(rad);
    latSum += point.lat;
  }
  const lon = (Math.atan2(sin / points.length, cos / points.length) * 180) / Math.PI;
  const lat = latSum / points.length;
  let spread = 0;
  for (const point of points) {
    const dLat = Math.abs(point.lat - lat);
    const dLon = Math.abs(((point.lon - lon + 540) % 360) - 180);
    const km = Math.max(dLat, dLon * Math.cos((lat * Math.PI) / 180)) * 111.32;
    if (km > spread) spread = km;
  }
  const stage = map.getContainer().getBoundingClientRect();
  const free = Math.max(
    80,
    Math.min(stage.width - inset.right - 40, stage.height - inset.bottom - 40),
  );
  const perPixel = Math.max(1, (spread * 1000 * 1.15) / (free / 2));
  const mercator = (78271.517 * Math.cos((lat * Math.PI) / 180)) / perPixel;
  return {
    center: [lon, lat],
    zoom: Math.max(1, Math.min(maxZoom, Math.log2(mercator))),
  };
}

/* Radar, conteggi, posizione e aggiornamento automatico */

let radarSteps = [];
let radarIndex = 0;
let radarTimer = null;

function radarLabel(index) {
  const step = radarSteps[index];
  if (!step || !step.time) return "—";
  return new Date(step.time * 1000).toLocaleTimeString("it-IT", {
    hour: "2-digit", minute: "2-digit",
  });
}

function setRadarFrame(index) {
  if (!radarSteps.length || !map) return;
  const source = map.getSource("globe-radar");
  if (!source) return;
  const next = Math.min(Math.max(index, 0), radarSteps.length - 1);
  radarIndex = next;
  source.setTiles([radarSteps[next].tiles]);
  if (els.radarRange) els.radarRange.value = String(next);
  if (els.radarTime) els.radarTime.textContent = radarLabel(next);
}

function stopRadarPlay() {
  if (radarTimer) window.clearInterval(radarTimer);
  radarTimer = null;
  if (els.radarPlay) {
    els.radarPlay.textContent = "Riproduci";
    els.radarPlay.setAttribute("aria-pressed", "false");
  }
}

function toggleRadarPlay() {
  if (radarTimer) {
    stopRadarPlay();
    return;
  }
  if (radarSteps.length < 2) return;
  if (els.radarPlay) {
    els.radarPlay.textContent = "Pausa";
    els.radarPlay.setAttribute("aria-pressed", "true");
  }
  radarTimer = window.setInterval(() => {
    setRadarFrame((radarIndex + 1) % radarSteps.length);
  }, 700);
}

function showRadar(data) {
  if (!map || !layersReady || !data || typeof data.tiles !== "string") return;
  radarSteps = Array.isArray(data.steps) && data.steps.length
    ? data.steps.filter((step) => step && typeof step.tiles === "string")
    : [{ tiles: data.tiles, time: data.time }];
  if (!radarSteps.length) return;
  if (els.radarBar) {
    els.radarBar.hidden = false;
    els.radarRange.min = "0";
    els.radarRange.max = String(Math.max(0, radarSteps.length - 1));
  }
  stopRadarPlay();
  const id = "globe-radar";
  /* RainViewer stops at zoom 7 and answers blank tiles above it: without this
     cap the radar disappears as soon as you zoom into a city. */
  const existing = map.getSource(id);
  if (existing && existing.maxzoom === 7) {
    existing.setTiles([radarSteps[radarSteps.length - 1].tiles]);
  } else {
    if (map.getLayer(id)) map.removeLayer(id);
    if (existing) map.removeSource(id);
    map.addSource(id, {
      type: "raster",
      tiles: [radarSteps[radarSteps.length - 1].tiles],
      tileSize: 256,
      maxzoom: 7,
      attribution: "Radar © RainViewer",
    });
    map.addLayer({
      id,
      type: "raster",
      source: id,
      paint: { "raster-opacity": 0.72 },
    });
  }
  map.setLayoutProperty(id, "visibility", "visible");
  /* The rain goes over the imagery but under the names: a radar frame that
     hides every town is worse than no names at all. */
  for (const layer of LABEL_LAYERS) {
    if (map.getLayer(layer)) map.moveLayer(layer);
  }
  setRadarFrame(radarSteps.length - 1);
}

function hideRadar() {
  stopRadarPlay();
  if (els.radarBar) els.radarBar.hidden = true;
  if (map && map.getLayer("globe-radar")) {
    map.setLayoutProperty("globe-radar", "visibility", "none");
  }
}

function setLayerCount(action, count) {
  const node = els.layerList.querySelector(
    `[data-action="${action}"] .globe-layer-count`,
  );
  if (!node) return;
  const text = count === "" || count === null || count === undefined
    ? ""
    : String(count);
  node.textContent = text;
  node.hidden = !text;
}

function stopRefresh(action) {
  if (action) {
    const timer = refreshTimers.get(action);
    if (timer) window.clearTimeout(timer);
    refreshTimers.delete(action);
    return;
  }
  for (const timer of refreshTimers.values()) window.clearTimeout(timer);
  refreshTimers.clear();
}

/* Each layer keeps its own timer: two layers on means two schedules, not one
   that silently replaces the other. */
function scheduleRefresh(action) {
  stopRefresh(action);
  if (!REFRESH_ACTIONS.includes(action)) return;
  const delay = action === "radar" ? RADAR_REFRESH_MS : REFRESH_MS;
  const timer = window.setTimeout(() => {
    refreshTimers.delete(action);
    if (!enabledActions.includes(action) || document.hidden) return;
    /* A new frame list must not cut the animation the person is watching. */
    if (action === "radar" && radarTimer) {
      scheduleRefresh(action);
      return;
    }
    loadLayer(action, { fresh: true });
  }, delay);
  refreshTimers.set(action, timer);
}

function rememberPosition() {
  if (els.locate) els.locate.setAttribute("aria-pressed", myPosition ? "true" : "false");
}

/* Told the browser "yes" once, the dot stays on the person and the next tap
   comes back to it: a position that vanishes when the globe looks elsewhere
   is worse than no position at all. */
function locateMe() {
  if (!navigator.geolocation) {
    setStatus("Questo browser non fornisce la posizione.");
    return;
  }
  setStatus("Cerco la tua posizione…");
  els.here.disabled = true;
  navigator.geolocation.getCurrentPosition(
    (position) => {
      here = {
        lat: position.coords.latitude,
        lon: position.coords.longitude,
      };
      myPosition = { ...here };
      rememberPosition();
      els.city.value = "";
      els.here.disabled = false;
      setStatus("Posizione trovata.");
      schedulePins();
      reloadLayers();
    },
    () => {
      els.here.disabled = false;
      setStatus("Posizione non disponibile: scrivi la città.");
    },
    { timeout: 10000, maximumAge: 60000 },
  );
}

/* The button on the map: ask once, then centre on the dot you already have. */
function showMyPosition() {
  if (!navigator.geolocation) {
    setStatus("Questo browser non fornisce la posizione.");
    return;
  }
  if (myPosition && map) {
    map.flyTo({
      center: [myPosition.lon, myPosition.lat],
      zoom: Math.max(map.getZoom(), 10),
      duration: 900,
    });
    setStatus(`La tua posizione: ${myPosition.lat.toFixed(5)}, ${myPosition.lon.toFixed(5)}`);
    return;
  }
  setStatus("Cerco la tua posizione…");
  navigator.geolocation.getCurrentPosition(
    (position) => {
      myPosition = {
        lat: position.coords.latitude,
        lon: position.coords.longitude,
      };
      here = { ...myPosition };
      rememberPosition();
      schedulePins();
      if (map) {
        map.flyTo({ center: [myPosition.lon, myPosition.lat], zoom: 11, duration: 900 });
      }
      setStatus(`La tua posizione: ${myPosition.lat.toFixed(5)}, ${myPosition.lon.toFixed(5)}`);
    },
    (error) => {
      setStatus(error && error.code === 1
        ? "Posizione negata: consentila al sito nelle impostazioni del browser."
        : "Posizione non disponibile: scrivi la città.");
    },
    { timeout: 10000, maximumAge: 30000 },
  );
}

/* Results panel */

/* The map keeps its centre in the space the panel leaves free, so the
   markers are never hidden behind it. */
function syncMapPadding({ refit = false } = {}) {
  if (!map) return;
  const inset = mapInset();
  map.setPadding({ top: 0, bottom: inset.bottom, left: 0, right: inset.right });
  /* The radar player lives in the map, so it stops where the panel starts:
     it used to run underneath it, with the time hidden. */
  if (els.radarBar) {
    els.radarBar.style.right = `${Math.max(16, Math.round(inset.right) + 16)}px`;
  }
  const key = `${inset.right}/${inset.bottom}`;
  const changed = key !== lastInsetKey;
  lastInsetKey = key;
  /* A new window size moves the panel: the layer is fitted again, otherwise
     the points keep the centre of the old layout. */
  if (refit && changed && lastView) {
    focusOn(lastView.data, lastView.items, lastView.action);
  }
}

function scheduleResize() {
  window.clearTimeout(resizeTimer);
  resizeTimer = window.setTimeout(() => {
    if (!map) return;
    map.resize();
    syncMapPadding({ refit: true });
  }, 180);
}

function openPanel(title, { pin = false } = {}) {
  els.panelTitle.textContent = title;
  els.panel.hidden = false;
  if (pin) panelPinned = true;
  syncMapPadding();
}

function closePanel() {
  stopSatelliteFocus();
  stopCameraStream();
  panelPinned = false;
  inspectedPoint = null;
  schedulePins();
  els.panel.hidden = true;
  els.panelBody.replaceChildren();
  syncMapPadding();
}

function itemRow(item, onClick) {
  const row = document.createElement("button");
  row.type = "button";
  row.className = "globe-row";
  const title = element("span", "globe-row-title", item.title || "—");
  row.append(title);
  if (item.meta) row.append(element("span", "globe-row-meta", item.meta));
  if (onClick) row.addEventListener("click", onClick);
  else row.disabled = true;
  return row;
}

function askForPoint(action, data, items) {
  const center = data.center || {};
  if (action === "radar") return null;
  if (!Number.isFinite(center.lat) || !Number.isFinite(center.lon)) return null;
  const layer = layerFor(action);
  const names = items
    .map((item) => item.title)
    .filter(Boolean)
    .slice(0, 3);
  const place = center.name ? `intorno a ${center.name}` : "in questo punto";
  let prompt = `Cosa devo sapere su quello che succede ${place}`
    + ` (${center.lat.toFixed(2)}, ${center.lon.toFixed(2)})?`;
  if (layer) prompt += ` Ho aperto il livello «${layer.label}» sul globo`;
  if (names.length) prompt += `: ${names.join(", ")}`;
  prompt += ".";
  const button = document.createElement("button");
  button.type = "button";
  button.className = "globe-panel-ask";
  button.textContent = "Chiedi a NOKK di questo punto";
  button.addEventListener("click", () => {
    window.location.href = `/?ask=${encodeURIComponent(prompt)}`;
  });
  return button;
}

/* The rows of one layer. Several layers on means several sections in the same
   panel, each under the name of what it shows. */
function layerItems(action, view) {
  if (SATELLITE_ACTIONS.includes(action) && satelliteItems.length) return satelliteItems;
  return Array.isArray(view && view.items) ? view.items : [];
}

function appendLayerSection(layer, view, showHeading) {
  const action = layer.action;
  const data = (view && view.data) || {};
  const items = layerItems(action, view);
  if (showHeading) {
    /* A raster layer has no rows to count. */
    const heading = action === "radar" ? layer.label : `${layer.label} · ${items.length}`;
    els.panelBody.append(element("p", "globe-sub", heading));
  }
  if (view && view.error) {
    els.panelBody.append(element("p", "globe-empty", view.error));
    return;
  }
  /* The radar is a picture, not a list: its layer has no rows, and the empty
     message of the other layers ("non disponibile") would be a lie. */
  if (action === "radar") {
    els.panelBody.append(element("p", "globe-note",
      "Radar meteo: le macchie azzurre e gialle sono la pioggia, le più rosse"
      + " la pioggia forte. Se in zona non ne vedi, adesso lì non piove:"
      + " «Riproduci» scorre le due ore precedenti."));
    return;
  }
  const ask = action === activeAction ? askForPoint(action, data, items) : null;
  if (ask) els.panelBody.append(ask);
  /* The layer keeps only the cameras that hand back a frame, so the list is
     every one of them: saying it once is better than a badge on each row. */
  if (action === "cameras" && items.length) {
    els.panelBody.append(element("p", "globe-note",
      "Solo telecamere in diretta: ognuna manda una foto adesso."));
  }
  if (action === "radio") {
    if (!items.length) {
      els.panelBody.append(element("p", "globe-empty", layer.empty));
      return;
    }
    for (const station of items) {
      const row = itemRow(station, () => playStation(station));
      row.classList.add("globe-row-play");
      els.panelBody.append(row);
    }
    return;
  }
  if (!items.length) {
    els.panelBody.append(element("p", "globe-empty", layer.empty));
    return;
  }
  for (const item of items) {
    const clickable = Number.isFinite(item.lat) && Number.isFinite(item.lon);
    let onClick = clickable ? () => focusPoint(item.lat, item.lon) : null;
    if (SATELLITE_ACTIONS.includes(action)) {
      onClick = () => focusSatellite(item.title);
    } else if (action === "cameras" && item.stream) {
      onClick = () => {
        focusPoint(item.lat, item.lon);
        showCameraStream(item);
      };
    }
    els.panelBody.append(itemRow(item, onClick));
  }
}

/* The panel lists every layer that is on: with the switches in the rail there
   is no "current" layer to show, and hiding the others' rows would make them
   invisible exactly when they are on the map. */
function renderLayersPanel() {
  panelPinned = false;
  const on = LAYERS.filter((entry) => enabledActions.includes(entry.action));
  els.panelBody.replaceChildren();
  if (!on.length) {
    openPanel("Livelli");
    els.panelBody.append(element("p", "globe-empty",
      "Nessun livello acceso: tocca un livello per accenderlo."
      + " Puoi tenerne accesi quanti vuoi, anche nessuno."));
    return;
  }
  const single = on.length === 1;
  const only = single ? layerItems(on[0].action, layerViews.get(on[0].action)) : null;
  openPanel(single ? `${on[0].label} · ${only.length}` : `Livelli · ${on.length}`);
  for (const layer of on) {
    appendLayerSection(layer, layerViews.get(layer.action), !single);
  }
}

/* Cameras: the point is only where the camera stands. The OSM node carries the
   address of its picture, so it is shown here and refreshed like a stream. */

function stopCameraTimer() {
  if (cameraTimer) window.clearInterval(cameraTimer);
  cameraTimer = null;
}

/* Closing the picture: the panel is the list, the viewer is the camera. */
function stopCameraStream() {
  stopCameraTimer();
  cameraIndex = -1;
  if (!els.viewer || els.viewer.hidden) return;
  els.viewer.hidden = true;
  els.viewerImage.removeAttribute("src");
  els.viewerImage.hidden = false;
  els.viewerEmpty.hidden = true;
  els.viewerNote.textContent = "";
}

/* The camera's own address is often a site, not a picture: an <img> pointed at
   it fails, and an http:// picture is blocked by the page's CSP. The hub fetches
   it and hands back the frame it found. */
function cameraImageUrl(address, stamp) {
  return `/api/camera?url=${encodeURIComponent(address)}&t=${stamp}`;
}

function cameraStreamUrl(address) {
  return `/api/camera?url=${encodeURIComponent(address)}&stream=1`;
}

function cameraProbeUrl(address) {
  return `/api/camera?url=${encodeURIComponent(address)}&probe=1&t=${Date.now()}`;
}

/* Every second and a bit, ask the hub whether the camera has another frame.
   The frame itself is only downloaded when it really changed, so a still scene
   costs a few hundred bytes and a live one moves as fast as the camera does. */
const CAMERA_POLL_MS = 1100;

/* The cameras of the layer, in the order the list shows them: the menu walks
   from one to the next without going back to the panel. */
function cameraList() {
  return (pinItems.get("cameras") || [])
    .filter((item) => item && typeof item.stream === "string");
}

function stepCamera(step) {
  const list = cameraList();
  if (cameraIndex < 0 || !list.length) return;
  const next = list[cameraIndex + step];
  if (next) showCameraStream(next);
}

/* The picture opens in the middle of the screen, as large as the window
   allows, with a menu of its own: a frame inside the side panel was too small
   to see anything on an iPad. */
function showCameraStream(camera) {
  if (!camera || typeof camera.stream !== "string") return;
  stopCameraStream();
  closePanel();
  const list = cameraList();
  cameraIndex = list.findIndex((item) => item.stream === camera.stream);
  const image = els.viewerImage;
  const note = els.viewerNote;
  els.viewer.hidden = false;
  els.viewerTitle.textContent = camera.title || "Telecamera";
  els.viewerMeta.textContent = camera.meta || "";
  els.viewerMeta.hidden = !camera.meta;
  els.viewerPrev.disabled = cameraIndex <= 0;
  els.viewerNext.disabled = cameraIndex < 0 || cameraIndex >= list.length - 1;
  els.viewerLink.href = camera.stream;
  els.viewerRefresh.textContent = "Aggiorna";
  image.alt = camera.title || "Telecamera";
  image.decoding = "async";
  image.hidden = false;
  els.viewerEmpty.hidden = true;
  note.textContent = "Carico il fotogramma…";
  const address = camera.stream;
  let failures = 0;
  let streaming = false;
  const clock = () => new Date().toLocaleTimeString("it-IT", {
    hour: "2-digit", minute: "2-digit", second: "2-digit",
  });

  /* The next frame is decoded off screen and swapped in when it is ready: a
     timer that just rewrites src flickers, and on iPad it shows the old frame
     until the new one is whole. */
  const swapFrame = (url) => {
    const next = new Image();
    next.decoding = "async";
    next.onload = () => {
      image.src = url;
      image.hidden = false;
      els.viewerEmpty.hidden = true;
    };
    next.onerror = () => {
      image.hidden = true;
      els.viewerEmpty.hidden = false;
    };
    next.src = url;
  };

  const tick = async () => {
    if (document.hidden || els.viewer.hidden || streaming) return;
    try {
      const response = await fetch(cameraProbeUrl(address), { cache: "no-store" });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || "Telecamera non raggiungibile.");
      failures = 0;
      if (data.live) {
        /* An MJPEG camera is already a stream: the <img> keeps receiving
           frames, and there is nothing to poll. */
        streaming = true;
        image.src = cameraStreamUrl(address);
        note.textContent = "● Diretta: il video arriva dalla telecamera.";
        return;
      }
      if (data.changed) {
        swapFrame(cameraImageUrl(address, Date.now()));
        note.textContent = `● Diretta · fotogramma delle ${clock()}`;
      }
    } catch (error) {
      failures += 1;
      if (failures === 4) {
        note.textContent = "Telecamera non raggiungibile adesso: riprovo…";
        els.viewerRefresh.textContent = "Riprova";
      }
    }
  };

  image.onload = () => {
    image.hidden = false;
    els.viewerEmpty.hidden = true;
    note.textContent = note.textContent.startsWith("●")
      ? note.textContent
      : "● Diretta · in attesa del prossimo fotogramma";
  };
  image.onerror = () => {
    image.hidden = true;
    els.viewerEmpty.hidden = false;
    note.textContent = "";
    els.viewerRefresh.textContent = "Riprova";
  };
  /* One first frame, then the probe loop: the fastest the camera goes, the
     faster the picture moves. */
  image.src = cameraImageUrl(address, Date.now());
  cameraTimer = window.setInterval(tick, CAMERA_POLL_MS);
  tick();
  setStatus(`Telecamera: ${camera.title || "senza nome"}.`);
}

/* Radio: a station plays here; the hub's shared stream lives in the settings. */

function playStation(station) {
  if (!station || typeof station.url !== "string") return;
  els.audio.src = station.url;
  els.audio.play().catch(() => {
    setStatus("Stazione non raggiungibile.");
  });
  setStatus(`In riproduzione: ${station.title}`);
}

function syncStreamButton() {
  const playing = !els.audio.paused && Boolean(els.audio.src);
  els.streamPlay.setAttribute("aria-pressed", String(playing));
  els.streamPlay.textContent = playing ? "Ferma flusso" : "Riproduci flusso";
}

/* The optional God's Eye View embed and the other tools stay in this page. */

function imageGrid(items) {
  const grid = element("div", "globe-images");
  for (const item of items.slice(0, 8)) {
    if (!item || typeof item.url !== "string") continue;
    const link = document.createElement("a");
    link.className = "globe-image";
    link.href = item.link || item.url;
    link.target = "_blank";
    link.rel = "noreferrer noopener";
    const picture = document.createElement("img");
    picture.loading = "lazy";
    picture.src = item.url;
    picture.alt = item.caption || "Immagine";
    link.append(picture, element("span", "globe-caption", item.caption || ""));
    grid.append(link);
  }
  return grid;
}

function mountEmbed(embed, title) {
  const frame = document.createElement("iframe");
  frame.className = "globe-embed";
  frame.src = embed;
  frame.title = title || "God's Eye View";
  frame.loading = "eager";
  frame.allow = "fullscreen";
  return frame;
}

function renderWorldView(view) {
  if (!view || typeof view !== "object") return;
  const items = Array.isArray(view.items) ? view.items : [];
  if (view.title) els.panelBody.append(element("p", "globe-sub", String(view.title)));
  if (view.subtitle) els.panelBody.append(element("p", "globe-note", String(view.subtitle)));
  if (view.kind === "images") {
    if (items.length) els.panelBody.append(imageGrid(items));
    else els.panelBody.append(element("p", "globe-empty", "Nessuna immagine."));
    return;
  }
  if (view.kind === "planes") {
    if (!items.length) {
      els.panelBody.append(element("p", "globe-empty", "Nessun aereo adesso."));
      return;
    }
    for (const plane of items) {
      els.panelBody.append(itemRow(plane, null));
    }
    return;
  }
  if (view.kind === "godseye") {
    const globe = view.globe;
    if (globe && typeof globe.embed === "string") {
      els.panelBody.append(mountEmbed(globe.embed, "God's Eye View"));
    }
    if (typeof view.url === "string" && view.url.startsWith("http")) {
      const link = document.createElement("a");
      link.className = "globe-link";
      link.href = view.url;
      link.target = "_blank";
      link.rel = "noreferrer noopener";
      link.textContent = "Apri in God's Eye View";
      els.panelBody.append(link);
    }
    return;
  }
  if (view.kind === "webcams") {
    if (typeof view.embed === "string" && view.embed.startsWith("https://")) {
      els.panelBody.append(mountEmbed(view.embed, view.title || "Mappa live"));
    }
    if (items.length) els.panelBody.append(imageGrid(items));
    if (typeof view.link === "string" && view.link.startsWith("https://")) {
      const link = document.createElement("a");
      link.className = "globe-link";
      link.href = view.link;
      link.target = "_blank";
      link.rel = "noreferrer noopener";
      link.textContent = "Apri le webcam sulla mappa";
      els.panelBody.append(link);
    }
  }
}

async function runTool(action) {
  const city = els.city.value.trim();
  const query = els.query.value.trim();
  if (action === "images" && !query && !city) {
    setStatus("Scrivi cosa cercare.");
    els.query.focus();
    return;
  }
  const tool = TOOLS.find((item) => item.action === action);
  setStatus(`Cerco ${tool ? tool.label.toLowerCase() : "strumento"}…`);
  openPanel(tool ? tool.label : "Strumenti");
  els.panelBody.replaceChildren(element("p", "globe-note", "Attendo i dati…"));
  for (const button of els.toolList.querySelectorAll("[data-action]")) {
    button.setAttribute("aria-pressed", String(button.dataset.action === action));
  }
  try {
    const response = await fetch("/api/world", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, city, query }),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "Strumento non disponibile.");
    setStatus(result.reply || "Pronto.");
    els.panelBody.replaceChildren();
    renderWorldView(result.view);
  } catch (error) {
    setStatus(error.message || "Strumento non disponibile.");
    els.panelBody.replaceChildren(
      element("p", "globe-empty", error.message || "Strumento non disponibile."),
    );
  }
}

async function mountGodsEye() {
  openPanel("God's Eye View");
  els.panelBody.replaceChildren(element("p", "globe-note", "Cerco God's Eye View…"));
  try {
    const response = await fetch("/api/godseye", { cache: "no-store" });
    const data = await response.json().catch(() => ({}));
    if (!response.ok || !data.reachable || typeof data.embed !== "string") {
      throw new Error(data.error || "God's Eye View non raggiungibile.");
    }
    els.panelBody.replaceChildren(mountEmbed(data.embed, "God's Eye View"));
    setStatus("God's Eye View incorporato.");
  } catch (error) {
    setStatus(error.message || "God's Eye View non raggiungibile.");
    els.panelBody.replaceChildren(
      element("p", "globe-empty", error.message || "God's Eye View non raggiungibile."),
    );
  }
}

/* Rail */

function buildRail() {
  for (const layer of LAYERS) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "globe-layer";
    button.dataset.action = layer.action;
    button.setAttribute("aria-pressed", "false");
    const dot = element("span", "globe-layer-dot");
    dot.style.background = `var(${layer.color})`;
    button.append(dot, element("span", "globe-layer-label", layer.label));
    const count = element("span", "globe-layer-count");
    count.hidden = true;
    button.append(count, element("span", "globe-layer-source", layer.source));
    button.addEventListener("click", () => setLayer(layer.action));
    els.layerList.append(button);
  }
  for (const tool of TOOLS) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "globe-layer globe-layer-tool";
    button.dataset.action = tool.action;
    button.append(element("span", "globe-layer-label", tool.label));
    button.append(element("span", "globe-layer-source", tool.source));
    button.addEventListener("click", () => {
      if (tool.action === "gev_embed") {
        mountGodsEye();
        return;
      }
      if (tool.action === "measure") {
        startMeasure(null);
        return;
      }
      activeTool = tool.action;
      markRail();
      els.queryField.hidden = tool.action !== "images";
      runTool(tool.action);
    });
    els.toolList.append(button);
  }
  for (const source of [...LAYERS, ...TOOLS]) {
    const row = document.createElement("li");
    row.className = "globe-source";
    row.dataset.action = source.action;
    row.append(element("span", "globe-source-label", source.label));
    row.append(element("span", "globe-source-state", source.source));
    els.sourceList.append(row);
  }
}

function setSourceState(action, text, state = "") {
  const row = els.sourceList.querySelector(`[data-action="${action}"] .globe-source-state`);
  if (!row) return;
  row.textContent = text;
  row.dataset.state = state;
}

async function checkSources() {
  els.sourceCheck.disabled = true;
  const center = map ? map.getCenter() : { lat: 45.46, lng: 9.19 };
  for (const layer of LAYERS) {
    setSourceState(layer.action, "verifico…", "waiting");
    const params = new URLSearchParams({
      action: layer.action,
      lat: center.lat.toFixed(3),
      lon: center.lng.toFixed(3),
      radius: "60",
    });
    try {
      const response = await fetch(`/api/globe?${params.toString()}`, { cache: "no-store" });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || "non risponde");
      setSourceState(layer.action, `${data.count || 0} elementi`, "ok");
    } catch (error) {
      setSourceState(layer.action, error.message || "non risponde", "error");
    }
  }
  els.sourceCheck.disabled = false;
  setStatus("Controllo fonti completato.");
}

/* Settings: God's Eye View address, shared audio, theme. */

function applyTheme(value) {
  if (window.nokkTheme) {
    window.nokkTheme.apply(value);
  } else {
    const theme = value === "light" ? "light" : "dark";
    document.documentElement.dataset.theme = theme;
  }
  const meta = document.querySelector('meta[name="theme-color"]');
  const isLight = document.documentElement.dataset.theme === "light";
  if (meta && !window.nokkTheme) meta.content = isLight ? "#f4f8fa" : "#191817";
  els.themeSelect.value = window.nokkTheme ? window.nokkTheme.current().id : value;
  applyLayerColors();
}

function openSettings() {
  els.settings.hidden = false;
  els.settingsButton.setAttribute("aria-expanded", "true");
  refreshHubSettings();
}

function closeSettings() {
  els.settings.hidden = true;
  els.settingsButton.setAttribute("aria-expanded", "false");
}

function normalizeStreamUrl(value) {
  const raw = String(value || "").trim();
  if (!raw) return "";
  try {
    const url = new URL(raw, window.location.origin);
    return url.protocol === "http:" || url.protocol === "https:" ? url.href : "";
  } catch {
    return "";
  }
}

function normalizeGodseyeAddress(value) {
  let address = String(value || "").trim().replace(/\/+$/, "");
  if (address && !address.includes("://")) address = `http://${address}`;
  if (!address) return "";
  const parsed = new URL(address);
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new Error("Scrivi l'IP (es. 192.168.1.50:4173) o un indirizzo http://…");
  }
  return address;
}

async function refreshGodseyeStatus() {
  try {
    const response = await fetch("/api/godseye", { cache: "no-store" });
    const data = await response.json().catch(() => ({}));
    if (document.activeElement !== els.godseyeUrl) {
      els.godseyeUrl.value = data.address || "";
      els.godseyeUrl.placeholder = data.url || "http://localhost:4173";
    }
    const openUrl = typeof data.browser_url === "string" && data.browser_url
      ? data.browser_url
      : data.url;
    if (typeof openUrl === "string" && openUrl) els.godseyeOpen.href = openUrl;
    els.godseyeStatus.textContent = data.reachable
      ? `God's Eye View: ${data.url} · ${data.tools} strumenti`
      : (data.error || "God's Eye View non raggiungibile");
  } catch {
    els.godseyeStatus.textContent = "God's Eye View non raggiungibile";
  }
}

async function refreshHubSettings() {
  try {
    const response = await fetch("/api/hub", { cache: "no-store" });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) return;
    stream.url = normalizeStreamUrl(data.stream_url);
    stream.name = typeof data.stream_name === "string" ? data.stream_name : "";
    if (document.activeElement !== els.streamUrl) els.streamUrl.value = stream.url;
    if (document.activeElement !== els.streamName) els.streamName.value = stream.name;
  } catch {
    /* offline: keep the last known stream */
  }
  refreshGodseyeStatus();
}

async function saveHub(payload, statusNode) {
  try {
    const response = await fetch("/api/hub", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "Non salvato.");
    return result;
  } catch (error) {
    if (statusNode) statusNode.textContent = error.message || "Non salvato.";
    return null;
  }
}

async function saveGodseyeAddress() {
  let address;
  try {
    address = normalizeGodseyeAddress(els.godseyeUrl.value);
  } catch (error) {
    els.godseyeStatus.textContent = error.message;
    return;
  }
  els.godseyeSave.disabled = true;
  els.godseyeStatus.textContent = "Salvo…";
  const result = await saveHub({ gods_eye_url: address }, els.godseyeStatus);
  els.godseyeSave.disabled = false;
  if (!result) return;
  els.godseyeUrl.value = typeof result.gods_eye_url === "string" ? result.gods_eye_url : "";
  els.godseyeStatus.textContent = address
    ? `Indirizzo salvato: ${address}`
    : "Indirizzo salvato: torno a quello predefinito del server.";
  await refreshGodseyeStatus();
}

async function saveStream() {
  stream.url = normalizeStreamUrl(els.streamUrl.value);
  stream.name = els.streamName.value.trim().slice(0, 60);
  els.streamUrl.value = stream.url;
  els.streamName.value = stream.name;
  resetStream();
  els.streamStatus.textContent = "Salvo…";
  const result = await saveHub({
    stream_url: stream.url,
    stream_name: stream.name,
  }, els.streamStatus);
  if (!result) return;
  els.streamStatus.textContent = stream.url
    ? `Flusso salvato: ${stream.name || stream.url}`
    : "Flusso salvato: nessun indirizzo.";
}

function resetStream() {
  els.audio.pause();
  els.audio.removeAttribute("src");
  els.audio.load();
  syncStreamButton();
}

function toggleStream() {
  if (!stream.url) {
    els.streamStatus.textContent = "Imposta prima un indirizzo del flusso.";
    els.streamUrl.focus();
    return;
  }
  if (!els.audio.paused) {
    els.audio.pause();
    return;
  }
  if (els.audio.src !== stream.url) els.audio.src = stream.url;
  els.audio.volume = 0.7;
  els.audio.play().then(() => {
    els.streamStatus.textContent = `In riproduzione: ${stream.name || stream.url}`;
  }).catch(() => {
    els.streamStatus.textContent = "Il flusso non parte: controlla l'indirizzo.";
  });
}

/* Boot */

function init() {
  const prefs = loadPrefs();
  if (prefs.city) els.city.value = String(prefs.city).slice(0, 80);
  if (prefs.radius && els.radius.querySelector(`option[value="${prefs.radius}"]`)) {
    els.radius.value = String(prefs.radius);
  }
  /* A stored list of switches wins, even an empty one: "no layer" is a
     choice to keep, not a missing setting. */
  const savedActions = Array.isArray(prefs.actions)
    ? prefs.actions
    : (LAYERS.some((layer) => layer.action === prefs.action) ? [prefs.action] : ["flights"]);
  enabledActions = [...new Set(savedActions)]
    .filter((action) => LAYERS.some((layer) => layer.action === action));
  if (!Array.isArray(prefs.actions) && !enabledActions.length) enabledActions = ["flights"];
  activeAction = enabledActions[enabledActions.length - 1] || "";
  els.themeSelect.value = window.nokkTheme
    ? window.nokkTheme.current().id
    : (document.documentElement.dataset.theme === "light" ? "light" : "dark");
  buildRail();
  markRail();
  createMap();
  for (const action of enabledActions) {
    loadLayer(action, { focus: enabledActions.length === 1 });
  }
  prefetchCameras();
}

els.here.addEventListener("click", locateMe);
els.locate.addEventListener("click", showMyPosition);
els.radarPlay.addEventListener("click", toggleRadarPlay);
els.radarRange.addEventListener("input", () => {
  stopRadarPlay();
  setRadarFrame(Number(els.radarRange.value));
});
els.since.addEventListener("change", () => {
  if (DATED_ACTIONS.includes(activeAction)) loadLayer(activeAction);
});
els.show.addEventListener("click", () => {
  here = null;
  savePrefs();
  reloadLayers();
});
els.city.addEventListener("keydown", (event) => {
  if (event.key !== "Enter") return;
  event.preventDefault();
  here = null;
  savePrefs();
  reloadLayers();
});
/* Leaving the field applies the city too: typing a name and clicking away is
   how the field looked broken. */
els.city.addEventListener("change", () => {
  here = null;
  savePrefs();
  reloadLayers();
});
els.radius.addEventListener("change", () => {
  savePrefs();
  reloadLayers();
});
els.query.addEventListener("keydown", (event) => {
  if (event.key !== "Enter") return;
  event.preventDefault();
  runTool("images");
});
els.panelClose.addEventListener("click", closePanel);
els.sourceCheck.addEventListener("click", checkSources);
els.settingsButton.addEventListener("click", openSettings);
els.settingsClose.addEventListener("click", closeSettings);
els.settings.addEventListener("click", (event) => {
  if (event.target === els.settings) closeSettings();
});
document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  if (!els.viewer.hidden) stopCameraStream();
  else if (measureActive) clearMeasure();
  else if (!els.settings.hidden) closeSettings();
  else if (!els.panel.hidden) closePanel();
});
els.measureUndo.addEventListener("click", removeLastMeasurePoint);
els.measureClear.addEventListener("click", clearMeasure);
els.viewerClose.addEventListener("click", stopCameraStream);
els.viewerRefresh.addEventListener("click", () => {
  const camera = cameraList()[cameraIndex];
  if (camera) showCameraStream(camera);
});
els.viewerPrev.addEventListener("click", () => stepCamera(-1));
els.viewerNext.addEventListener("click", () => stepCamera(1));
els.viewer.addEventListener("click", (event) => {
  if (event.target === els.viewer) stopCameraStream();
});
els.godseyeSave.addEventListener("click", saveGodseyeAddress);
els.godseyeUrl.addEventListener("keydown", (event) => {
  if (event.key === "Enter") saveGodseyeAddress();
});
els.streamUrl.addEventListener("change", saveStream);
els.streamName.addEventListener("change", saveStream);
els.streamPlay.addEventListener("click", toggleStream);
els.audio.addEventListener("play", syncStreamButton);
els.audio.addEventListener("pause", syncStreamButton);
els.streamPlay.setAttribute("aria-pressed", "false");
els.themeSelect.addEventListener("change", () => applyTheme(els.themeSelect.value));

init();
