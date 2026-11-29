//! «Chiedi a NOKK» — prototipo della finestra di richiesta in Rust (egui/eframe).
//!
//! Nasce per rimpiazzare la versione Tk: lì ogni elemento è un rettangolo
//! disegnato a pixel interi, qui tutto passa dal renderer di egui, che disegna
//! forme, bordi e testo con antialiasing e angoli arrotondati veri.
//!
//! Uso:
//!     cargo run --release -- [--image screenshot.png] [--question "…"]
//!                                [--answer "…"] [--status "…"]
//!
//! Senza argomenti mostra un contenuto di esempio, così si può guardare
//! l'aspetto senza dover parlare con l'API.

use std::io::{self, BufRead, Write};
use std::sync::mpsc::{self, Receiver, TryRecvError};

use eframe::egui;
use egui::{Align2, Color32, CornerRadius, FontId, Margin, Rect, RichText, Stroke, Vec2};

// ---------------------------------------------------------------- palette

/// Gli stessi colori del preset «nokk» del dock: nero pieno, bianco, un solo
/// accento. Se un giorno il tema diventa configurabile, è qui che si innesta.
struct Palette {
    panel: Color32,
    soft: Color32,
    soft_hover: Color32,
    border: Color32,
    text: Color32,
    muted: Color32,
    accent: Color32,
    accent_hover: Color32,
    on_accent: Color32,
    danger: Color32,
}

impl Palette {
    fn nokk() -> Self {
        Self {
            panel: Color32::from_rgb(0x08, 0x08, 0x0a),
            soft: Color32::from_rgb(0x13, 0x13, 0x16),
            soft_hover: Color32::from_rgb(0x1b, 0x1b, 0x20),
            border: Color32::from_rgb(0x24, 0x24, 0x29),
            text: Color32::from_rgb(0xf5, 0xf5, 0xf7),
            muted: Color32::from_rgb(0x8a, 0x8a, 0x90),
            accent: Color32::from_rgb(0xff, 0xff, 0xff),
            accent_hover: Color32::from_rgb(0xe4, 0xe4, 0xe9),
            on_accent: Color32::from_rgb(0x08, 0x08, 0x0a),
            danger: Color32::from_rgb(0xff, 0x6b, 0x81),
        }
    }
}

// ---------------------------------------------------------------- stato

struct AskApp {
    palette: Palette,
    question: String,
    answer: String,
    status: String,
    attachment: Option<Attachment>,
    conversation: Vec<Exchange>,
    copied: bool,
    /// Collegamento con il dock Python: attivo solo con `--bridge`.
    bridge: Option<Receiver<Incoming>>,
    ready_sent: bool,
    pending: Option<String>,
    streaming: Option<String>,
}

struct Attachment {
    title: String,
    detail: String,
    texture: Option<egui::TextureHandle>,
}

struct Exchange {
    question: String,
    answer: String,
    error: bool,
}

struct Config {
    image: Option<String>,
    image_detail: String,
    question: String,
    answer: String,
    status: String,
}

impl Config {
    fn from_args() -> Self {
        let mut config = Self {
            image: None,
            image_detail: "PNG".to_owned(),
            question: "Riassumi cosa mostra lo screenshot".to_owned(),
            answer: "Lo screenshot mostra una finestra scura con tre schede (Musica, Meteo, \
                     Orologio) e una barra inferiore con la batteria al 78%. Il contenuto \
                     principale è la copertina dell'album a sinistra e i controlli di \
                     riproduzione a destra."
                .to_owned(),
            status: "Risposta pronta · 12:04".to_owned(),
        };
        let mut args = std::env::args().skip(1);
        while let Some(flag) = args.next() {
            if flag == "--opaque" {
                continue;
            }
            let value = args.next().unwrap_or_default();
            match flag.as_str() {
                "--image" => {
                    config.image = Some(value.clone());
                    if let Ok(meta) = std::fs::metadata(&value) {
                        config.image_detail = format!("PNG · {}", human_size(meta.len()));
                    }
                }
                "--question" => config.question = value,
                "--answer" => config.answer = value,
                "--status" => config.status = value,
                _ => {}
            }
        }
        config
    }
}

