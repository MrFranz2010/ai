//! Dati che la barra mostra: ora, batteria, musica (MPRIS), meteo, appunti.
//!
//! Un solo thread raccoglie tutto e manda uno [`Snapshot`] all'interfaccia:
//! disegnare non deve mai aspettare un processo o la rete. Le fonti sono quelle
//! di sistema già usate dal dock Python (`playerctl`, `xclip`, sysfs,
//! Open-Meteo): se mancano, lo snapshot lo dice invece di restare vuoto.

use std::path::Path;
use std::process::Command;
use std::sync::mpsc::{self, Receiver};
use std::time::{Duration, Instant};

use chrono::{Datelike, Local, Timelike};
use serde_json::Value;

/// Separatore usato nel formato di `playerctl` (come il dock Python).
const SEPARATOR: char = '\x1f';
const MUSIC_FORMAT: &str = "{{status}}\x1f{{artist}}\x1f{{title}}\x1f{{album}}\x1f{{mpris:length}}\x1f{{mpris:artUrl}}";
const FORECAST_URL: &str = "https://api.open-meteo.com/v1/forecast";
const GEOCODE_URL: &str = "https://geocoding-api.open-meteo.com/v1/search";
/// Quanti testi diversi restano nella scheda Appunti.
pub const CLIPBOARD_HISTORY: usize = 6;

const WEEKDAYS: [&str; 7] = [
    "lunedì",
    "martedì",
    "mercoledì",
    "giovedì",
    "venerdì",
    "sabato",
    "domenica",
];
const MONTHS: [&str; 12] = [
    "gennaio",
    "febbraio",
    "marzo",
    "aprile",
    "maggio",
    "giugno",
    "luglio",
    "agosto",
    "settembre",
    "ottobre",
    "novembre",
    "dicembre",
];

// ---------------------------------------------------------------- stato

#[derive(Clone, Default, Debug)]
pub struct Music {
    pub active: bool,
    pub status: String,
    pub artist: String,
    pub title: String,
    pub album: String,
    /// Perché non c'è musica: playerctl assente, nessun player, errore.
    pub message: String,
}

impl Music {
    pub fn playing(&self) -> bool {
        self.status == "Playing"
    }

    pub fn line(&self) -> String {
        match (self.artist.is_empty(), self.title.is_empty()) {
            (true, true) => self.message.clone(),
            (true, false) => self.title.clone(),
            (false, true) => self.artist.clone(),
            _ => format!("{} — {}", self.artist, self.title),
        }
    }
}

#[derive(Clone, Debug)]
pub struct Weather {
    pub city: String,
    pub temperature: f64,
    pub label: String,
    pub icon: String,
    pub minimum: Option<f64>,
    pub maximum: Option<f64>,
    pub units: String,
    pub updated: String,
    pub error: String,
}

impl Default for Weather {
    fn default() -> Self {
        Self {
            city: String::new(),
            temperature: 0.0,
            label: "—".to_owned(),
            icon: "cloud".to_owned(),
            minimum: None,
            maximum: None,
            units: "metric".to_owned(),
            updated: String::new(),
            error: String::new(),
        }
    }
}

impl Weather {
    pub fn unit_symbol(&self) -> &'static str {
        if self.units == "imperial" {
            "°F"
        } else {
            "°C"
        }
    }

    pub fn temperature_text(&self) -> String {
        format!("{}{}", self.temperature.round() as i64, self.unit_symbol())
    }

    pub fn range_text(&self) -> String {
        match (self.minimum, self.maximum) {
            (Some(min), Some(max)) => {
                format!("min {}° · max {}°", min.round() as i64, max.round() as i64)
            }
            _ => String::new(),
        }
    }
}

/// Tutto ciò che serve a disegnare la barra in un colpo solo.
#[derive(Clone, Debug)]
pub struct Snapshot {
    pub time: String,
    pub date: String,
    pub battery: Option<u8>,
    pub charging: bool,
    pub music: Music,
    pub weather: Weather,
    pub clipboard: Vec<String>,
}

impl Default for Snapshot {
    fn default() -> Self {
        let now = Local::now();
        Self {
            time: format_time(now.hour(), now.minute()),
            date: format_date(now.weekday().num_days_from_monday(), now.day(), now.month()),
            battery: None,
            charging: false,
            music: Music::default(),
            weather: Weather::default(),
            clipboard: Vec::new(),
        }
    }
}

