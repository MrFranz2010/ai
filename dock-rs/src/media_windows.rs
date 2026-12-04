//! La musica su Windows non passa da `playerctl`: si legge dai *controlli media
//! di sistema* (SMTC), gli stessi che mostrano i tasti multimediali e il popup
//! del volume. WinRT non è raggiungibile dal binario senza una dipendenza
//! grossa, quindi lo script giusto — piccolo e senza console — gira con il
//! PowerShell che c'è già su Windows.
//!
//! Il thread della barra chiede i dati ogni 2 secondi: lo script restituisce un
//! JSON con brano, artista, album, stato e posizione, e scrive una volta sola la
//! copertina in `%TEMP%` con un nome che dipende dal brano.

use std::process::Command;

/// Preambolo comune: carica WinRT e permette di aspettare le operazioni
/// asincrone di PowerShell.
const PREAMBLE: &str = r#"
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($operation, $type) {
  $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
  $task.Wait(-1) | Out-Null
  return $task.Result
}
$manager = Await ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager]::RequestAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager])
$session = $manager.GetCurrentSession()
"#;

/// Stato del brano in corso, con la copertina salvata in `%TEMP%`.
const METADATA: &str = r#"
if ($null -eq $session) { [Console]::Out.Write('{}'); exit 0 }
$null = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties, Windows.Media.Control, ContentType = WindowsRuntime]
$props = Await ($session.TryGetMediaPropertiesAsync()) ([Windows.Media.Control.GlobalSystemMediaTransportControlsSessionMediaProperties])
$timeline = $session.GetTimelineProperties()
$art = ''
$artError = ''
try {
  $thumb = $props.Thumbnail
  if ($null -ne $thumb) {
    $key = ($props.Artist, $props.Title, $props.AlbumTitle) -join '|'
    $sha = [System.Security.Cryptography.SHA1]::Create()
    $hash = [System.BitConverter]::ToString($sha.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($key))).Replace('-', '')
    $file = Join-Path $env:TEMP ('nokk-art-' + $hash.Substring(0, 16) + '.png')
    # Un file rimasto vuoto da un tentativo precedente non vale come copertina.
    if ((Test-Path -LiteralPath $file) -and ((Get-Item -LiteralPath $file).Length -eq 0)) {
      Remove-Item -LiteralPath $file -Force
    }
    if (-not (Test-Path -LiteralPath $file)) {
      $stream = Await ($thumb.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
      # Il flusso si legge con i tipi WinRT (DataReader) invece che con
      # WindowsRuntimeStreamExtensions: quella conversione dipende dalla
      # versione di PowerShell e falliva senza dire niente. Non si chiede
      # `$stream.Size`: su alcuni flussi vale 0 anche con la copertina pronta,
      # e la lettura si fermava lì. Si legge a blocchi finché arriva 0.
      $reader = [Windows.Storage.Streams.DataReader]::new($stream.GetInputStreamAt(0))
      $chunks = New-Object 'System.Collections.Generic.List[byte]'
      while ($true) {
        $loaded = Await ($reader.LoadAsync([uint32]65536)) ([uint32])
        if ($loaded -le 0) { break }
        $block = New-Object byte[] $loaded
        $reader.ReadBytes($block)
        $chunks.AddRange($block)
      }
      # I byte si scrivono subito: gli oggetti WinRT arrivano qui come
      # [System.__ComObject] e non hanno Dispose(), quindi non si chiudono a
      # mano — il processo finisce subito dopo e li rilascia da solo.
      if ($chunks.Count -gt 0) {
        [System.IO.File]::WriteAllBytes($file, $chunks.ToArray())
      }
    }
    if ((Test-Path -LiteralPath $file) -and ((Get-Item -LiteralPath $file).Length -gt 0)) {
      $art = 'file://' + ($file -replace '\\', '/')
    } else {
      $artError = 'copertina vuota (0 byte)'
    }
  } else {
    $artError = 'il lettore non offre la copertina'
  }
} catch {
  $artError = $_.Exception.Message
}
[Console]::Out.Write(([pscustomobject]@{
  status = $session.GetPlaybackInfo().PlaybackStatus.ToString()
  artist = $props.Artist
  title = $props.Title
  album = $props.AlbumTitle
  position = [math]::Round($timeline.Position.TotalSeconds, 2)
  duration = [math]::Round($timeline.EndTime.TotalSeconds, 2)
  art = $art
  artError = $artError
} | ConvertTo-Json -Compress))
"#;

/// Salto a un punto del brano: la posizione si dà in tick da 100 ns.
const SEEK: &str = r#"
if ($null -ne $session) {
  $ticks = [long]([TimeSpan]::FromSeconds({seconds}).Ticks)
  $null = Await ($session.TryChangePlaybackPositionAsync($ticks)) ([bool])
}
"#;

/// Comandi di riproduzione: `play-pause`, `next`, `previous`.
const COMMAND: &str = r#"
if ($null -ne $session) {
  switch ('{action}') {
    'play-pause' { $null = Await ($session.TryTogglePlayPauseAsync()) ([bool]) }
    'next' { $null = Await ($session.TrySkipNextAsync()) ([bool]) }
    'previous' { $null = Await ($session.TrySkipPreviousAsync()) ([bool]) }
  }
}
"#;

/// JSON con lo stato del lettore attivo, `{}` quando non c'è.
pub fn metadata() -> Result<String, String> {
    run("nokk-media-read", &format!("{PREAMBLE}{METADATA}"))
}

/// Preme il comando sul lettore attivo; se non c'è, non fa niente.
pub fn command(action: &str) {
    let script = format!("{PREAMBLE}{}", COMMAND.replace("{action}", action));
    let _ = run("nokk-media-cmd", &script);
}

/// Sposta la riproduzione al secondo indicato.
pub fn seek(seconds: f64) {
    let position = format!("{:.3}", seconds.max(0.0));
    let script = format!("{PREAMBLE}{}", SEEK.replace("{seconds}", &position));
    let _ = run("nokk-media-seek", &script);
}

fn run(name: &str, script: &str) -> Result<String, String> {
    let path = std::env::temp_dir().join(format!("{name}.ps1"));
    // Il BOM dice a PowerShell che lo script è UTF-8.
    let mut body = String::from("\u{feff}");
    body.push_str(script);
    std::fs::write(&path, body).map_err(|error| format!("Script non scrivibile ({error})"))?;

    let mut command = Command::new("powershell");
    command
        .args([
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
        ])
        .arg(&path);
    // Nessuna finestra nera che lampeggia a ogni aggiornamento.
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x0800_0000);
    }
    let output = command
        .output()
        .map_err(|error| format!("PowerShell non disponibile ({error})"))?;
    let text = String::from_utf8_lossy(&output.stdout)
        .trim_start_matches('\u{feff}')
        .trim()
        .to_owned();
    if output.status.success() {
        Ok(text)
    } else {
        let detail = String::from_utf8_lossy(&output.stderr);
        let line = detail.lines().next().unwrap_or("").trim();
        Err(if line.is_empty() {
            format!("Controlli media non disponibili (uscita {})", output.status)
        } else {
            line.chars().take(120).collect()
        })
    }
}
