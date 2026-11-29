//! La barra: una pillola agganciata in alto che si apre in un pannello a schede.
//!
//! L'idea è quella delle notch di Nusa: da chiusa mostra solo l'essenziale
//! (brano o meteo, ora, batteria), al passaggio del mouse si allarga e mostra
//! le schede Musica, Meteo, Ora, Appunti e NOKK. Tutto disegnato con egui, senza
//! immagini: forme, testi e angoli arrotondati veri.

use std::path::PathBuf;
use std::process::Command;
use std::time::{Duration, Instant};

use eframe::egui;
use egui::{Align2, Color32, CornerRadius, FontId, Rect, RichText, Stroke, Vec2};
use serde_json::Value;

use crate::data::{self, Snapshot, WeatherSettings};

/// Misure della barra chiusa e aperta (punti logici).
const COMPACT: Vec2 = Vec2::new(376.0, 46.0);
const EXPANDED: Vec2 = Vec2::new(560.0, 306.0);
const PANEL_RADIUS: u8 = 23;
/// Quanto si aspetta prima di richiudersi quando il mouse esce.
const COLLAPSE_AFTER: Duration = Duration::from_millis(450);

// ---------------------------------------------------------------- schede

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Tab {
    Music,
    Weather,
    Clock,
    Clipboard,
    Nokk,
}

impl Tab {
    fn key(self) -> &'static str {
        match self {
            Tab::Music => "music",
            Tab::Weather => "weather",
            Tab::Clock => "clock",
            Tab::Clipboard => "clipboard",
            Tab::Nokk => "nokk",
        }
    }

    fn label(self) -> &'static str {
        match self {
            Tab::Music => "Musica",
            Tab::Weather => "Meteo",
            Tab::Clock => "Ora",
            Tab::Clipboard => "Appunti",
            Tab::Nokk => "NOKK",
        }
    }

    fn icon(self) -> &'static str {
        match self {
            Tab::Music => "note",
            Tab::Weather => "sun",
            Tab::Clock => "clock",
            Tab::Clipboard => "clipboard",
            Tab::Nokk => "spark",
        }
    }

    fn from_key(key: &str) -> Option<Self> {
        match key {
            "music" => Some(Tab::Music),
            "weather" => Some(Tab::Weather),
            "clock" => Some(Tab::Clock),
            "clipboard" => Some(Tab::Clipboard),
            "nokk" => Some(Tab::Nokk),
            _ => None,
        }
    }
}

// ---------------------------------------------------------------- tema

#[derive(Clone)]
struct Palette {
    panel: Color32,
    soft: Color32,
    border: Color32,
    text: Color32,
    muted: Color32,
    accent: Color32,
    on_accent: Color32,
}

fn hex(value: &str, fallback: Color32) -> Color32 {
    let text = value.trim().trim_start_matches('#');
    if text.len() != 6 {
        return fallback;
    }
    let parse = |range: std::ops::Range<usize>| u8::from_str_radix(&text[range], 16).ok();
    match (parse(0..2), parse(2..4), parse(4..6)) {
        (Some(r), Some(g), Some(b)) => Color32::from_rgb(r, g, b),
        _ => fallback,
    }
}

fn prune(color: Color32, toward: Color32, amount: f32) -> Color32 {
    let mix = |a: u8, b: u8| (a as f32 + (b as f32 - a as f32) * amount).round() as u8;
    Color32::from_rgb(
        mix(color.r(), toward.r()),
        mix(color.g(), toward.g()),
        mix(color.b(), toward.b()),
    )
}

impl Palette {
    /// Preset del dock con le eventuali sovrascritture di `theme.*`.
    fn from_config(root: &Value) -> Self {
        let preset = root
            .get("theme")
            .and_then(|theme| theme.get("preset"))
            .and_then(Value::as_str)
            .unwrap_or("nokk");
        let base = match preset {
            "midnight" => ("#070a10", "#0f141d", "#1d2532", "#eef2f8", "#7d8798", "#4f9dff", false),
            "graphite" => ("#15161a", "#1e2026", "#2b2e36", "#eceef2", "#8b8f9a", "#f0b429", false),
            "mint" => ("#0b1512", "#14211c", "#21342c", "#e6f2ec", "#87a294", "#4fd1a5", false),
            "sand" => ("#efe9dd", "#fbf8f2", "#ddd5c6", "#221f1a", "#6d675c", "#b4643a", true),
            _ => ("#000000", "#08080a", "#1d1d20", "#f5f5f7", "#8a8a90", "#ffffff", false),
        };
        let theme = root.get("theme");
        let read = |key: &str, fallback: &str| -> String {
            theme
                .and_then(|value| value.get(key))
                .and_then(Value::as_str)
                .filter(|value| !value.trim().is_empty())
                .unwrap_or(fallback)
                .to_owned()
        };
        let background = hex(&read("background", base.0), hex(base.0, Color32::BLACK));
        let panel = hex(&read("panel", base.1), hex(base.1, Color32::BLACK));
        let border = hex(&read("border", base.2), hex(base.2, Color32::BLACK));
        let text = hex(&read("text", base.3), hex(base.3, Color32::WHITE));
        let muted = hex(&read("muted", base.4), hex(base.4, Color32::GRAY));
        let accent = hex(&read("accent", base.5), hex(base.5, Color32::WHITE));
        let light = base.6;
        Self {
            panel,
            soft: prune(panel, text, if light { 0.05 } else { 0.06 }),
            border,
            text,
            muted,
            accent,
            on_accent: if light { panel } else { background },
        }
    }