#[derive(Clone, Debug)]
pub struct WeatherSettings {
    pub city: String,
    pub latitude: Option<f64>,
    pub longitude: Option<f64>,
    pub units: String,
    pub refresh: Duration,
}

impl Default for WeatherSettings {
    fn default() -> Self {
        Self {
            city: String::new(),
            latitude: None,
            longitude: None,
            units: "metric".to_owned(),
            refresh: Duration::from_secs(900),
        }
    }
}

impl WeatherSettings {
    pub fn from_value(root: &Value) -> Self {
        let mut settings = Self::default();
        let Some(weather) = root.get("weather").and_then(Value::as_object) else {
            return settings;
        };
        if let Some(city) = weather.get("city").and_then(Value::as_str) {
            settings.city = city.trim().to_owned();
        }
        settings.latitude = weather.get("latitude").and_then(Value::as_f64);
        settings.longitude = weather.get("longitude").and_then(Value::as_f64);
        if let Some(units) = weather.get("units").and_then(Value::as_str) {
            if units == "imperial" {
                settings.units = "imperial".to_owned();
            }
        }
        if let Some(minutes) = weather.get("refresh_minutes").and_then(Value::as_u64) {
            settings.refresh = Duration::from_secs(minutes.clamp(5, 240) * 60);
        }
        settings
    }
}

// ---------------------------------------------------------------- formattazione

pub fn format_time(hour: u32, minute: u32) -> String {
    format!("{hour:02}:{minute:02}")
}

/// «lunedì 29 novembre»: niente locale di sistema, le parole sono qui.
pub fn format_date(weekday: u32, day: u32, month: u32) -> String {
    let weekday = WEEKDAYS[(weekday as usize).min(6)];
    let month = MONTHS[((month.max(1) - 1) as usize).min(11)];
    format!("{weekday} {day} {month}")
}

// ---------------------------------------------------------------- musica

/// Trasforma l'uscita di `playerctl metadata --format` in uno stato.
pub fn parse_music(text: &str) -> Music {
    if text.trim().is_empty() {
        return Music {
            message: "Nessun player attivo".to_owned(),
            ..Music::default()
        };
    }
    let mut parts: Vec<&str> = text.trim_end_matches('\n').split(SEPARATOR).collect();
    while parts.len() < 6 {
        parts.push("");
    }
    let status = parts[0].trim().to_owned();
    let artist = parts[1].trim().to_owned();
    let title = parts[2].trim().to_owned();
    let album = parts[3].trim().to_owned();
    let active = !title.is_empty() || !artist.is_empty();
    Music {
        active,
        status: if status.is_empty() {
            "stopped".to_owned()
        } else {
            status
        },
        artist,
        title,
        album,
        message: if active {
            String::new()
        } else {
            "Nessun player attivo".to_owned()
        },
    }
}

fn run(program: &str, args: &[&str]) -> Result<String, String> {
    let output = Command::new(program).args(args).output();
    match output {
        Ok(output) if output.status.success() => {
            Ok(String::from_utf8_lossy(&output.stdout).to_string())
        }
        Ok(output) => Err(String::from_utf8_lossy(&output.stderr).trim().to_owned()),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
            Err(format!("{program} non è installato"))
        }
        Err(error) => Err(error.to_string()),
    }
}

fn read_music() -> Music {
    match run("playerctl", &["metadata", "--format", MUSIC_FORMAT]) {
        Ok(text) => parse_music(&text),
        Err(error) => {
            let message = if error.contains("non è installato") {
                "Installa playerctl per i controlli musicali".to_owned()
            } else if error.is_empty() {
                "Nessun player attivo".to_owned()
            } else {
                error
            };
            Music {
                message,
                ..Music::default()
            }
        }
    }
}

/// Comandi di riproduzione: `play-pause`, `next`, `previous`.
pub fn music_command(action: &str) {
    let action = action.to_owned();
    std::thread::spawn(move || {
        let _ = run("playerctl", &[action.as_str()]);
    });
}

// ---------------------------------------------------------------- batteria

