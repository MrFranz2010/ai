"""Ricerca web con fallback e cache."""

import base64
import html
import json
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen


runtime = None

def _search_http_json(request, provider):
    try:
        with runtime.urlopen(request, timeout=20) as response:
            body = response.read()
    except HTTPError as error:
        code = error.code
        error.close()
        raise RuntimeError(
            f"{provider} ha rifiutato la richiesta (HTTP {code})."
        ) from None
    except URLError:
        raise RuntimeError(
            f"Impossibile raggiungere {provider}. Controlla la connessione."
        ) from None
    except (OSError, TimeoutError):
        raise RuntimeError(f"Timeout durante la ricerca con {provider}.") from None
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RuntimeError(f"{provider} ha restituito una risposta non valida.") from None
    if not isinstance(payload, dict):
        raise RuntimeError(f"{provider} ha restituito una risposta non valida.")
    return payload


def _exa_search(query, num_results):
    request = Request(
        runtime.EXA_SEARCH_URL,
        data=json.dumps({
            "query": query,
            "numResults": num_results,
            "type": "auto",
            "contents": {"text": {"maxCharacters": 500}},
        }).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "x-api-key": runtime.EXA_API_KEY,
            "User-Agent": "NOKK-web-search",
        },
        method="POST",
    )
    payload = runtime._search_http_json(request, "Exa")
    items = payload.get("results")
    if not isinstance(items, list):
        raise RuntimeError("Exa ha restituito risultati non validi.")
    results = []
    for item in items[:num_results]:
        if not isinstance(item, dict):
            continue
        result = runtime._normalize_search_result(
            item.get("title"), item.get("url"), item.get("text") or item.get("summary"),
        )
        if result:
            results.append(result)
    return results


def _tavily_search(query, num_results):
    request = Request(
        runtime.TAVILY_SEARCH_URL,
        data=json.dumps({
            "api_key": runtime.TAVILY_API_KEY,
            "query": query,
            "max_results": num_results,
            "search_depth": "basic",
            "include_answer": False,
        }).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "NOKK-web-search",
        },
        method="POST",
    )
    payload = runtime._search_http_json(request, "Tavily")
    items = payload.get("results")
    if not isinstance(items, list):
        raise RuntimeError("Tavily ha restituito risultati non validi.")
    results = []
    for item in items[:num_results]:
        if not isinstance(item, dict):
            continue
        result = runtime._normalize_search_result(
            item.get("title"), item.get("url"), item.get("content"),
        )
        if result:
            results.append(result)
    return results


def _serper_search(query, num_results):
    request = Request(
        runtime.SERPER_SEARCH_URL,
        data=json.dumps({"q": query, "num": num_results}).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "X-API-KEY": runtime.SERPER_API_KEY,
            "User-Agent": "NOKK-web-search",
        },
        method="POST",
    )
    payload = runtime._search_http_json(request, "Serper")
    items = payload.get("organic")
    if not isinstance(items, list):
        raise RuntimeError("Serper ha restituito risultati non validi.")
    results = []
    for item in items[:num_results]:
        if not isinstance(item, dict):
            continue
        result = runtime._normalize_search_result(
            item.get("title"), item.get("link"), item.get("snippet"),
        )
        if result:
            results.append(result)
    return results


def _duckduckgo_search(query, num_results):
    request = Request(
        runtime.DUCKDUCKGO_SEARCH_URL,
        data=urlencode({"q": query, "kl": "it-it"}).encode("utf-8"),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept": "text/html",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0 Safari/537.36"
            ),
        },
        method="POST",
    )
    try:
        with runtime.urlopen(request, timeout=20) as response:
            status = getattr(response, "status", 200)
            page = response.read(2_000_000).decode("utf-8", "replace")
    except HTTPError as error:
        code = error.code
        error.close()
        raise RuntimeError(
            f"DuckDuckGo ha rifiutato la richiesta (HTTP {code})."
        ) from None
    except URLError:
        raise RuntimeError(
            "Impossibile raggiungere DuckDuckGo. Controlla la connessione."
        ) from None
    except (OSError, TimeoutError):
        raise RuntimeError("Timeout durante la ricerca con DuckDuckGo.") from None
    if status == 202 or "anomaly.js" in page or "bots use DuckDuckGo too" in page:
        raise RuntimeError(
            "DuckDuckGo ha richiesto una verifica anti-bot e ha bloccato "
            "la ricerca automatica."
        )
    parser = runtime._DuckDuckGoParser()
    parser.feed(page)
    results = []
    seen = set()
    for item in parser.results:
        target = runtime._duckduckgo_target(item.get("url"))
        result = runtime._normalize_search_result(
            item.get("title"), target, item.get("snippet"),
        )
        if result and result["url"] not in seen:
            seen.add(result["url"])
            results.append(result)
        if len(results) >= num_results:
            break
    if not results:
        raise RuntimeError(
            "DuckDuckGo non ha restituito risultati (possibile blocco temporaneo)."
        )
    return results