    fn hover(&self) -> Color32 {
        prune(self.soft, self.accent, 0.10)
    }
}

// ---------------------------------------------------------------- app

pub struct Dock {
    palette: Palette,
    snapshot: Snapshot,
    inbox: std::sync::mpsc::Receiver<Snapshot>,
    tab: Tab,
    tabs: Vec<Tab>,
    expanded: bool,
    left_at: Option<Instant>,
    config_path: PathBuf,
    api_ready: bool,
    placed: bool,
    /// Raggio degli angoli da `theme.radius`.
    radius: u8,
    /// Copertina: indirizzo e texture già caricata.
    art: Option<(String, egui::TextureHandle)>,
}

impl Dock {
    fn new(cc: &eframe::CreationContext<'_>, config_path: PathBuf) -> Self {
        let root: Value = std::fs::read_to_string(&config_path)
            .ok()
            .and_then(|text| serde_json::from_str(&text).ok())
            .unwrap_or(Value::Null);
        let palette = Palette::from_config(&root);
        let weather = WeatherSettings::from_value(&root);

        // Ordine delle schede da `widgets`, saltando quelle che non esistono qui.
        let mut tabs: Vec<Tab> = root
            .get("widgets")
            .and_then(Value::as_array)
            .map(|items| {
                items
                    .iter()
                    .filter_map(Value::as_str)
                    .filter_map(Tab::from_key)
                    .collect()
            })
            .unwrap_or_default();
        if tabs.is_empty() {
            tabs = vec![
                Tab::Music,
                Tab::Weather,
                Tab::Clock,
                Tab::Clipboard,
                Tab::Nokk,
            ];
        }
        let api_ready = !crate::api::ApiConfig::from_value(&root).api_key.is_empty();
        let radius = root
            .get("theme")
            .and_then(|theme| theme.get("radius"))
            .and_then(Value::as_u64)
            .map(|value| value.clamp(8, 34) as u8)
            .unwrap_or(PANEL_RADIUS);

        cc.egui_ctx.all_styles_mut(|style| {
            style.visuals.override_text_color = Some(palette.text);
            style.spacing.item_spacing = Vec2::new(8.0, 8.0);
            style.visuals.panel_fill = Color32::TRANSPARENT;
        });

        Self {
            palette,
            snapshot: Snapshot::default(),
            inbox: data::spawn(weather),
            tab: tabs[0],
            tabs,
            expanded: false,
            left_at: None,
            config_path,
            api_ready,
            placed: false,
            radius,
            art: None,
        }
    }

    fn resize(&mut self, ctx: &egui::Context, expanded: bool) {
        if self.expanded == expanded {
            return;
        }
        self.expanded = expanded;
        let size = if expanded { EXPANDED } else { COMPACT };
        ctx.send_viewport_cmd(egui::ViewportCommand::InnerSize(size));
        // La pillola resta agganciata al centro del bordo superiore.
        if let Some(monitor) = ctx.input(|input| input.viewport().monitor_size) {
            let x = ((monitor.x - size.x) * 0.5).max(0.0);
            ctx.send_viewport_cmd(egui::ViewportCommand::OuterPosition(egui::pos2(x, 0.0)));
        }
    }

    fn drain(&mut self) {
        while let Ok(snapshot) = self.inbox.try_recv() {
            self.snapshot = snapshot;
        }
    }

    /// Carica la copertina una volta sola: la texture resta finché cambia il brano.
    fn sync_art(&mut self, ctx: &egui::Context) {
        let Some(art) = self.snapshot.art.clone() else {
            self.art = None;
            return;
        };
        if self
            .art
            .as_ref()
            .map(|(key, _)| key == &art.key)
            .unwrap_or(false)
        {
            return;
        }
        let image =
            egui::ColorImage::from_rgba_unmultiplied([art.width as usize, art.height as usize], &art.rgba);
        let texture = ctx.load_texture("copertina", image, egui::TextureOptions::LINEAR);
        self.art = Some((art.key.clone(), texture));
    }