/// Percentuale della batteria e stato di carica, da sysfs su Linux.
pub fn read_battery(root: &Path) -> (Option<u8>, bool) {
    let Ok(entries) = std::fs::read_dir(root) else {
        return (None, false);
    };
    for entry in entries.flatten() {
        let path = entry.path();
        let name = entry.file_name().to_string_lossy().to_string();
        if !name.starts_with("BAT") {
            continue;
        }
        let capacity = std::fs::read_to_string(path.join("capacity"))
            .ok()
            .and_then(|text| text.trim().parse::<u8>().ok());
        if let Some(capacity) = capacity {
            let status = std::fs::read_to_string(path.join("status")).unwrap_or_default();
            return (Some(capacity.min(100)), status.trim() == "Charging");
        }
    }
    (None, false)
}

// ---------------------------------------------------------------- appunti

fn clipboard_text() -> Option<String> {
    #[cfg(target_os = "linux")]
    {
        let wayland = std::env::var("WAYLAND_DISPLAY").is_ok();
        let text = if wayland {
            run("wl-paste", &["-n"]).ok()
        } else {
            run("xclip", &["-selection", "clipboard", "-o"]).ok()
        };
        return text.filter(|value| !value.trim().is_empty());
    }
    #[cfg(target_os = "windows")]
    {
        return run("powershell", &["-NoProfile", "-Command", "Get-Clipboard"]).ok();
    }
    #[cfg(not(any(target_os = "linux", target_os = "windows")))]
    None
}

/// Aggiunge un testo alla cronologia tenendola corta e senza duplicati.
pub fn push_clipboard(history: &mut Vec<String>, text: &str) {
    let clean = text.trim();
    if clean.is_empty() {
        return;
    }
    let trimmed: String = clean.chars().take(400).collect();
    history.retain(|entry| entry != &trimmed);
    history.insert(0, trimmed);
    history.truncate(CLIPBOARD_HISTORY);
}

// ---------------------------------------------------------------- meteo

/// Etichetta e icona per un codice WMO (i più comuni).
pub fn describe(code: i64, is_day: bool) -> (&'static str, &'static str) {
    let (label, icon) = match code {
        0 => ("Sereno", "sun"),
        1 => ("Prevalentemente sereno", "sun"),
        2 => ("Parzialmente nuvoloso", "cloud"),
        3 => ("Nuvoloso", "cloud"),
        45 | 48 => ("Nebbia", "fog"),
        51 | 53 | 55 | 56 | 57 => ("Pioviggine", "rain"),
        61 | 63 | 65 | 66 | 67 => ("Pioggia", "rain"),
        71 | 73 | 75 | 77 => ("Neve", "snow"),
        80 | 81 | 82 => ("Rovesci", "rain"),
        85 | 86 => ("Rovesci di neve", "snow"),
        95 | 96 | 99 => ("Temporale", "storm"),
        _ => ("—", "cloud"),
    };
    if !is_day && icon == "sun" {
        (label, "moon")
    } else {
        (label, icon)
    }
}

pub fn geocode_url(city: &str) -> String {
    let name: String = city
        .chars()
        .map(|c| if c == ' ' { '+' } else { c })
        .collect();
    format!("{GEOCODE_URL}?name={name}&count=1&language=it&format=json")
}

pub fn forecast_url(latitude: f64, longitude: f64, units: &str) -> String {
    let mut url = format!(
        "{FORECAST_URL}?latitude={latitude:.4}&longitude={longitude:.4}\
         &current=temperature_2m,apparent_temperature,is_day,weather_code,wind_speed_10m\
         &daily=temperature_2m_max,temperature_2m_min&timezone=auto&forecast_days=1"
    );
    if units == "imperial" {
        url.push_str("&temperature_unit=fahrenheit&wind_speed_unit=mph");
    }
    url
}

fn first_float(value: Option<&Value>) -> Option<f64> {
    match value {
        Some(Value::Array(items)) => items.first().and_then(Value::as_f64),
        Some(Value::Number(number)) => number.as_f64(),
        _ => None,
    }
}

pub fn parse_geocode(payload: &Value) -> Option<(f64, f64, String)> {
    let first = payload.get("results")?.as_array()?.first()?;
    let latitude = first.get("latitude")?.as_f64()?;
    let longitude = first.get("longitude")?.as_f64()?;
    let name = first
        .get("name")
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_owned();
    Some((latitude, longitude, name))
}

