import re


def _app():
    import app as _app_module
    return _app_module


PLANNER_CONFIRMATION_WORDS = {
    "sì", "si", "sí", "ok", "okay", "vai", "procedi", "confermo",
    "conferma", "salva", "salvare", "crea", "creare", "aggiungi",
    "aggiungere", "fai", "fallo", "perfetto", "esatto", "giusto",
    "corretto", "certo", "daccordo", "d'accordo",
}

PLANNER_PROPOSAL_KEYWORDS = {
    "salvo", "salvare", "creo", "creare", "aggiungo", "aggiungere",
    "inserisco", "inserire", "confermi", "conferma", "vuoi", "titolo",
    "orario", "data", "evento", "appuntamento", "calendario", "impegno",
}

MONTH_NAME_PATTERN = (
    r"gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|"
    r"settembre|ottobre|novembre|dicembre|january|february|march|april|may|"
    r"june|july|august|september|october|november|december"
)


def _planner_conversation_messages(messages):
    """Normalize several message shapes into a list of (role, content)."""
    if messages is None:
        return []
    if isinstance(messages, str):
        messages = [messages]
    result = []
    if isinstance(messages, (list, tuple)):
        for item in messages:
            if isinstance(item, dict):
                role = (
                    item.get("role")
                    or item.get("speaker")
                    or item.get("author")
                    or "user"
                )
                content = item.get("content")
                if isinstance(content, list):
                    parts = []
                    for part in content:
                        if isinstance(part, dict):
                            parts.append(
                                str(
                                    part.get("text")
                                    or part.get("content")
                                    or ""
                                )
                            )
                        else:
                            parts.append(str(part))
                    content = " ".join(parts)
                elif not isinstance(content, str):
                    content = "" if content is None else str(content)
                result.append((str(role), content))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                result.append((str(item[0]), str(item[1])))
            else:
                result.append(("user", str(item)))
    return result


def _planner_date_present(text):
    if not isinstance(text, str) or not text.strip():
        return False
    low = text.casefold()
    patterns = (
        rf"\b\d{{1,2}}\s+(?:{MONTH_NAME_PATTERN})\b",
        rf"\b(?:{MONTH_NAME_PATTERN})\s+\d{{1,2}}\b",
        r"\b\d{1,2}[\/-\.]\d{1,2}(?:[\/-\.]\d{2,4})?\b",
        r"\b\d{4}-\d{2}-\d{2}\b",
    )
    return any(re.search(pattern, low) for pattern in patterns)


def _is_planner_confirmation(text):
    if not isinstance(text, str) or not text.strip():
        return False
    low = text.casefold()
    if "tutto il giorno" in low or "all day" in low or "giornata intera" in low:
        return True
    if any(
        phrase in low
        for phrase in (
            "sì salva", "si salva", "va bene", "ok salva", "procedi",
            "confermo", "conferma",
        )
    ):
        return True
    words = set(re.findall(r"[a-zà-ÿ0-9'-]+", low))
    return bool(words & PLANNER_CONFIRMATION_WORDS)


def _has_prior_planner_context(messages, current_text):
    prior = list(messages)
    # Drop the trailing current user message when it is echoed back.
    if (
        prior
        and prior[-1][0] == "user"
        and prior[-1][1].strip() == (current_text or "").strip()
    ):
        prior = prior[:-1]
    if not prior:
        return False
    user_prior = " ".join(content for role, content in prior if role == "user")
    assistant_prior = " ".join(
        content for role, content in prior if role == "assistant"
    )
    user_words = set(re.findall(r"[a-zà-ÿ0-9'-]+", user_prior.casefold()))
    if user_words & _app().PLANNER_INTENT_WORDS or user_words & _app().STRONG_PLANNER_WORDS:
        return True
    if _planner_date_present(user_prior):
        return True
    assistant_low = assistant_prior.casefold()
    if any(keyword in assistant_low for keyword in PLANNER_PROPOSAL_KEYWORDS):
        return True
    return False


def has_explicit_planner_intent(text, messages=None, conversation=None,
                               history=None, context=None,
                               user_messages=None, **kwargs):
    """Return True for an explicit request to change calendar or tasks.

    A plain confirmation ("sì", "confermo", "tutto il giorno", ...) is also
    accepted when the conversation already asked for or proposed that item.
    """
    # Allow callers to pass the conversation under any common keyword.
    if messages is None and conversation is None and history is None and context is None and user_messages is None:
        for value in kwargs.values():
            if isinstance(value, (list, tuple, str, dict)):
                messages = value
                break
    # A bare list of messages may be passed as the first argument.
    if isinstance(text, (list, tuple)):
        collected = list(text)
        if messages is None:
            messages = collected
        else:
            messages = list(messages) + collected
        last_user = ""
        for role, content in reversed(_planner_conversation_messages(collected)):
            if role == "user" and content.strip():
                last_user = content
                break
        if not (isinstance(text, str) and text.strip()):
            text = last_user
    collected_messages = []
    for candidate in (messages, conversation, history, context, user_messages):
        collected_messages.extend(_planner_conversation_messages(candidate))
    if not isinstance(text, str):
        text = "" if text is None else str(text)
    text = text.strip()
    if not text and collected_messages:
        for role, content in reversed(collected_messages):
            if role == "user" and content.strip():
                text = content.strip()
                break
    if not text and not collected_messages:
        return False

    combined_parts = [content for _role, content in collected_messages] + [text]
    combined_text = " ".join(part for part in combined_parts if part)
    combined_words = set(re.findall(r"[a-zà-ÿ0-9'-]+", combined_text.casefold()))

    # Never allow software/terminal topics to create planner items.
    if _app().has_app_code_intent(combined_text):
        return False
    if combined_words & _app().TERMINAL_CONTEXT_WORDS and not (
        combined_words & _app().STRONG_PLANNER_WORDS
        or combined_words & _app().PLANNER_INTENT_WORDS
    ):
        return False

    words = set(re.findall(r"[a-zà-ÿ0-9'-]+", text.casefold()))
    if "ricordami" in words or "remind" in words:
        return True
    if words & _app().PLANNER_MUTATION_WORDS and words & _app().PLANNER_INTENT_WORDS:
        if words & _app().TERMINAL_CONTEXT_WORDS and not (words & _app().STRONG_PLANNER_WORDS):
            return False
        return True

    # Conversational confirmation: a short reply that confirms a previously
    # requested or proposed planner item.
    if _is_planner_confirmation(text) and _has_prior_planner_context(
        collected_messages, text
    ):
        return True
    return False