    /// Riga che riassume la scheda scelta, per la pillola chiusa.
    fn compact_line(&self) -> String {
        match self.tab {
            Tab::Music => {
                let music = &self.snapshot.music;
                if music.active {
                    music.line()
                } else if music.message.is_empty() {
                    "Nessuna musica".to_owned()
                } else {
                    music.message.clone()
                }
            }
            Tab::Weather => {
                let weather = &self.snapshot.weather;
                if !weather.error.is_empty() {
                    weather.error.clone()
                } else {
                    format!("{} · {}", weather.temperature_text(), weather.label)
                }
            }
            Tab::Clock => format!("{}\u{2009}·\u{2009}{}", self.snapshot.time, self.snapshot.date),
            Tab::Clipboard => self
                .snapshot
                .clipboard
                .first()
                .cloned()
                .unwrap_or_else(|| "Appunti vuoti".to_owned()),
            Tab::Nokk => "Chiedi a NOKK".to_owned(),
        }
    }

    fn battery_text(&self) -> String {
        match self.snapshot.battery {
            Some(level) => {
                if self.snapshot.charging {
                    format!("{level}% ⚡")
                } else {
                    format!("{level}%")
                }
            }
            None => "rete".to_owned(),
        }
    }

    fn open_ask_window(&self, capture: bool) {
        if let Ok(exe) = std::env::current_exe() {
            let mut command = Command::new(exe);
            command.arg("--ask-window");
            if capture {
                // La finestra si apre già con lo scatto allegato.
                command.arg("--capture");
            }
            let _ = command.spawn();
        }
    }

    // ------------------------------------------------------------ disegno
    fn draw_compact(&mut self, ui: &mut egui::Ui, rect: Rect) {
        let palette = self.palette.clone();
        let radius = CornerRadius::same(self.radius);
        let painter = ui.painter();
        painter.rect_filled(rect, radius, palette.panel);
        painter.rect_stroke(
            rect,
            radius,
            Stroke::new(1.0, palette.border),
            egui::StrokeKind::Inside,
        );

        let center_y = rect.center().y;
        match self.art.clone() {
            Some((_, texture)) if self.tab == Tab::Music => {
                let cover =
                    Rect::from_center_size(egui::pos2(rect.left() + 26.0, center_y), Vec2::splat(26.0));
                painter.image(
                    texture.id(),
                    cover,
                    Rect::from_min_max(egui::pos2(0.0, 0.0), egui::pos2(1.0, 1.0)),
                    Color32::WHITE,
                );
            }
            _ => draw_icon(
                painter,
                egui::pos2(rect.left() + 24.0, center_y),
                15.0,
                self.tab.icon(),
                palette.muted,
                palette.panel,
            ),
        }
        // Il testo centrale si accorcia da solo: batteria e ora restano leggibili.
        let font = FontId::proportional(13.0);
        let room = rect.right() - 74.0 - 8.0 - (rect.left() + 42.0);
        let line = fit_text(painter, &self.compact_line(), &font, room);
        painter.text(
            egui::pos2(rect.left() + 42.0, center_y),
            Align2::LEFT_CENTER,
            line,
            font,
            palette.text,
        );
        painter.text(
            egui::pos2(rect.right() - 74.0, center_y),
            Align2::RIGHT_CENTER,
            self.battery_text(),
            FontId::proportional(11.5),
            palette.muted,
        );
        painter.text(
            egui::pos2(rect.right() - 16.0, center_y),
            Align2::RIGHT_CENTER,
            &self.snapshot.time,
            FontId::proportional(13.0),
            palette.text,
        );
    }

