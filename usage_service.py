"""Token accounting shared by the web app and the hosted entrypoint."""


def normalize_usage(provider, payload):
    """Read a provider usage object, returning None when it is absent."""
    if not isinstance(payload, dict):
        return None
    usage = payload.get("usage")
    if isinstance(usage, dict):
        input_tokens = usage.get("prompt_tokens", usage.get("input_tokens"))
        output_tokens = usage.get("completion_tokens", usage.get("output_tokens"))
        total = usage.get("total_tokens")
    else:
        usage = payload.get("usageMetadata")
        if not isinstance(usage, dict):
            return None
        input_tokens = usage.get("promptTokenCount")
        output_tokens = usage.get("candidatesTokenCount")
        total = usage.get("totalTokenCount")
    if not all(isinstance(value, (int, float)) and value >= 0 for value in (
        input_tokens, output_tokens,
    )):
        return None
    input_tokens = int(input_tokens)
    output_tokens = int(output_tokens)
    if not isinstance(total, (int, float)) or total < 0:
        total = input_tokens + output_tokens
    return {
        "input": input_tokens,
        "output": output_tokens,
        "total": int(total),
    }


def estimate_usage(messages, reply=""):
    """Conservative fallback when a provider does not return usage."""
    def size(value):
        return max(0, len(str(value or "")))

    input_chars = 0
    for message in messages if isinstance(messages, list) else []:
        if isinstance(message, dict):
            input_chars += size(message.get("content"))
    input_tokens = max(1, input_chars // 4)
    output_tokens = max(0, size(reply) // 4)
    return {
        "input": input_tokens,
        "output": output_tokens,
        "total": input_tokens + output_tokens,
    }


def add_to_day(days, date_key, usage):
    """Return a new day map with one usage record added."""
    if not isinstance(days, dict):
        days = {}
    day = dict(days.get(date_key) or {})
    for key in ("input", "output", "total"):
        day[key] = int(day.get(key, 0)) + int(usage.get(key, 0))
    day["requests"] = int(day.get("requests", 0)) + 1
    days = dict(days)
    days[date_key] = day
    return days
