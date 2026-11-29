//! Ritocchi alla finestra nativa che `egui` non espone.
//!
//! L'unico è la cornice di Windows 11: il sistema disegna sempre un bordo
//! semitrasparente attorno a ogni finestra, e con una finestra trasparente
//! questo bordo resta staccato di qualche pixel dalla pillola, come una
//! seconda forma attorno al notch. `DWMWA_BORDER_COLOR` a `DWMWA_COLOR_NONE` lo
//! toglie; sugli altri sistemi non serve fare niente.

/// Spegne il bordo che il sistema disegna attorno alla finestra.
#[cfg(windows)]
pub fn quiet_frame(frame: &mut eframe::Frame) {
    use raw_window_handle::{HasWindowHandle as _, RawWindowHandle};

    /// `DWMWA_BORDER_COLOR` (Windows 11 22H2 e successivi).
    const BORDER_COLOR: u32 = 34;
    /// `DWMWA_COLOR_NONE`: nessun bordo.
    const COLOR_NONE: u32 = 0xFFFF_FFFE;

    #[link(name = "dwmapi")]
    unsafe extern "system" {
        fn DwmSetWindowAttribute(
            hwnd: *mut core::ffi::c_void,
            attribute: u32,
            value: *const core::ffi::c_void,
            size: u32,
        ) -> i32;
    }

    let Ok(handle) = frame.window_handle() else {
        return;
    };
    let RawWindowHandle::Win32(win32) = handle.as_raw() else {
        return;
    };
    // Su Windows 10 l'attributo non esiste: la chiamata non fa niente.
    unsafe {
        DwmSetWindowAttribute(
            win32.hwnd.get() as *mut core::ffi::c_void,
            BORDER_COLOR,
            &COLOR_NONE as *const u32 as *const core::ffi::c_void,
            size_of::<u32>() as u32,
        );
    }
}

/// Niente da ritoccare: gli altri sistemi non disegnano un bordo proprio.
#[cfg(not(windows))]
pub fn quiet_frame(_frame: &mut eframe::Frame) {}