    fn draw_open(&mut self, ui: &mut egui::Ui, rect: Rect, ctx: &egui::Context) {
        let palette = self.palette.clone();
        let radius = CornerRadius::same(self.radius);
        let painter = ui.painter();
        painter.rect_filled(rect, radius, palette.panel);
        painter.rect_stroke(
            rect,
            radius,
            Stroke::new(1.0, palette.border),
            egui::StrokeKind::Inside,
        );

        // Intestazione: scheda corrente a sinistra, ora e batteria a destra.
        let header = Rect::from_min_size(rect.min + Vec2::new(18.0, 12.0), Vec2::new(rect.width() - 36.0, 24.0));
        draw_icon(
            painter,
            egui::pos2(header.left() + 8.0, header.center().y),
            15.0,
            self.tab.icon(),
            palette.text,
            palette.panel,
        );
        painter.text(
            egui::pos2(header.left() + 26.0, header.center().y),
            Align2::LEFT_CENTER,
            self.tab.label(),
            FontId::proportional(13.5),
            palette.text,
        );
        painter.text(
            egui::pos2(header.right(), header.center().y),
            Align2::RIGHT_CENTER,
            format!("{}  ·  {}", self.snapshot.time, self.battery_text()),
            FontId::proportional(11.5),
            palette.muted,
        );

        // Rail delle schede.
        let rail = Rect::from_min_size(
            egui::pos2(rect.left() + 14.0, rect.top() + 46.0),
            Vec2::new(rect.width() - 28.0, 34.0),
        );
        let count = self.tabs.len().max(1) as f32;
        let gap = 6.0;
        let chip_width = (rail.width() - gap * (count - 1.0)) / count;
        for (index, tab) in self.tabs.clone().iter().enumerate() {
            let chip = Rect::from_min_size(
                egui::pos2(rail.left() + index as f32 * (chip_width + gap), rail.top()),
                Vec2::new(chip_width, rail.height()),
            );
            let response = ui.interact(
                chip,
                ui.scope_id().with(("tab", tab.key())),
                egui::Sense::click(),
            );
            let selected = *tab == self.tab;
            let background = if selected {
                palette.accent
            } else if response.hovered() {
                palette.hover()
            } else {
                palette.soft
            };
            let foreground = if selected { palette.on_accent } else { palette.muted };
            painter.rect_filled(chip, CornerRadius::same(10), background);
            draw_icon(
                painter,
                egui::pos2(chip.left() + 14.0, chip.center().y),
                12.0,
                tab.icon(),
                foreground,
                background,
            );
            painter.text(
                egui::pos2(chip.left() + 26.0, chip.center().y),
                Align2::LEFT_CENTER,
                tab.label(),
                FontId::proportional(11.5),
                foreground,
            );
            if response.clicked() {
                self.tab = *tab;
            }
        }

        // Contenuto della scheda scelta.
        let body = Rect::from_min_max(
            egui::pos2(rect.left() + 18.0, rail.bottom() + 12.0),
            egui::pos2(rect.right() - 18.0, rect.bottom() - 14.0),
        );
        let mut area = ui.new_child(
            egui::UiBuilder::new()
                .max_rect(body)
                .layout(egui::Layout::top_down(egui::Align::Min)),
        );
        match self.tab {
            Tab::Music => self.page_music(&mut area),
            Tab::Weather => self.page_weather(&mut area),
            Tab::Clock => self.page_clock(&mut area),
            Tab::Clipboard => self.page_clipboard(&mut area),
            Tab::Nokk => self.page_nokk(&mut area, ctx),
        }
    }

    fn page_music(&mut self, ui: &mut egui::Ui) {
        let palette = self.palette.clone();
        let music = self.snapshot.music.clone();
        let cover = self.art.clone();
        ui.horizontal(|ui| {
            // Copertina del brano; finché non arriva, il riquadro con la nota.
            match cover.clone() {
                Some((_, texture)) => {
                    ui.add(
                        egui::Image::new(egui::load::SizedTexture::new(
                            texture.id(),
                            Vec2::new(72.0, 72.0),
                        ))
                        .corner_radius(CornerRadius::same(14)),
                    );
                }
                None => {
                    let (art, _) = ui.allocate_exact_size(Vec2::new(72.0, 72.0), egui::Sense::hover());
                    ui.painter()
                        .rect_filled(art, CornerRadius::same(14), palette.soft);
                    draw_icon(
                        ui.painter(),
                        art.center(),
                        26.0,
                        "note",
                        if music.active { palette.text } else { palette.muted },
                        palette.soft,
                    );
                }
            }
            ui.add_space(6.0);
            ui.vertical(|ui| {
                ui.add_space(4.0);
                ui.label(
                    RichText::new(if music.title.is_empty() {
                        "Nessuna traccia".to_owned()
                    } else {
                        music.title.clone()
                    })
                    .size(16.0)
                    .color(palette.text)
                    .strong(),
                );
                ui.label(
                    RichText::new(if music.artist.is_empty() {
                        music.message.clone()
                    } else {
                        music.artist.clone()
                    })
                    .size(12.5)
                    .color(palette.muted),
                );
                if !music.album.is_empty() {
                    ui.label(RichText::new(music.album.clone()).size(11.0).color(palette.muted));
                }
            });
        });
        // Avanzamento della traccia, quando il player lo sa dire.
        if let Some(progress) = music.progress() {
            ui.add_space(14.0);
            let (bar, _) =
                ui.allocate_exact_size(Vec2::new(ui.available_width(), 5.0), egui::Sense::hover());
            let painter = ui.painter();
            painter.rect_filled(bar, CornerRadius::same(3), palette.soft);
            let filled = Rect::from_min_size(
                bar.min,
                Vec2::new((bar.width() * progress).max(2.0), bar.height()),
            );
            painter.rect_filled(filled, CornerRadius::same(3), palette.text);
            let times = music.time_text();
            if !times.is_empty() {
                ui.add_space(6.0);
                ui.label(RichText::new(times).size(10.5).color(palette.muted));
            }
        }
        ui.add_space(10.0);
        ui.horizontal(|ui| {
            if control(ui, "prev", false, &palette) {
                data::music_command("previous");
            }
            if control(ui, if music.playing() { "pause" } else { "play" }, true, &palette) {
                data::music_command("play-pause");
            }
            if control(ui, "next", false, &palette) {
                data::music_command("next");
            }
            ui.add_space(6.0);
            ui.label(
                RichText::new(if music.active {
                    if music.playing() { "In riproduzione" } else { "In pausa" }
                } else {
                    "playerctl per i controlli"
                })
                .size(11.0)
                .color(palette.muted),
            );
        });
    }

