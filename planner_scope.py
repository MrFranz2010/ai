"""Piano personale per utente sul server personale.

L'hosting salva già i file per utente e disattiva questo interruttore, così
non sovrascrive il piano che ha caricato lui.
"""

runtime = None

PLANNER_PER_USER = True


def save(data):
    """Salva il piano del server e, se attivo, anche quello dell'utente."""
    runtime.save_json_file(runtime.PLANNER_FILE, data)
    if PLANNER_PER_USER:
        runtime.personal_data.save_planner(
            runtime.personal_data.current_user(), data
        )


def scope(username):
    """Carica il piano dell'utente sopra quello del server."""
    if not PLANNER_PER_USER or not username:
        return
    saved = runtime.personal_data.planner(username)
    data = runtime.validate_planner(saved) if saved else runtime.default_planner()
    with runtime.config_lock:
        runtime.planner.clear()
        runtime.planner.update(data)