def _bing_fetch_page(params, accept):
    request = Request(
        runtime.BING_SEARCH_URL + "?" + urlencode(params),
        headers={
            "Accept": accept,
            "Accept-Language": "it-IT,it;q=0.9,en;q=0.6",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0 Safari/537.36"
            ),
        },
    )
    try:
        with runtime.urlopen(request, timeout=20) as response:
            return response.read(2_000_000).decode("utf-8", "replace")
    except HTTPError as error:
        code = error.code
        error.close()
        raise RuntimeError(
            f"Bing ha rifiutato la richiesta (HTTP {code})."
        ) from None
    except URLError:
        raise RuntimeError(
            "Impossibile raggiungere Bing. Controlla la connessione."
        ) from None
    except (OSError, TimeoutError):
        raise RuntimeError("Timeout durante la ricerca con Bing.") from None


def _bing_search(query, num_results):
    """Query Bing, retrying with other parameters when it answers empty.

    From datacenter IPs Bing answers "Non sono disponibili risultati" to some
    requests and the same query on the next one, so a single attempt is not
    reliable. The same query is retried with the ``cc``/``count`` variant and
    finally with the RSS endpoint, which uses a different code path.
    """
    attempts = [
        ("html", dict({"q": query}, **variant))
        for variant in runtime.BING_SEARCH_VARIANTS
    ]
    attempts.append((
        "rss",
        {"q": query, "format": "rss", "mkt": "it-IT", "setlang": "it"},
    ))
    problems = []
    for index, (kind, params) in enumerate(attempts):
        if index:
            runtime.time.sleep(runtime.BING_RETRY_DELAY)
        try:
            if kind == "rss":
                page = runtime._bing_fetch_page(
                    params, "application/rss+xml, application/xml;q=0.9"
                )
                results = runtime._bing_rss_results(page, num_results)
            else:
                results = runtime._bing_html_results(
                    runtime._bing_fetch_page(params, "text/html"), num_results
                )
        except RuntimeError as error:
            problems.append(str(error))
            continue
        if results and runtime._results_match_query(results, query):
            return results
    if problems:
        raise RuntimeError(problems[-1])
    raise RuntimeError(
        "Bing non ha restituito risultati pertinenti (possibile blocco "
        "temporaneo)."
    )


def _yahoo_search(query, num_results):
    """Keyless fallback used when DuckDuckGo and Bing refuse the request.

    Yahoo answers datacenter clients with server-rendered results, so it keeps
    working when the other engines return an anti-bot page or no results.
    """
    request = Request(
        runtime.YAHOO_SEARCH_URL + "?" + urlencode({"p": query, "ei": "UTF-8"}),
        headers={
            "Accept": "text/html,application/xhtml+xml",
            "Accept-Language": "it-IT,it;q=0.9,en;q=0.6",
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0 Safari/537.36"
            ),
        },
    )
    try:
        with runtime.urlopen(request, timeout=20) as response:
            page = response.read(2_000_000).decode("utf-8", "replace")
    except HTTPError as error:
        code = error.code
        error.close()
        raise RuntimeError(
            f"Yahoo ha rifiutato la richiesta (HTTP {code})."
        ) from None
    except URLError:
        raise RuntimeError(
            "Impossibile raggiungere Yahoo. Controlla la connessione."
        ) from None
    except (OSError, TimeoutError):
        raise RuntimeError("Timeout durante la ricerca con Yahoo.") from None
    results = runtime._yahoo_results(page, num_results)
    if not results or not runtime._results_match_query(results, query):
        raise RuntimeError(
            "Yahoo non ha restituito risultati pertinenti "
            "(possibile blocco temporaneo)."
        )
    return results