    fn page_weather(&mut self, ui: &mut egui::Ui) {
        let palette = self.palette.clone();
        let weather = self.snapshot.weather.clone();
        if !weather.error.is_empty() {
            ui.label(RichText::new(&weather.error).size(13.0).color(palette.muted));
            return;
        }
        ui.horizontal(|ui| {
            let (icon_rect, _) = ui.allocate_exact_size(Vec2::new(46.0, 46.0), egui::Sense::hover());
            draw_icon(ui.painter(), icon_rect.center(), 34.0, &weather.icon, palette.text, palette.panel);
            ui.add_space(4.0);
            ui.vertical(|ui| {
                ui.label(
                    RichText::new(weather.temperature_text())
                        .size(30.0)
                        .color(palette.text)
                        .strong(),
                );
                ui.label(RichText::new(&weather.label).size(12.5).color(palette.muted));
            });
        });
        ui.add_space(8.0);
        ui.label(
            RichText::new(if weather.city.is_empty() {
                "Città non impostata".to_owned()
            } else {
                weather.city.clone()
            })
            .size(12.0)
            .color(palette.text),
        );
        let range = weather.range_text();
        if !range.is_empty() {
            ui.label(RichText::new(range).size(11.5).color(palette.muted));
        }
        if !weather.updated.is_empty() {
            ui.label(
                RichText::new(format!("aggiornato alle {}", weather.updated))
                    .size(10.5)
                    .color(palette.muted),
            );
        }
    }

    fn page_clock(&mut self, ui: &mut egui::Ui) {
        let palette = self.palette.clone();
        ui.label(
            RichText::new(&self.snapshot.time)
                .size(40.0)
                .color(palette.text)
                .strong(),
        );
        ui.label(RichText::new(&self.snapshot.date).size(13.0).color(palette.muted));
        ui.add_space(10.0);
        let level = self.snapshot.battery;
        ui.horizontal(|ui| {
            let (bar, _) = ui.allocate_exact_size(Vec2::new(150.0, 8.0), egui::Sense::hover());
            ui.painter()
                .rect_filled(bar, CornerRadius::same(4), palette.soft);
            if let Some(level) = level {
                let width = bar.width() * (level as f32 / 100.0);
                let filled = Rect::from_min_size(bar.min, Vec2::new(width.max(4.0), bar.height()));
                ui.painter()
                    .rect_filled(filled, CornerRadius::same(4), palette.accent);
            }
            ui.add_space(8.0);
            ui.label(
                RichText::new(match level {
                    Some(level) => {
                        if self.snapshot.charging {
                            format!("{level}% · in carica")
                        } else {
                            format!("{level}%")
                        }
                    }
                    None => "rete elettrica".to_owned(),
                })
                .size(11.5)
                .color(palette.muted),
            );
        });
    }

    fn page_clipboard(&mut self, ui: &mut egui::Ui) {
        let palette = self.palette.clone();
        if self.snapshot.clipboard.is_empty() {
            ui.label(
                RichText::new("Gli appunti sono vuoti (serve xclip o wl-paste).")
                    .size(12.5)
                    .color(palette.muted),
            );
            return;
        }
        for entry in self.snapshot.clipboard.iter().take(4) {
            let text: String = entry.chars().take(110).collect();
            egui::Frame::NONE
                .fill(palette.soft)
                .corner_radius(CornerRadius::same(10))
                .inner_margin(egui::Margin::symmetric(12, 8))
                .show(ui, |ui| {
                    ui.label(RichText::new(text).size(12.0).color(palette.text));
                });
        }
    }