/// Messaggi che il dock Python manda alla finestra (JSON Lines su stdin).
#[derive(serde::Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
enum Incoming {
    Ask { text: String },
    Status { text: String },
    Partial { text: String },
    Reply { text: String },
    Error { message: String },
    Close,
}

/// Scrive una riga JSON su stdout e la rende subito visibile al Python.
fn emit(line: &str) {
    let stdout = io::stdout();
    let mut handle = stdout.lock();
    let _ = writeln!(handle, "{line}");
    let _ = handle.flush();
}

/// Virgolette e barre per un valore JSON: basta per testo e percorsi.
fn json_string(value: &str) -> String {
    serde_json::to_string(value).unwrap_or_else(|_| "\"\"".to_owned())
}

/// Legge stdin riga per riga e consegna i messaggi all'interfaccia.
fn spawn_reader(ctx: egui::Context) -> Receiver<Incoming> {
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let stdin = io::stdin();
        for line in stdin.lock().lines() {
            let Ok(line) = line else { break };
            let line = line.trim();
            if line.is_empty() {
                continue;
            }
            if let Ok(message) = serde_json::from_str::<Incoming>(line) {
                if tx.send(message).is_err() {
                    break;
                }
                ctx.request_repaint();
            }
        }
        // EOF o errore: il Python è sparito, la finestra si chiude.
        let _ = tx.send(Incoming::Close);
        ctx.request_repaint();
    });
    rx
}

fn human_size(bytes: u64) -> String {
    match bytes {
        0..=1023 => format!("{bytes} B"),
        1024..=1_048_575 => format!("{:.0} KB", bytes as f64 / 1024.0),
        _ => format!("{:.1} MB", bytes as f64 / 1_048_576.0),
    }
}

fn load_texture(
    ctx: &egui::Context,
    path: &str,
) -> Option<(egui::TextureHandle, (u32, u32))> {
    let image = image::open(path).ok()?.to_rgba8();
    let (width, height) = image.dimensions();
    let size = [width as usize, height as usize];
    let pixels = image.into_raw();
    let color_image = egui::ColorImage::from_rgba_unmultiplied(size, &pixels);
    let handle = ctx.load_texture("allegato", color_image, egui::TextureOptions::LINEAR);
    Some((handle, (width, height)))
}

impl AskApp {
    fn new(cc: &eframe::CreationContext<'_>, config: Config, bridge: bool) -> Self {
        // Testo un filo più grande e spazi più ariosi dei default di egui.
        cc.egui_ctx.all_styles_mut(|style| {
            style.spacing.item_spacing = Vec2::new(10.0, 10.0);
            style.spacing.button_padding = Vec2::new(10.0, 6.0);
            style.visuals.override_text_color = Some(Color32::from_rgb(0xf5, 0xf5, 0xf7));
            style.visuals.selection.bg_fill = Color32::from_rgb(0x2a, 0x2a, 0x30);
            style.visuals.panel_fill = Color32::TRANSPARENT;
        });

        let attachment = config.image.as_ref().map(|path| match load_texture(&cc.egui_ctx, path) {
            Some((texture, (width, height))) => Attachment {
                title: "Screenshot".to_owned(),
                detail: format!("{} · {width}\u{00d7}{height}", config.image_detail),
                texture: Some(texture),
            },
            None => Attachment {
                title: "Screenshot".to_owned(),
                detail: "immagine non leggibile".to_owned(),
                texture: None,
            },
        });

        let conversation = if config.answer.is_empty() {
            Vec::new()
        } else {
            vec![Exchange {
                question: config.question.clone(),
                answer: config.answer.clone(),
                error: false,
            }]
        };

        let bridge = if bridge {
            Some(spawn_reader(cc.egui_ctx.clone()))
        } else {
            None
        };

        Self {
            palette: Palette::nokk(),
            question: config.question,
            answer: config.answer,
            status: config.status,
            attachment,
            conversation,
            copied: false,
            bridge,
            ready_sent: false,
            pending: None,
            streaming: None,
        }
    }