def _wikipedia_search(query, num_results):
    """Last resort: encyclopedic entries, used when every search engine fails."""
    request = Request(
        runtime.WIKIPEDIA_SEARCH_URL
        + "?"
        + urlencode({
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": num_results,
            "format": "json",
            "utf8": 1,
        }),
        headers={
            "Accept": "application/json",
            "User-Agent": "NOKK-web-search",
        },
    )
    payload = runtime._search_http_json(request, "Wikipedia")
    items = (payload.get("query") or {}).get("search")
    if not isinstance(items, list):
        raise RuntimeError("Wikipedia ha restituito risultati non validi.")
    results = []
    for item in items[:num_results]:
        if not isinstance(item, dict):
            continue
        title = item.get("title")
        if not isinstance(title, str) or not title.strip():
            continue
        snippet = html.unescape(re.sub(r"<[^>]+>", "", item.get("snippet") or ""))
        result = runtime._normalize_search_result(
            title,
            runtime.WIKIPEDIA_BASE_URL + quote(title.strip().replace(" ", "_")),
            snippet,
        )
        if result:
            results.append(result)
    if not results:
        raise RuntimeError("Wikipedia non ha restituito risultati.")
    return results


def search_providers():
    providers = []
    if runtime.EXA_API_KEY:
        providers.append("exa")
    if runtime.TAVILY_API_KEY:
        providers.append("tavily")
    providers.append("duckduckgo")
    providers.append("yahoo")
    providers.append("bing")
    if runtime.SERPER_API_KEY:
        providers.append("serper")
    providers.append("wikipedia")
    return providers


def search_configured():
    """Web search always has the keyless DuckDuckGo fallback."""
    return True


def _search_cache_key(query, num_results):
    return (re.sub(r"\s+", " ", query.strip().lower()), num_results)


def _search_cache_get(key):
    now = runtime.time.time()
    with runtime.SEARCH_CACHE_LOCK:
        entry = runtime.SEARCH_CACHE.get(key)
        if not entry:
            return None
        expires, payload = entry
        if expires <= now:
            runtime.SEARCH_CACHE.pop(key, None)
            return None
        return {
            "query": payload["query"],
            "results": [dict(item) for item in payload["results"]],
            "provider": payload["provider"],
            "note": (
                payload["note"]
                + " Ricerca non ripetuta: risultato già ottenuto poco fa."
            ),
        }


def _search_cache_put(key, payload):
    now = runtime.time.time()
    with runtime.SEARCH_CACHE_LOCK:
        for stale in [
            name for name, (expires, _) in runtime.SEARCH_CACHE.items() if expires <= now
        ]:
            runtime.SEARCH_CACHE.pop(stale, None)
        while len(runtime.SEARCH_CACHE) >= runtime.MAX_SEARCH_CACHE_ENTRIES:
            runtime.SEARCH_CACHE.pop(next(iter(runtime.SEARCH_CACHE)))
        runtime.SEARCH_CACHE[key] = (
            now + runtime.SEARCH_CACHE_TTL_SECONDS,
            {
                "query": payload["query"],
                "results": [dict(item) for item in payload["results"]],
                "provider": payload["provider"],
                "note": payload["note"],
            },
        )