    fn page_nokk(&mut self, ui: &mut egui::Ui, ctx: &egui::Context) {
        let palette = self.palette.clone();
        ui.label(
            RichText::new("Chiedi a NOKK")
                .size(16.0)
                .color(palette.text)
                .strong(),
        );
        ui.label(
            RichText::new("La finestra di richiesta: domanda, screenshot allegato e risposta.")
                .size(11.5)
                .color(palette.muted),
        );
        ui.add_space(10.0);
        let mut open = false;
        let mut shoot = false;
        ui.horizontal(|ui| {
            let (rect, response) =
                ui.allocate_exact_size(Vec2::new(164.0, 34.0), egui::Sense::click());
            let background = if response.hovered() {
                prune(palette.accent, palette.panel, 0.10)
            } else {
                palette.accent
            };
            ui.painter()
                .rect_filled(rect, CornerRadius::same(10), background);
            ui.painter().text(
                rect.center(),
                Align2::CENTER_CENTER,
                "Apri la finestra",
                FontId::proportional(12.5),
                palette.on_accent,
            );
            open = response
                .on_hover_cursor(egui::CursorIcon::PointingHand)
                .clicked();

            let (shot_rect, shot_response) =
                ui.allocate_exact_size(Vec2::new(160.0, 34.0), egui::Sense::click());
            // Un filo più chiaro del pannello, così si vede che è un pulsante.
            let background = if shot_response.hovered() {
                prune(palette.soft, palette.text, 0.16)
            } else {
                prune(palette.soft, palette.text, 0.07)
            };
            ui.painter()
                .rect_filled(shot_rect, CornerRadius::same(10), background);
            ui.painter().text(
                shot_rect.center(),
                Align2::CENTER_CENTER,
                "Cattura schermo",
                FontId::proportional(12.5),
                palette.text,
            );
            shoot = shot_response
                .on_hover_cursor(egui::CursorIcon::PointingHand)
                .clicked();
        });
        if open || shoot {
            self.open_ask_window(shoot);
            self.resize(ctx, false);
            if shoot {
                // Lo scatto non deve contenere la barra: si nasconde per un
                // attimo e torna da sola, così non resta invisibile se la
                // cattura fallisce.
                ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));
                let back = ctx.clone();
                std::thread::spawn(move || {
                    std::thread::sleep(std::time::Duration::from_millis(1600));
                    back.send_viewport_cmd(egui::ViewportCommand::Visible(true));
                    back.send_viewport_cmd(egui::ViewportCommand::Focus);
                    back.request_repaint();
                });
            }
        }
        ui.add_space(10.0);
        ui.label(
            RichText::new(if self.api_ready {
                "API configurata in dock.json"
            } else {
                "Manca nokk.api_key in dock.json"
            })
            .size(10.5)
            .color(palette.muted),
        );
        ui.label(
            RichText::new(format!("config: {}", self.config_path.display()))
                .size(10.0)
                .color(palette.muted),
        );
    }
}

// ---------------------------------------------------------------- egui app

impl eframe::App for Dock {
    fn clear_color(&self, _visuals: &egui::Visuals) -> [f32; 4] {
        egui::Rgba::TRANSPARENT.to_array()
    }

    fn ui(&mut self, ui: &mut egui::Ui, _frame: &mut eframe::Frame) {
        let ctx = ui.ctx().clone();
        self.drain();
        self.sync_art(&ctx);
        if !self.placed {
            self.placed = true;
            if let Some(monitor) = ctx.input(|input| input.viewport().monitor_size) {
                let x = ((monitor.x - COMPACT.x) * 0.5).max(0.0);
                ctx.send_viewport_cmd(egui::ViewportCommand::OuterPosition(egui::pos2(x, 0.0)));
            }
        }
        // L'orologio deve avanzare anche senza eventi.
        ctx.request_repaint_after(Duration::from_millis(1000));

        if ctx.input(|input| input.key_pressed(egui::Key::Escape)) {
            if self.expanded {
                self.resize(&ctx, false);
            } else {
                ctx.send_viewport_cmd(egui::ViewportCommand::Close);
            }
        }

        let panel = ui.max_rect().shrink(6.0);
        let hovered = ui.rect_contains_pointer(panel);

        // Apertura al passaggio del mouse, chiusura con un attimo di grazia.
        if hovered {
            self.left_at = None;
            if !self.expanded {
                self.resize(&ctx, true);
            }
        } else if self.expanded {
            match self.left_at {
                Some(at) if at.elapsed() >= COLLAPSE_AFTER => {
                    self.left_at = None;
                    self.resize(&ctx, false);
                }
                Some(_) => {}
                None => self.left_at = Some(Instant::now()),
            }
        }

        // Il trascinamento va registrato prima dei widget: in egui chi arriva
        // dopo sta sopra, e preso per ultimo il pannello si mangerebbe i clic
        // sulle schede.
        let grip = ui.interact(panel, ui.scope_id().with("trascina"), egui::Sense::drag());
        if grip.drag_started() {
            ctx.send_viewport_cmd(egui::ViewportCommand::StartDrag);
        }

        if self.expanded {
            self.draw_open(ui, panel, &ctx);
        } else {
            self.draw_compact(ui, panel);
        }
    }
}

