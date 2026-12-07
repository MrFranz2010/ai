"""Verifica che i moduli condivisi siano identici sui due rami web.

Non unisce i rami: confronta soltanto i file che devono restare uguali.
"""

import hashlib
import sys
from pathlib import Path

CORE_FILES = (
    "attachments.py",
    "bot_pipelines.py",
    "bot_routes.py",
    "bots.py",
    "camera_service.py",
    "chat_context.py",
    "chat_runtime.py",
    "config_service.py",
    "globe_service.py",
    "google_calendar.py",
    "http_get.py",
    "http_post.py",
    "machine.py",
    "nokk_workspace.py",
    "planner_model.py",
    "provider_service.py",
    "repository_reader.py",
    "search_service.py",
    "telegram_service.py",
    "tool_registry.py",
    "web_static.py",
    "tests/test_architecture.py",
    "tests/test_bot_pipelines.py",
    "tests/test_nokk_workspace.py",
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    if len(sys.argv) != 3:
        raise SystemExit("uso: check_core_sync.py <cartella-main> <cartella-hosting>")
    left, right = Path(sys.argv[1]), Path(sys.argv[2])
    differences = []
    for name in CORE_FILES:
        left_file, right_file = left / name, right / name
        if not left_file.exists() or not right_file.exists():
            differences.append(f"{name}: file mancante")
        elif digest(left_file) != digest(right_file):
            differences.append(f"{name}: contenuto divergente")
    if differences:
        print("Moduli condivisi divergenti:")
        for item in differences:
            print(f"  - {item}")
        raise SystemExit(1)
    print(f"OK: {len(CORE_FILES)} moduli condivisi identici")


if __name__ == "__main__":
    main()