    fn answer_text(&self) -> String {
        self.conversation
            .iter()
            .map(|exchange| exchange.answer.clone())
            .collect::<Vec<_>>()
            .join("\n\n")
    }

    fn submit(&mut self) {
        let text = self.question.trim().to_owned();
        if text.is_empty() {
            self.status = "Scrivi una domanda prima di inviare.".to_owned();
            return;
        }
        if self.bridge.is_some() {
            // La risposta arriva dal dock Python: qui si mostra solo la domanda
            // e si aspetta `status`/`partial`/`reply`.
            emit(&format!(
                "{{\"type\":\"ask\",\"text\":{}}}",
                json_string(&text)
            ));
            self.pending = Some(text.clone());
            self.streaming = None;
            self.question.clear();
            self.status = "NOKK sta pensando…".to_owned();
            return;
        }
        // Senza bridge la risposta è quella passata da `--answer`: serve solo
        // per guardare l'aspetto della finestra.
        let answer = self.answer.clone();
        self.conversation.push(Exchange {
            question: text,
            answer,
            error: false,
        });
        self.status = "Risposta pronta · adesso".to_owned();
    }

    /// Svuota la coda dei messaggi arrivati dal dock Python.
    fn pump(&mut self, ctx: &egui::Context) {
        let Some(rx) = &self.bridge else { return };
        loop {
            match rx.try_recv() {
                Ok(Incoming::Ask { text }) => {
                    self.pending = Some(text);
                    self.streaming = None;
                    self.status = "NOKK sta pensando…".to_owned();
                }
                Ok(Incoming::Status { text }) => self.status = text,
                Ok(Incoming::Partial { text }) => {
                    self.status = format!("NOKK sta scrivendo… {} caratteri", text.chars().count());
                    self.streaming = Some(text);
                }
                Ok(Incoming::Reply { text }) => {
                    let question = self.pending.take().unwrap_or_default();
                    self.conversation.push(Exchange {
                        question,
                        answer: text,
                        error: false,
                    });
                    self.streaming = None;
                    self.status = "Risposta pronta.".to_owned();
                }
                Ok(Incoming::Error { message }) => {
                    let question = self.pending.take().unwrap_or_default();
                    self.conversation.push(Exchange {
                        question,
                        answer: message,
                        error: true,
                    });
                    self.streaming = None;
                    self.status = "Richiesta non riuscita.".to_owned();
                }
                Ok(Incoming::Close) => {
                    ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                    break;
                }
                Err(TryRecvError::Empty) => break,
                Err(TryRecvError::Disconnected) => break,
            }
        }
    }
}

fn main() -> eframe::Result {
    let config = Config::from_args();
    // Su Xvfb e su alcuni server senza compositor non esiste un visual ARGB:
    // `--opaque` disegna la finestra senza trasparenza (utile per screenshot
    // e per ambienti senza compositing).
    let transparent = !std::env::args().any(|arg| arg == "--opaque");
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([740.0, 620.0])
            .with_min_inner_size([560.0, 420.0])
            // Niente barra del titolo, come nel pannello Tk. Lo sfondo della
            // finestra è trasparente, quindi gli angoli arrotondati del
            // pannello sono veri e non un rettangolo nero intorno.
            .with_decorations(false)
            .with_transparent(transparent),
        centered: true,
        ..Default::default()
    };
    let bridge = std::env::args().any(|arg| arg == "--bridge");
    eframe::run_native(
        "Chiedi a NOKK",
        options,
        Box::new(move |cc| Ok(Box::new(AskApp::new(cc, config, bridge)))),
    )
}

// ---------------------------------------------------------------- interfaccia

impl eframe::App for AskApp {
    fn clear_color(&self, _visuals: &egui::Visuals) -> [f32; 4] {
        egui::Rgba::TRANSPARENT.to_array()
    }