pub fn parse_weather(payload: &Value, units: &str, city: &str, updated: &str) -> Weather {
    let mut weather = Weather {
        city: city.to_owned(),
        units: units.to_owned(),
        updated: updated.to_owned(),
        ..Weather::default()
    };
    let Some(current) = payload.get("current").and_then(Value::as_object) else {
        weather.error = "Meteo non disponibile.".to_owned();
        return weather;
    };
    let Some(temperature) = current.get("temperature_2m").and_then(Value::as_f64) else {
        weather.error = "Meteo non disponibile.".to_owned();
        return weather;
    };
    weather.temperature = temperature;
    let code = current
        .get("weather_code")
        .and_then(Value::as_i64)
        .unwrap_or(0);
    let is_day = current
        .get("is_day")
        .and_then(Value::as_i64)
        .map(|value| value != 0)
        .unwrap_or(true);
    let (label, icon) = describe(code, is_day);
    weather.label = label.to_owned();
    weather.icon = icon.to_owned();
    let daily = payload.get("daily");
    weather.minimum = first_float(daily.and_then(|value| value.get("temperature_2m_min")));
    weather.maximum = first_float(daily.and_then(|value| value.get("temperature_2m_max")));
    weather
}

fn fetch_weather(settings: &WeatherSettings, resolved: &mut Option<(f64, f64, String)>) -> Weather {
    let updated = Local::now().format("%H:%M").to_string();
    let (latitude, longitude, city) = match (resolved.clone(), settings.latitude, settings.longitude) {
        (Some(cached), _, _) => cached,
        (None, Some(latitude), Some(longitude)) => {
            let city = if settings.city.is_empty() {
                "NOKK".to_owned()
            } else {
                settings.city.clone()
            };
            *resolved = Some((latitude, longitude, city.clone()));
            (latitude, longitude, city)
        }
        _ if !settings.city.is_empty() => {
            match crate::api::http_json(&geocode_url(&settings.city), Duration::from_secs(12))
                .ok()
                .and_then(|payload| parse_geocode(&payload))
            {
                Some((latitude, longitude, name)) => {
                    *resolved = Some((latitude, longitude, name.clone()));
                    (latitude, longitude, name)
                }
                None => {
                    return Weather {
                        city: settings.city.clone(),
                        updated,
                        error: format!("Città «{}» non trovata.", settings.city),
                        ..Weather::default()
                    };
                }
            }
        }
        _ => {
            return Weather {
                updated,
                error: "Indica la città in dock.json (weather.city).".to_owned(),
                ..Weather::default()
            };
        }
    };
    let url = forecast_url(latitude, longitude, &settings.units);
    match crate::api::http_json(&url, Duration::from_secs(12)) {
        Ok(payload) => parse_weather(&payload, &settings.units, &city, &updated),
        Err(error) => Weather {
            city,
            updated,
            error,
            ..Weather::default()
        },
    }
}

// ---------------------------------------------------------------- ciclo