pub fn run(opaque: bool) -> eframe::Result {
    let config_path = std::env::var("NOKK_DOCK_CONFIG")
        .ok()
        .filter(|value| !value.trim().is_empty())
        .map(PathBuf::from)
        .unwrap_or_else(crate::api::config_path);
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_inner_size(COMPACT)
            .with_decorations(false)
            .with_transparent(!opaque)
            .with_resizable(false)
            .with_always_on_top(),
        ..Default::default()
    };
    eframe::run_native(
        "NOKK",
        options,
        Box::new(move |cc| Ok(Box::new(Dock::new(cc, config_path)))),
    )
}

// ---------------------------------------------------------------- controlli

/// Pulsante rotondo dei controlli musicali; `true` se è stato premuto.
fn control(ui: &mut egui::Ui, icon: &str, primary: bool, palette: &Palette) -> bool {
    let size = if primary { 40.0 } else { 34.0 };
    let (rect, response) = ui.allocate_exact_size(Vec2::splat(size), egui::Sense::click());
    let background = if primary {
        if response.hovered() {
            prune(palette.accent, palette.panel, 0.12)
        } else {
            palette.accent
        }
    } else if response.hovered() {
        palette.hover()
    } else {
        palette.soft
    };
    ui.painter()
        .circle_filled(rect.center(), size * 0.5, background);
    draw_icon(
        ui.painter(),
        rect.center(),
        size * 0.45,
        icon,
        if primary { palette.on_accent } else { palette.text },
        background,
    );
    response
        .on_hover_cursor(egui::CursorIcon::PointingHand)
        .clicked()
}

/// Accorcia un testo con «…» finché non entra nella larghezza data.
fn fit_text(painter: &egui::Painter, text: &str, font: &FontId, max_width: f32) -> String {
    let measure = |value: &str| {
        painter
            .layout_no_wrap(value.to_owned(), font.clone(), Color32::WHITE)
            .size()
            .x
    };
    if measure(text) <= max_width {
        return text.to_owned();
    }
    let mut kept: Vec<char> = text.chars().collect();
    while !kept.is_empty() {
        kept.pop();
        let candidate = format!("{}\u{2026}", kept.iter().collect::<String>());
        if measure(&candidate) <= max_width {
            return candidate;
        }
    }
    String::new()
}

// ---------------------------------------------------------------- icone

