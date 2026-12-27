"""Esecuzione di compiti lunghi in background, con notifica Telegram a fine."""

import subprocess
import threading
import time


def start_background_command(runtime, command, workspace, notify=True, timeout=300):
    """Avvia un comando in un thread separato; a fine invia un messaggio
    Telegram (se configurato) con esito e output sintetico."""
    if not isinstance(command, str) or not command.strip():
        raise ValueError("Comando non valido.")

    def worker():
        started = time.time()
        try:
            completed = subprocess.run(
                command,
                shell=True,
                cwd=workspace,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            exit_code = completed.returncode
            output = (completed.stdout or "") + (completed.stderr or "")
        except subprocess.TimeoutExpired:
            exit_code = 124
            output = "Timeout raggiunto."
        except Exception as error:  # noqa: BLE001
            exit_code = 1
            output = str(error)
        elapsed = round(time.time() - started, 1)
        snippet = output.strip()[:1500] or "(nessun output)"
        status = "completato" if exit_code == 0 else f"fallito (exit {exit_code})"
        message = (
            f"NOKK · lavoro in background {status} in {elapsed}s.\n"
            f"Comando: {command[:300]}\nOutput:\n{snippet}"
        )
        if notify:
            try:
                token = (getattr(runtime, "telegram_config", {}) or {}).get("token")
                chat_ids = (getattr(runtime, "telegram_config", {}) or {}).get(
                    "authorized_chats", []
                )
                if token and chat_ids:
                    for chat_id in chat_ids[:5]:
                        try:
                            runtime._send_telegram_message(token, chat_id, message)
                        except Exception:
                            pass
                else:
                    print(message)
            except Exception:
                try:
                    print(message)
                except Exception:
                    pass
        else:
            print(message)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    return {"ok": True, "started": True, "command": command[:300]}