    fn ui(&mut self, ui: &mut egui::Ui, _frame: &mut eframe::Frame) {
        let ctx = ui.ctx().clone();
        self.pump(&ctx);
        if self.bridge.is_some() && !self.ready_sent {
            self.ready_sent = true;
            emit("{\"type\":\"ready\"}");
        }
        if ctx.input(|i| i.key_pressed(egui::Key::Escape)) {
            ctx.send_viewport_cmd(egui::ViewportCommand::Close);
        }

        let outer = ui.max_rect();
        let panel = outer.shrink(8.0);
        ui.painter()
            .rect_filled(panel, CornerRadius::same(22), self.palette.panel);
        ui.painter().rect_stroke(
            panel,
            CornerRadius::same(22),
            Stroke::new(1.0, self.palette.border),
            egui::StrokeKind::Inside,
        );

        // Senza barra del titolo ci si sposta afferrando il pannello; i widget
        // creati dopo hanno la precedenza, quindi il trascinamento vale solo
        // sulle zone vuote.
        let grip = ui.interact(panel, ui.scope_id().with("trascina"), egui::Sense::drag());
        if grip.drag_started() {
            ctx.send_viewport_cmd(egui::ViewportCommand::StartDrag);
        }
        if grip.hovered() {
            ctx.set_cursor_icon(egui::CursorIcon::Grab);
        }

        let mut content = ui.new_child(
            egui::UiBuilder::new()
                .max_rect(panel.shrink2(Vec2::new(22.0, 20.0)))
                .layout(egui::Layout::top_down(egui::Align::Min)),
        );
        self.body(&mut content);
    }
}

impl AskApp {
    fn body(&mut self, ui: &mut egui::Ui) {
        self.search_bar(ui);
        self.section(ui, "ALLEGATI");
        self.attachment_card(ui);
        self.section(ui, "CONVERSAZIONE");
        self.conversation(ui);
        self.footer(ui);
    }

    fn section(&self, ui: &mut egui::Ui, text: &str) {
        ui.add_space(12.0);
        ui.label(
            RichText::new(text)
                .size(10.0)
                .color(self.palette.muted)
                .strong(),
        );
        ui.add_space(2.0);
    }

    fn search_bar(&mut self, ui: &mut egui::Ui) {
        let height = 48.0;
        let width = ui.available_width();
        let (rect, _) = ui.allocate_exact_size(Vec2::new(width, height), egui::Sense::hover());
        let painter = ui.painter();
        painter.rect_filled(rect, CornerRadius::same(15), self.palette.soft);
        painter.rect_stroke(
            rect,
            CornerRadius::same(15),
            Stroke::new(1.0, self.palette.border),
            egui::StrokeKind::Inside,
        );

        // Lente disegnata a mano: cerchio + manico, antialiasing del painter.
        let lens = egui::pos2(rect.left() + 24.0, rect.center().y);
        painter.circle_stroke(lens, 7.5, Stroke::new(1.7, self.palette.muted));
        painter.line_segment(
            [lens + Vec2::new(5.4, 5.4), lens + Vec2::new(10.6, 10.6)],
            Stroke::new(1.7, self.palette.muted),
        );

        let close_rect = chip_rect(rect.right() - 10.0, 32.0, rect.center().y);
        let send_rect = chip_rect(close_rect.left() - 8.0, 74.0, rect.center().y);

        let mut field = ui.new_child(
            egui::UiBuilder::new()
                .max_rect(Rect::from_min_max(
                    egui::pos2(rect.left() + 44.0, rect.top() + 6.0),
                    egui::pos2(send_rect.left() - 12.0, rect.bottom() - 6.0),
                ))
                .layout(egui::Layout::left_to_right(egui::Align::Center)),
        );
        let edit = egui::TextEdit::singleline(&mut self.question)
            .frame(egui::Frame::NONE)
            .font(FontId::proportional(16.0))
            .text_color(self.palette.text)
            .hint_text(
                RichText::new("Chiedi qualcosa a NOKK\u{2026}")
                    .size(15.0)
                    .color(self.palette.muted),
            )
            .desired_width(f32::INFINITY);
        let edit_response = field.add(edit);
        if edit_response.lost_focus() && field.input(|i| i.key_pressed(egui::Key::Enter)) {
            self.submit();
        }

        if pill(ui, close_rect, "\u{00d7}", false, &self.palette).clicked() {
            ctx_close(ui);
        }
        if pill(ui, send_rect, "Invia", true, &self.palette).clicked() {
            self.submit();
        }
    }