/// Icone disegnate a mano: nessun file, si adattano al colore del tema.
fn draw_icon(
    painter: &egui::Painter,
    center: egui::Pos2,
    size: f32,
    name: &str,
    color: Color32,
    bg: Color32,
) {
    let stroke = Stroke::new((size * 0.12).max(1.2), color);
    let r = size * 0.5;
    match name {
        "note" => {
            painter.circle_filled(center + Vec2::new(-r * 0.45, r * 0.55), r * 0.34, color);
            painter.circle_filled(center + Vec2::new(r * 0.55, r * 0.35), r * 0.34, color);
            painter.line_segment(
                [center + Vec2::new(-r * 0.12, -r * 0.6), center + Vec2::new(-r * 0.12, r * 0.5)],
                stroke,
            );
            painter.line_segment(
                [center + Vec2::new(r * 0.88, -r * 0.8), center + Vec2::new(r * 0.88, r * 0.3)],
                stroke,
            );
            painter.line_segment(
                [center + Vec2::new(-r * 0.12, -r * 0.6), center + Vec2::new(r * 0.88, -r * 0.8)],
                Stroke::new((size * 0.2).max(1.6), color),
            );
        }
        "sun" => {
            painter.circle_stroke(center, r * 0.36, stroke);
            let ray = Stroke::new(stroke.width * 0.8, color);
            for step in 0..8 {
                let angle = std::f32::consts::TAU * step as f32 / 8.0;
                let dir = Vec2::new(angle.cos(), angle.sin());
                painter.line_segment([center + dir * r * 0.58, center + dir * r * 0.92], ray);
            }
        }
        "moon" => {
            // Falce: un cerchio pieno e un secondo cerchio nel colore di fondo.
            painter.circle_filled(center, r * 0.8, color);
            painter.circle_filled(center + Vec2::new(r * 0.45, -r * 0.28), r * 0.72, bg);
        }
        "cloud" => {
            painter.circle_filled(center + Vec2::new(-r * 0.3, 0.0), r * 0.42, color);
            painter.circle_filled(center + Vec2::new(r * 0.1, -r * 0.15), r * 0.5, color);
            painter.circle_filled(center + Vec2::new(r * 0.42, r * 0.05), r * 0.36, color);
            painter.rect_filled(
                Rect::from_center_size(center + Vec2::new(0.0, r * 0.28), Vec2::new(r * 1.5, r * 0.4)),
                CornerRadius::same(3),
                color,
            );
        }
        "rain" | "snow" => {
            draw_icon(painter, center + Vec2::new(0.0, -r * 0.2), size * 0.9, "cloud", color, bg);
            for offset in [-0.45_f32, 0.0, 0.45] {
                painter.line_segment(
                    [
                        center + Vec2::new(r * offset, r * 0.45),
                        center + Vec2::new(r * offset - r * 0.12, r * 0.85),
                    ],
                    stroke,
                );
            }
        }
        "storm" => {
            draw_icon(painter, center + Vec2::new(0.0, -r * 0.25), size * 0.85, "cloud", color, bg);
            painter.line_segment(
                [center + Vec2::new(r * 0.15, r * 0.1), center + Vec2::new(-r * 0.15, r * 0.6)],
                Stroke::new((size * 0.16).max(1.6), color),
            );
        }
        "fog" => {
            for offset in [-0.4_f32, 0.0, 0.4] {
                painter.line_segment(
                    [
                        center + Vec2::new(-r * 0.8, r * offset),
                        center + Vec2::new(r * 0.8, r * offset),
                    ],
                    stroke,
                );
            }
        }
        "clock" => {
            painter.circle_stroke(center, r * 0.85, stroke);
            painter.line_segment([center, center + Vec2::new(0.0, -r * 0.5)], stroke);
            painter.line_segment([center, center + Vec2::new(r * 0.38, 0.0)], stroke);
        }
        "clipboard" => {
            let body = Rect::from_center_size(center, Vec2::new(r * 1.35, r * 1.7));
            painter.rect_stroke(body, CornerRadius::same(4), stroke, egui::StrokeKind::Inside);
            painter.rect_filled(
                Rect::from_center_size(center + Vec2::new(0.0, -r * 0.85), Vec2::new(r * 0.8, r * 0.35)),
                CornerRadius::same(2),
                color,
            );
        }
        "spark" => {
            painter.line_segment(
                [center + Vec2::new(0.0, -r), center + Vec2::new(0.0, r)],
                stroke,
            );
            painter.line_segment(
                [center + Vec2::new(-r, 0.0), center + Vec2::new(r, 0.0)],
                stroke,
            );
            painter.line_segment(
                [center + Vec2::new(-r * 0.55, -r * 0.55), center + Vec2::new(r * 0.55, r * 0.55)],
                stroke,
            );
            painter.line_segment(
                [center + Vec2::new(-r * 0.55, r * 0.55), center + Vec2::new(r * 0.55, -r * 0.55)],
                stroke,
            );
        }
        "play" => {
            painter.add(egui::Shape::convex_polygon(
                vec![
                    center + Vec2::new(-r * 0.45, -r * 0.7),
                    center + Vec2::new(r * 0.7, 0.0),
                    center + Vec2::new(-r * 0.45, r * 0.7),
                ],
                color,
                Stroke::NONE,
            ));
        }
        "pause" => {
            for offset in [-r * 0.35, r * 0.35] {
                painter.rect_filled(
                    Rect::from_center_size(center + Vec2::new(offset, 0.0), Vec2::new(r * 0.32, r * 1.4)),
                    CornerRadius::same(2),
                    color,
                );
            }
        }
        "prev" | "next" => {
            let direction = if name == "next" { 1.0 } else { -1.0 };
            painter.add(egui::Shape::convex_polygon(
                vec![
                    center + Vec2::new(-r * 0.5 * direction, -r * 0.6),
                    center + Vec2::new(r * 0.35 * direction, 0.0),
                    center + Vec2::new(-r * 0.5 * direction, r * 0.6),
                ],
                color,
                Stroke::NONE,
            ));
            painter.rect_filled(
                Rect::from_center_size(
                    center + Vec2::new(r * 0.55 * direction, 0.0),
                    Vec2::new(r * 0.22, r * 1.2),
                ),
                CornerRadius::same(1),
                color,
            );
        }
        _ => {
            painter.circle_filled(center, r * 0.5, color);
        }
    }
}