/// Avvia il thread che aggiorna lo snapshot e restituisce il canale.
///
/// Il primo snapshot arriva subito (ora e batteria), il meteo appena la rete
/// risponde.
pub fn spawn(settings: WeatherSettings) -> Receiver<Snapshot> {
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let mut snapshot = Snapshot::default();
        let mut clipboard: Vec<String> = Vec::new();
        let mut resolved: Option<(f64, f64, String)> = None;
        let mut next_weather = Instant::now();
        let mut next_music = Instant::now();
        let mut next_battery = Instant::now();
        let mut next_clipboard = Instant::now();
        loop {
            let now = Local::now();
            snapshot.time = format_time(now.hour(), now.minute());
            snapshot.date = format_date(now.weekday().num_days_from_monday(), now.day(), now.month());

            if Instant::now() >= next_battery {
                let (battery, charging) = read_battery(Path::new("/sys/class/power_supply"));
                snapshot.battery = battery;
                snapshot.charging = charging;
                next_battery = Instant::now() + Duration::from_secs(5);
            }
            if Instant::now() >= next_music {
                snapshot.music = read_music();
                next_music = Instant::now() + Duration::from_secs(2);
            }
            if Instant::now() >= next_clipboard {
                if let Some(text) = clipboard_text() {
                    push_clipboard(&mut clipboard, &text);
                }
                snapshot.clipboard = clipboard.clone();
                next_clipboard = Instant::now() + Duration::from_secs(1);
            }
            if Instant::now() >= next_weather {
                snapshot.weather = fetch_weather(&settings, &mut resolved);
                next_weather = Instant::now() + settings.refresh;
            }
            if tx.send(snapshot.clone()).is_err() {
                return;
            }
            std::thread::sleep(Duration::from_millis(500));
        }
    });
    rx
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn time_and_date_are_italian() {
        assert_eq!(format_time(9, 5), "09:05");
        assert_eq!(format_date(0, 29, 11), "lunedì 29 novembre");
        assert_eq!(format_date(6, 1, 1), "domenica 1 gennaio");
    }

    #[test]
    fn metadata_becomes_a_track() {
        let text = format!("Playing\x1fDaft Punk\x1fInstant Crush\x1fRAM\x1f337000000\x1f");
        let music = parse_music(&text);
        assert!(music.active);
        assert!(music.playing());
        assert_eq!(music.artist, "Daft Punk");
        assert_eq!(music.title, "Instant Crush");
        assert_eq!(music.line(), "Daft Punk — Instant Crush");
    }

    #[test]
    fn empty_metadata_says_no_player() {
        let music = parse_music("");
        assert!(!music.active);
        assert_eq!(music.message, "Nessun player attivo");
    }

    #[test]
    fn missing_fields_do_not_break_parsing() {
        let music = parse_music(&format!("Paused\x1f\x1fSolo titolo"));
        assert!(music.active);
        assert_eq!(music.album, "");
        assert_eq!(music.line(), "Solo titolo");
    }

    #[test]
    fn battery_is_read_from_sysfs() {
        let root = std::env::temp_dir().join(format!("nokk-bat-{}", std::process::id()));
        let battery = root.join("BAT0");
        std::fs::create_dir_all(&battery).unwrap();
        std::fs::write(battery.join("capacity"), "72\n").unwrap();
        std::fs::write(battery.join("status"), "Charging\n").unwrap();
        let (level, charging) = read_battery(&root);
        assert_eq!(level, Some(72));
        assert!(charging);
        let (none, _) = read_battery(Path::new("/nonexistent"));
        assert_eq!(none, None);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn clipboard_history_keeps_latest_and_drops_duplicates() {
        let mut history = vec!["vecchio".to_owned(), "altro".to_owned()];
        push_clipboard(&mut history, "nuovo");
        assert_eq!(history[0], "nuovo");
        push_clipboard(&mut history, "nuovo");
        assert_eq!(history.iter().filter(|entry| *entry == "nuovo").count(), 1);
        push_clipboard(&mut history, "   ");
        assert_eq!(history[0], "nuovo");
    }

    #[test]
    fn weather_codes_become_labels_and_icons() {
        assert_eq!(describe(0, true), ("Sereno", "sun"));
        assert_eq!(describe(0, false), ("Sereno", "moon"));
        assert_eq!(describe(61, true), ("Pioggia", "rain"));
        assert_eq!(describe(95, true), ("Temporale", "storm"));
    }

    #[test]
    fn forecast_payload_is_read() {
        let payload: Value = serde_json::from_str(
            r#"{"current":{"temperature_2m":18.4,"weather_code":3,"is_day":1},
                "daily":{"temperature_2m_min":[11.2],"temperature_2m_max":[21.9]}}"#,
        )
        .unwrap();
        let weather = parse_weather(&payload, "metric", "Roma", "10:30");
        assert_eq!(weather.temperature_text(), "18°C");
        assert_eq!(weather.label, "Nuvoloso");
        assert_eq!(weather.city, "Roma");
        assert_eq!(weather.range_text(), "min 11° · max 22°");
        assert!(weather.error.is_empty());
    }

    #[test]
    fn imperial_units_change_the_symbol() {
        let payload: Value = serde_json::from_str(r#"{"current":{"temperature_2m":65.0}}"#).unwrap();
        let weather = parse_weather(&payload, "imperial", "", "");
        assert_eq!(weather.temperature_text(), "65°F");
    }

    #[test]
    fn geocode_picks_the_first_result() {
        let payload: Value = serde_json::from_str(
            r#"{"results":[{"latitude":41.89,"longitude":12.48,"name":"Roma"}]}"#,
        )
        .unwrap();
        assert_eq!(parse_geocode(&payload), Some((41.89, 12.48, "Roma".to_owned())));
        let empty: Value = serde_json::from_str(r#"{"results":[]}"#).unwrap();
        assert_eq!(parse_geocode(&empty), None);
    }
}
