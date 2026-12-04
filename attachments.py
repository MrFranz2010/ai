"""Estrazione testo dagli allegati e messaggi utente per i provider."""

import io
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PyPdfError

MAX_ATTACHMENT_TEXT_LENGTH = 150_000
MAX_PDF_PAGES = 100
MAX_PDF_TEXT_LENGTH = MAX_ATTACHMENT_TEXT_LENGTH
IMAGE_PROVIDERS = {"openai", "openrouter", "mistral", "ollama", "xai", "custom"}

def extract_document_text(filename, content):
    extension = Path(filename).suffix.lower()
    if extension == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as document:
                info = document.getinfo("word/document.xml")
                if info.file_size > MAX_ATTACHMENT_TEXT_LENGTH * 4:
                    raise ValueError("Il documento DOCX contiene troppo testo.")
                root = ET.fromstring(document.read(info))
        except (
            KeyError,
            OSError,
            ET.ParseError,
            NotImplementedError,
            RuntimeError,
            zipfile.BadZipFile,
        ) as error:
            raise ValueError("Il documento DOCX non è valido o non è leggibile.") from error
        namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paragraphs = [
            "".join(node.text or "" for node in paragraph.iter(f"{namespace}t"))
            for paragraph in root.iter(f"{namespace}p")
        ]
        extracted = "\n".join(paragraph for paragraph in paragraphs if paragraph)
    elif extension == ".pdf":
        try:
            reader = PdfReader(io.BytesIO(content), strict=False)
            if reader.is_encrypted:
                raise ValueError("Il PDF è protetto da password e non può essere letto.")
            if len(reader.pages) > MAX_PDF_PAGES:
                raise ValueError(f"Il PDF supera il limite di {MAX_PDF_PAGES} pagine.")
            extracted = "\n\n".join(
                page.extract_text() or "" for page in reader.pages
            )
        except ValueError:
            raise
        except (PyPdfError, OSError, EOFError, KeyError, IndexError) as error:
            raise ValueError("Il PDF non è valido o non è leggibile.") from error
        if len(extracted) > MAX_PDF_TEXT_LENGTH:
            extracted = extracted[:MAX_PDF_TEXT_LENGTH]
    else:
        raise ValueError("Formato documento non supportato.")
    if not extracted.strip():
        raise ValueError(
            "Non è stato possibile estrarre testo. I PDF scansionati richiedono OCR."
        )
    return extracted


def image_matches_mime_type(content, mime_type):
    signatures = {
        "image/png": content.startswith(b"\x89PNG\r\n\x1a\n"),
        "image/jpeg": content.startswith(b"\xff\xd8\xff"),
        "image/gif": content.startswith((b"GIF87a", b"GIF89a")),
        "image/webp": (
            len(content) >= 12
            and content.startswith(b"RIFF")
            and content[8:12] == b"WEBP"
        ),
    }
    return signatures.get(mime_type, False)


def _message_attachment_text(message):
    sections = [message["content"]] if message["content"] else []
    for attachment in message.get("attachments", []):
        if attachment["kind"] == "text":
            sections.append(
                f'[Contenuto del file "{attachment["name"]}"]\n'
                f'{attachment["content"]}\n'
                "[Fine del file]"
            )
    return "\n\n".join(sections)


def _provider_user_message(provider, message):
    attachments = message.get("attachments", [])
    text = _message_attachment_text(message)
    images = [item for item in attachments if item["kind"] == "image"]
    if provider in IMAGE_PROVIDERS and attachments:
        if not images:
            return {"role": "user", "content": text}
        content = [{"type": "text", "text": text or "Esamina le immagini allegate."}]
        content.extend({
            "type": "image_url",
            "image_url": {
                "url": f'data:{image["mime_type"]};base64,{image["data"]}',
            },
        } for image in images)
        return {"role": "user", "content": content}
    if provider == "anthropic" and attachments:
        content = [{"type": "text", "text": text or "Esamina le immagini allegate."}]
        content.extend({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": image["mime_type"],
                "data": image["data"],
            },
        } for image in images)
        return {"role": "user", "content": content}
    if provider == "google" and attachments:
        parts = [{"text": text or "Esamina le immagini allegate."}]
        parts.extend({
            "inlineData": {
                "mimeType": image["mime_type"],
                "data": image["data"],
            },
        } for image in images)
        return {"role": "user", "parts": parts}
    return {"role": "user", "content": text}
