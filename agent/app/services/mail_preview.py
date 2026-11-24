"""Read recipients and attachments directly from the preserved original mail."""
from app.operational_limits import DOCUMENT_IMPORT_BYTES
import re
import base64
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses
from html.parser import HTMLParser

from fastapi import HTTPException

from ..config import RAW_DIR

PREVIEW_TYPES = {"application/pdf", "image/png", "image/jpeg", "image/gif", "image/webp", "text/plain"}


def original_message(source):
    if source.status == "discarded":
        raise HTTPException(410, "Mail écarté : contenu purgé")
    if source.source_type != "email" or not re.fullmatch(r"[a-fA-F0-9]{64}", source.sha256 or ""):
        return None
    path = RAW_DIR / f"{source.sha256}.eml"
    if not path.is_file() or not path.resolve().is_relative_to(RAW_DIR.resolve()):
        return None
    if path.stat().st_size > DOCUMENT_IMPORT_BYTES:
        raise HTTPException(413, "Mail trop volumineux")
    return BytesParser(policy=policy.default).parsebytes(path.read_bytes())


class _MailPlainText(HTMLParser):
    _hidden_tags = {"head", "script", "style", "template"}
    _blocks = {"blockquote", "div", "li", "p", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = []

    def handle_starttag(self, tag, attrs):
        if tag in self._hidden_tags:
            self.hidden.append(tag)
        elif not self.hidden and tag in self._blocks | {"br", "hr"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if self.hidden and tag == self.hidden[-1]:
            self.hidden.pop()
        elif not self.hidden and tag in self._blocks:
            self.parts.append("\n")
        elif not self.hidden and tag in {"td", "th"}:
            self.parts.append("\t")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def reply_from_copy(message, recipients, body):
    sender = [address for _, address in getaddresses(message.get_all("From", [])) if address]
    reply_to = [address for _, address in getaddresses(message.get_all("Reply-To", []))
                if "@" in address and not re.search(r"[\r\n]", address)]
    # The compose panel pre-fills From. Respect a recipient the user has changed.
    if len(recipients) == len(sender) == 1 and recipients[0].casefold() == sender[0].casefold() and reply_to:
        recipients = reply_to

    part = message.get_body(preferencelist=("plain", "html"))
    original = ""
    if part is not None:
        try:
            original = part.get_content()
        except (LookupError, UnicodeError):
            original = (part.get_payload(decode=True) or b"").decode("utf-8", errors="replace")
        if part.get_content_type() == "text/html":
            parser = _MailPlainText()
            parser.feed(original)
            parser.close()
            original = "".join(parser.parts)

    original = original.strip()
    if len(original) > 500_000:
        original = original[:500_000] + "\n[… citation tronquée]"
    header = "\n".join(f"{label} : {message[name]}" for name, label in
                       (("From", "De"), ("Date", "Date"), ("Subject", "Objet")) if message[name])
    quoted = "\n".join(f"> {line}" if line else ">" for line in original.splitlines())
    return {"to": recipients, "body": f"{body}\n\n--- Message d’origine ---\n{header}\n\n{quoted}"}


def attachment_parts(message):
    return [part for part in message.walk() if not part.is_multipart()
            and (part.get_content_disposition() == "attachment" or part.get_filename())]


def mail_preview(source):
    message = original_message(source)
    if message is None:
        return {}
    body = message.get_body(preferencelist=('html',))
    html = None
    if body is not None:
        try:
            html = body.get_content()
        except (LookupError, UnicodeError):
            html = (body.get_payload(decode=True) or b'').decode('utf-8', errors='replace')
    inline_images, total = {}, 0
    for part in message.walk():
        cid = str(part.get('Content-ID', '')).strip().strip('<>')
        if not cid or part.get_content_type() not in {'image/png', 'image/jpeg', 'image/gif', 'image/webp'}:
            continue
        content = part.get_payload(decode=True) or b''
        if len(content) > 2 * 1024**2 or total + len(content) > 8 * 1024**2:
            continue
        total += len(content)
        inline_images[cid] = 'data:' + part.get_content_type() + ';base64,' + base64.b64encode(content).decode('ascii')
    return {
        'body_html': html,
        'inline_images': inline_images,
        "sender": str(message.get("From", "")),
        "recipients": {name.lower(): [f"{label} <{address}>" if label else address
                                       for label, address in getaddresses(message.get_all(name, [])) if address]
                       for name in ("To", "Cc")},
        "attachments": [{"index": index, "filename": part.get_filename() or "Pièce jointe",
                         "mime": part.get_content_type(), "previewable": part.get_content_type() in PREVIEW_TYPES}
                        for index, part in enumerate(attachment_parts(message))],
    }