    fn attachment_card(&mut self, ui: &mut egui::Ui) {
        let (rect, _) = ui.allocate_exact_size(
            Vec2::new(ui.available_width(), 84.0),
            egui::Sense::hover(),
        );
        ui.painter().rect_filled(rect, CornerRadius::same(14), self.palette.soft);

        let mut row = ui.new_child(
            egui::UiBuilder::new()
                .max_rect(rect.shrink2(Vec2::new(14.0, 12.0)))
                .layout(egui::Layout::left_to_right(egui::Align::Center)),
        );

        let mut remove = None;
        match &self.attachment {
            Some(attachment) => {
                if let Some(texture) = &attachment.texture {
                    row.add(
                        egui::Image::new(egui::load::SizedTexture::new(
                            texture.id(),
                            Vec2::new(96.0, 60.0),
                        ))
                        .corner_radius(CornerRadius::same(10)),
                    );
                    row.add_space(4.0);
                }
                row.vertical(|ui| {
                    ui.label(
                        RichText::new(&attachment.title)
                            .size(14.5)
                            .color(self.palette.text)
                            .strong(),
                    );
                    ui.add_space(3.0);
                    ui.label(
                        RichText::new(&attachment.detail)
                            .size(11.5)
                            .color(self.palette.muted),
                    );
                });
            }
            None => {
                row.label(
                    RichText::new("Nessun allegato")
                        .size(13.5)
                        .color(self.palette.text),
                );
            }
        }

        let chip = chip_rect(rect.right() - 16.0, 84.0, rect.center().y);
        let label = if self.attachment.is_some() {
            "Rimuovi"
        } else {
            "Cattura"
        };
        if pill(&mut row, chip, label, false, &self.palette).clicked() {
            remove = Some(());
        }
        if remove.is_some() && self.attachment.is_some() {
            self.attachment = None;
            self.status = "Allegato rimosso.".to_owned();
        }
    }

    fn conversation(&mut self, ui: &mut egui::Ui) {
        let height = (ui.available_height() - 52.0).max(110.0);
        let (rect, _) = ui.allocate_exact_size(
            Vec2::new(ui.available_width(), height),
            egui::Sense::hover(),
        );
        let mut area = ui.new_child(
            egui::UiBuilder::new()
                .max_rect(rect)
                .layout(egui::Layout::top_down(egui::Align::Min)),
        );
        egui::ScrollArea::vertical()
            .auto_shrink([false, false])
            .show(&mut area, |ui| {
                if self.conversation.is_empty() {
                    let intro = match &self.attachment {
                        Some(_) => {
                            "Screenshot allegato: scrivi cosa vuoi sapere e premi Invia. \
                             Senza domanda parte la richiesta predefinita."
                        }
                        None => "Scrivi una domanda e premi Invio: la risposta compare qui.",
                    };
                    ui.label(RichText::new(intro).size(13.5).color(self.palette.muted));
                    return;
                }
                for exchange in &self.conversation {
                    label_muted(ui, "Tu", &self.palette);
                    ui.add_space(4.0);
                    egui::Frame::NONE
                        .fill(self.palette.soft)
                        .corner_radius(CornerRadius::same(12))
                        .inner_margin(Margin::symmetric(14, 10))
                        .show(ui, |ui| {
                            ui.label(
                                RichText::new(&exchange.question)
                                    .size(14.0)
                                    .color(self.palette.text),
                            );
                        });
                    ui.add_space(12.0);
                    label_muted(ui, "NOKK", &self.palette);
                    ui.add_space(4.0);
                    let color = if exchange.error {
                        self.palette.danger
                    } else {
                        self.palette.text
                    };
                    ui.label(RichText::new(&exchange.answer).size(14.0).color(color));
                    ui.add_space(16.0);
                }
                // Domanda già inviata, risposta non ancora arrivata: il ricambio
                // di stato avviene con i messaggi del dock Python.
                if let Some(pending) = &self.pending {
                    label_muted(ui, "Tu", &self.palette);
                    ui.add_space(4.0);
                    egui::Frame::NONE
                        .fill(self.palette.soft)
                        .corner_radius(CornerRadius::same(12))
                        .inner_margin(Margin::symmetric(14, 10))
                        .show(ui, |ui| {
                            ui.label(RichText::new(pending).size(14.0).color(self.palette.text));
                        });
                    ui.add_space(12.0);
                    label_muted(ui, "NOKK", &self.palette);
                    ui.add_space(4.0);
                    match &self.streaming {
                        Some(text) => {
                            ui.label(RichText::new(text).size(14.0).color(self.palette.text));
                        }
                        None => {
                            ui.label(
                                RichText::new("Sta pensando\u{2026}")
                                    .size(13.5)
                                    .color(self.palette.muted),
                            );
                        }
                    }
                    ui.add_space(16.0);
                }
            });
    }

