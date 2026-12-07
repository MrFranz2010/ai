"""Lettura a blocchi dei file di testo, anche molto grandi.

Il modulo non conosce il repository né ``app``: riceve il testo già letto e
restituisce una finestra di righe con l'indicazione di come continuare.
"""

DEFAULT_BLOCK_BYTES = 120_000


def _integer(value, default, name):
    if value is None or value == "":
        return default
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name} deve essere un numero intero.") from None
    if number < 0:
        raise ValueError(f"{name} non può essere negativo.")
    return number


def read_window(text, start_line=1, max_lines=None, max_bytes=DEFAULT_BLOCK_BYTES):
    """Restituisce un blocco di righe del testo, con il blocco successivo.

    ``start_line`` parte da 1. Senza ``max_lines`` il blocco si ferma solo al
    limite di byte, così i file piccoli restano leggibili per intero.
    """
    start_line = _integer(start_line, 1, "start_line")
    if start_line < 1:
        raise ValueError("start_line parte da 1.")
    max_lines = _integer(max_lines, 0, "max_lines")
    max_bytes = max(1, _integer(max_bytes, DEFAULT_BLOCK_BYTES, "max_bytes"))
    lines = text.splitlines(keepends=True)
    total_lines = len(lines)
    if total_lines and start_line > total_lines:
        raise ValueError(
            f"Il file ha {total_lines} righe: start_line {start_line} è "
            "oltre la fine."
        )
    index = start_line - 1
    selected = []
    used = 0
    line_truncated = False
    while index < total_lines:
        if max_lines and len(selected) >= max_lines:
            break
        line = lines[index]
        remaining = max_bytes - used
        if remaining <= 0:
            break
        if len(line) > remaining:
            if selected:
                break
            selected.append(line[:remaining])
            used += remaining
            line_truncated = True
            index += 1
            break
        selected.append(line)
        used += len(line)
        index += 1
    content = "".join(selected)
    result = {
        "total_lines": total_lines,
        "start_line": start_line,
        "end_line": start_line + len(selected) - 1 if selected else start_line - 1,
        "truncated": index < total_lines or line_truncated,
        "content": content,
    }
    if line_truncated:
        result["line_truncated"] = True
        result["hint"] = (
            f"La riga {result['end_line']} supera il limite del blocco e viene "
            "mostrata solo in parte."
        )
    elif index < total_lines:
        result["next_start_line"] = index + 1
        result["hint"] = (
            "Il file è più lungo del blocco: richiama read_repository_file con "
            f"start_line={index + 1} per continuare, oppure usa max_lines per "
            "blocchi più piccoli."
        )
    return result
