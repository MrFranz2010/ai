"""Budget di contesto, stima dei token e compattazione della conversazione."""

CONTEXT_BUDGET_DEFAULT = 16000
CONTEXT_BUDGET_MIN = 2000
CONTEXT_BUDGET_MAX = 200000
AUTO_COMPACT_DEFAULT = True
AUTO_COMPACT_THRESHOLD_DEFAULT = 70
AUTO_COMPACT_THRESHOLD_MIN = 30
AUTO_COMPACT_THRESHOLD_MAX = 95
COMPACT_KEEP_RECENT_DEFAULT = 8

def trim_chat_context(messages, budget_tokens=CONTEXT_BUDGET_DEFAULT):
    """Keep the first request and the most recent messages within a token budget."""
    if not isinstance(messages, list) or not messages:
        return []
    try:
        budget = int(budget_tokens)
    except (TypeError, ValueError):
        budget = CONTEXT_BUDGET_DEFAULT
    budget = max(CONTEXT_BUDGET_MIN, min(budget, CONTEXT_BUDGET_MAX))

    def cost(message):
        content = message.get("content")
        return max(1, len(content or "") // 4) + 8

    first_user = next(
        (message for message in messages if message.get("role") == "user"), None
    )
    selected = []
    used = cost(first_user) if first_user else 0
    for message in reversed(messages):
        if message is first_user:
            continue
        price = cost(message)
        if selected and used + price > budget:
            break
        selected.append(message)
        used += price
    selected.reverse()
    if first_user is not None and first_user not in selected:
        selected.insert(0, first_user)
    return selected


def _message_token_cost(message):
    content = message.get("content")
    cost = max(1, len(content or "") // 4) + 8
    for attachment in message.get("attachments") or []:
        if not isinstance(attachment, dict):
            continue
        if attachment.get("kind") == "text":
            cost += max(1, len(attachment.get("content") or "") // 4)
        elif attachment.get("kind") == "image":
            cost += 900
    return cost


def estimate_chat_tokens(messages):
    """Stima locale dei token di una conversazione (circa 4 caratteri)."""
    return sum(_message_token_cost(message) for message in messages or [])


def _compaction_line(message):
    text = " ".join((message.get("content") or "").split())
    names = [
        attachment.get("name")
        for attachment in message.get("attachments") or []
        if isinstance(attachment, dict) and attachment.get("name")
    ]
    if names:
        text = f"{text} [allegati: {', '.join(names)}]".strip()
    if len(text) > 320:
        text = text[:317].rstrip() + "…"
    label = "Utente" if message.get("role") == "user" else "NOKK"
    return f"- {label}: {text or '(messaggio vuoto)'}"


def compact_chat_messages(
    messages,
    budget_tokens=CONTEXT_BUDGET_DEFAULT,
    threshold_percent=AUTO_COMPACT_THRESHOLD_DEFAULT,
    keep_recent=COMPACT_KEEP_RECENT_DEFAULT,
    force=False,
):
    """Sostituisce i messaggi centrali con un riepilogo compatto.

    Conserva la prima richiesta e la coda recente (compreso l'ultimo turno) e
    riassume in modo deterministico il resto, senza chiamare il provider.
    Restituisce anche i conteggi prima/dopo, così l'interfaccia può mostrare
    che la chat è stata compattata automaticamente.
    """
    if not isinstance(messages, list) or not messages:
        return {
            "messages": [], "compacted": False, "removed": 0,
            "tokens_before": 0, "tokens_after": 0, "summary": "",
        }
    try:
        budget = int(budget_tokens)
    except (TypeError, ValueError):
        budget = CONTEXT_BUDGET_DEFAULT
    budget = max(CONTEXT_BUDGET_MIN, min(budget, CONTEXT_BUDGET_MAX))
    try:
        threshold = int(threshold_percent)
    except (TypeError, ValueError):
        threshold = AUTO_COMPACT_THRESHOLD_DEFAULT
    threshold = max(
        AUTO_COMPACT_THRESHOLD_MIN, min(threshold, AUTO_COMPACT_THRESHOLD_MAX)
    )
    try:
        keep_recent = int(keep_recent)
    except (TypeError, ValueError):
        keep_recent = COMPACT_KEEP_RECENT_DEFAULT
    keep_recent = max(4, min(keep_recent, 24))
    before = estimate_chat_tokens(messages)
    if not force and before <= int(budget * threshold / 100):
        return {
            "messages": messages, "compacted": False, "removed": 0,
            "tokens_before": before, "tokens_after": before, "summary": "",
        }
    first_index = next(
        (index for index, message in enumerate(messages)
         if message.get("role") == "user"),
        None,
    )
    tail_start = max(0, len(messages) - keep_recent)
    head = []
    if first_index is not None and first_index < tail_start:
        head = [messages[first_index]]
        middle = messages[first_index + 1:tail_start]
    else:
        middle = messages[:tail_start]
    tail = messages[tail_start:]
    if not middle:
        return {
            "messages": messages, "compacted": False, "removed": 0,
            "tokens_before": before, "tokens_after": before, "summary": "",
        }
    kept_tokens = estimate_chat_tokens(head + tail)
    digest_tokens = max(200, budget - kept_tokens - 120)
    digest_chars = min(digest_tokens * 4, 16000)
    lines = []
    used = 0
    for message in reversed(middle):
        line = _compaction_line(message)
        if used + len(line) + 1 > digest_chars:
            break
        lines.append(line)
        used += len(line) + 1
    lines.reverse()
    remitted = len(middle) - len(lines)
    header = (
        "Riepilogo compatto della conversazione precedente "
        f"({len(middle)} messaggi, compattati automaticamente per restare nel "
        "limite di contesto)."
    )
    if remitted > 0:
        header += (
            f" I {remitted} messaggi più vecchi sono stati omessi: chiedi "
            "all'utente se serve un dettaglio che non trovi qui."
        )
    summary = header + "\n\n" + "\n".join(lines)
    summary_message = {"role": "assistant", "content": summary}
    compacted = head + [summary_message] + tail
    after = estimate_chat_tokens(compacted)
    while after > budget and len(lines) > 1:
        lines.pop(0)
        summary_message["content"] = header + "\n\n" + "\n".join(lines)
        after = estimate_chat_tokens(compacted)
    return {
        "messages": compacted,
        "compacted": True,
        "removed": len(middle),
        "tokens_before": before,
        "tokens_after": after,
        "summary": summary_message["content"],
    }