def web_search(query, num_results=None):
    if num_results is None:
        num_results = runtime.DEFAULT_SEARCH_RESULTS
    if (
        not isinstance(query, str)
        or not query.strip()
        or len(query) > runtime.MAX_SEARCH_QUERY_LENGTH
    ):
        raise ValueError(
            f"La ricerca deve avere da 1 a {runtime.MAX_SEARCH_QUERY_LENGTH} caratteri."
        )
    if (
        not isinstance(num_results, int)
        or isinstance(num_results, bool)
        or not 1 <= num_results <= runtime.MAX_SEARCH_RESULTS
    ):
        raise ValueError(f"Chiedi da 1 a {runtime.MAX_SEARCH_RESULTS} risultati.")
    clean_query = query.strip()
    cache_key = runtime._search_cache_key(clean_query, num_results)
    cached = runtime._search_cache_get(cache_key)
    if cached is not None:
        return cached
    labels = {
        "exa": "Exa",
        "tavily": "Tavily",
        "duckduckgo": "DuckDuckGo",
        "bing": "Bing",
        "yahoo": "Yahoo",
        "serper": "Google/Serper",
        "wikipedia": "Wikipedia",
    }
    errors = []
    for provider in runtime.search_providers():
        try:
            if provider == "exa":
                results = runtime._exa_search(clean_query, num_results)
            elif provider == "tavily":
                results = runtime._tavily_search(clean_query, num_results)
            elif provider == "serper":
                results = runtime._serper_search(clean_query, num_results)
            elif provider == "bing":
                results = runtime._bing_search(clean_query, num_results)
            elif provider == "yahoo":
                results = runtime._yahoo_search(clean_query, num_results)
            elif provider == "wikipedia":
                results = runtime._wikipedia_search(clean_query, num_results)
            else:
                results = runtime._duckduckgo_search(clean_query, num_results)
        except RuntimeError as error:
            errors.append(f"{labels[provider]}: {error}")
            continue
        except Exception as error:  # one broken provider must not stop the chain
            errors.append(
                f"{labels[provider]}: errore imprevisto "
                f"({type(error).__name__})."
            )
            continue
        if results:
            note = f"Risultati web forniti da {labels[provider]}."
            if provider == "wikipedia":
                note = (
                    "Wikipedia è l'ultimo ripiego: sono voci enciclopediche, "
                    "non notizie aggiornate. Verifica i dati sensibili."
                )
            payload = {
                "query": clean_query,
                "results": results[:num_results],
                "provider": provider,
                "note": note,
            }
            runtime._search_cache_put(cache_key, payload)
            return payload
        errors.append(f"{labels[provider]}: nessun risultato.")
    raise RuntimeError(
        "Ricerca web non disponibile. " + " | ".join(errors)
        + ". Riprova tra poco oppure configura EXA_API_KEY o "
        "TAVILY_API_KEY per una ricerca più affidabile."
    )


def search_images(query, limit=None):
    if limit is None:
        limit = runtime.WORLD_MAX_IMAGES
    """Bitmap images from Wikimedia Commons, free and without a key."""
    text = " ".join(str(query or "").split())
    if len(text) < 2:
        raise ValueError("Scrivi cosa cercare nelle immagini.")
    if len(text) > 120:
        raise ValueError("La ricerca è troppo lunga.")
    payload = runtime._world_cached(("images", text.lower()), lambda: runtime._world_json(
        runtime.WORLD_IMAGES_URL,
        {
            "action": "query", "format": "json", "generator": "search",
            "gsrsearch": f"filetype:bitmap {text}", "gsrnamespace": 6,
            "gsrlimit": limit, "prop": "imageinfo", "iiprop": "url",
            "iiurlwidth": 800,
        },
    ))
    pages = {}
    if isinstance(payload, dict):
        pages = (payload.get("query") or {}).get("pages") or {}
    items = []
    for page in sorted(pages.values(), key=lambda item: item.get("index", 0)):
        info = (page.get("imageinfo") or [{}])[0]
        url = info.get("thumburl") or info.get("url")
        if not isinstance(url, str) or not url.startswith("https://"):
            continue
        title = re.sub(r"^File:", "", str(page.get("title") or "")).strip()
        caption = re.sub(
            r"\.(jpe?g|png|gif|webp|tiff?)$", "", title, flags=re.IGNORECASE
        ).replace("_", " ")
        items.append({
            "url": url,
            "link": str(info.get("descriptionurl") or url),
            "caption": caption[:120] or "Immagine",
        })
    if not items:
        raise RuntimeError(f"Nessuna immagine trovata per {text}.")
    return {
        "kind": "images",
        "title": f"Immagini: {text}",
        "subtitle": f"{len(items)} da Wikimedia Commons",
        "items": items,
    }