    fn footer(&mut self, ui: &mut egui::Ui) {
        ui.add_space(8.0);
        let (line, _) = ui.allocate_exact_size(
            Vec2::new(ui.available_width(), 1.0),
            egui::Sense::hover(),
        );
        ui.painter()
            .rect_filled(line, CornerRadius::ZERO, self.palette.border);
        ui.add_space(10.0);

        let (row_rect, _) = ui.allocate_exact_size(
            Vec2::new(ui.available_width(), 32.0),
            egui::Sense::hover(),
        );
        ui.painter().text(
            egui::pos2(row_rect.left(), row_rect.center().y),
            Align2::LEFT_CENTER,
            &self.status,
            FontId::proportional(12.0),
            self.palette.muted,
        );

        let chip = chip_rect(row_rect.right(), 116.0, row_rect.center().y);
        let label = if self.copied {
            "Copiato"
        } else {
            "Copia risposta"
        };
        if pill(ui, chip, label, false, &self.palette).clicked() {
            let text = self.answer_text();
            if text.is_empty() {
                self.status = "Nessuna risposta da copiare.".to_owned();
            } else {
                ui.ctx().copy_text(text);
                self.copied = true;
                self.status = "Risposta copiata negli appunti.".to_owned();
            }
        }
    }
}

impl Drop for AskApp {
    fn drop(&mut self) {
        if self.bridge.is_some() {
            emit("{\"type\":\"closed\"}");
        }
    }
}

/// Etichetta «Tu»/«NOKK» sopra i blocchi della conversazione.
fn label_muted(ui: &mut egui::Ui, text: &str, palette: &Palette) {
    ui.label(RichText::new(text).size(10.0).color(palette.muted).strong());
}

fn ctx_close(ui: &mut egui::Ui) {
    ui.ctx().send_viewport_cmd(egui::ViewportCommand::Close);
}

// ---------------------------------------------------------------- widget

/// Chip del launcher: rettangolo arrotondato, testo centrato, hover.
/// Si disegna a mano perché il `Button` di egui non si allinea alla griglia
/// della barra e porterebbe bordi e padding fuori misura.
fn pill(
    ui: &mut egui::Ui,
    rect: Rect,
    label: &str,
    primary: bool,
    palette: &Palette,
) -> egui::Response {
    let response = ui.interact(rect, ui.scope_id().with(label), egui::Sense::click());
    let hovered = response.hovered();
    let (background, foreground) = if primary {
        (
            if hovered {
                palette.accent_hover
            } else {
                palette.accent
            },
            palette.on_accent,
        )
    } else {
        (
            if hovered {
                palette.soft_hover
            } else {
                palette.soft
            },
            if hovered { palette.text } else { palette.muted },
        )
    };
    ui.painter()
        .rect_filled(rect, CornerRadius::same(9), background);
    ui.painter().text(
        rect.center(),
        Align2::CENTER_CENTER,
        label,
        FontId::proportional(12.5),
        foreground,
    );
    response.on_hover_cursor(egui::CursorIcon::PointingHand)
}

/// Rettangolo di altezza 30 px ancorato al bordo destro della zona.
fn chip_rect(right: f32, width: f32, center_y: f32) -> Rect {
    Rect::from_min_size(
        egui::pos2(right - width, center_y - 15.0),
        Vec2::new(width, 30.0),
    )
}
