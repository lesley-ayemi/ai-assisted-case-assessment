"""One judgment at a time from The National Archives' Find Case Law.

The Open Justice Licence lets us fetch and quote a judgment, but not run "computational
analysis", which includes bulk search and building AI products on judgments. So a solicitor
chooses each judgment; this module only fetches that one and checks their quote is in it.
Never index judgments here or pass their text to the model without a separate licence:
https://caselaw.nationalarchives.gov.uk/when-you-need-permission
"""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date
from urllib.parse import urljoin, urlsplit

import httpx

from app.config import settings
from app.services.extraction import _norm

PUBLIC_URL = "https://caselaw.nationalarchives.gov.uk"
AKN = "{http://docs.oasis-open.org/legaldocml/ns/akn/3.0}"
UK = "{https://caselaw.nationalarchives.gov.uk/akn}"

MAX_BYTES = 15 * 1024 * 1024
MAX_REDIRECTS = 3
TIMEOUT_SECONDS = 15

# Text either side of these elements is separated by a space; inline ones run on.
BLOCKS = {"p", "num", "heading", "subheading", "content", "block", "td", "th", "li", "br", "tr"}
SKIP = {"meta", "authorialNote"}  # footnotes sit mid-sentence in the XML but not on the page


class InvalidReference(ValueError):
    """Not a link or citation that points at one judgment."""


class JudgmentNotFound(LookupError):
    pass


class CaselawUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Judgment:
    uri: str
    title: str
    citation: str
    court: str
    decided: date | None
    text: str  # normalised, for matching quotes
    paragraphs: tuple[tuple[str, str, str], ...]  # (element id, number, normalised text)

    @property
    def url(self) -> str:
        return f"{PUBLIC_URL}/{self.uri}"

    def find(self, quote: str) -> tuple[str, str] | None:
        """(element id, paragraph number) of the quote, blank if it spans paragraphs. None if absent."""
        wanted = _norm(quote)
        for eid, number, text in self.paragraphs:
            if wanted in text:
                return eid, number
        return ("", "") if wanted in self.text else None


def parse_reference(source: str) -> str:
    """The document path for a Find Case Law link or a neutral citation such as [2013] EWHC 111 (QB)."""
    source = source.strip()
    if m := re.fullmatch(r"\[(\d{4})\]\s+(UKSC|UKPC)\s+(\d+)", source, re.IGNORECASE):
        return f"{m[2]}/{m[1]}/{m[3]}".lower()
    if m := re.fullmatch(r"\[(\d{4})\]\s+EWCA\s+(Civ|Crim)\s+(\d+)", source, re.IGNORECASE):
        return f"ewca/{m[2]}/{m[1]}/{m[3]}".lower()
    if m := re.fullmatch(r"\[(\d{4})\]\s+EWHC\s+(\d+)\s+\((\w+)\)", source, re.IGNORECASE):
        return f"ewhc/{m[3]}/{m[1]}/{m[2]}".lower()

    if "://" not in source:
        source = f"https://{source}"
    try:
        parts = urlsplit(source)
        host = parts.hostname
    except ValueError as e:
        raise InvalidReference from e
    if parts.scheme not in ("http", "https") or host != urlsplit(PUBLIC_URL).hostname:
        raise InvalidReference
    path = re.sub(r"/data\.(xml|pdf|html)$", "", parts.path).strip("/")
    is_judgment = re.fullmatch(r"[a-z]+(/[a-z]+)?/\d{4}/\d+|d-[a-z0-9-]+|tna\.[a-z0-9]+", path)
    if not is_judgment:
        raise InvalidReference
    return path


def _download(uri: str) -> bytes:
    base = settings.caselaw_url.rstrip("/")
    url = f"{base}/{uri}/data.xml"
    headers = {"User-Agent": "judgment-quote-check/0.1"}
    try:
        with httpx.Client(timeout=TIMEOUT_SECONDS, headers=headers) as client:
            for _ in range(MAX_REDIRECTS + 1):
                with client.stream("GET", url) as r:
                    if r.is_redirect:
                        url = urljoin(url, r.headers.get("location", ""))
                        if not url.startswith(f"{base}/"):  # never follow a link off the site
                            raise CaselawUnavailable("Unexpected redirect")
                        continue
                    if r.status_code in (404, 410):
                        raise JudgmentNotFound(uri)
                    if r.status_code != 200:
                        raise CaselawUnavailable(f"Find Case Law answered {r.status_code}")
                    body = bytearray()
                    for chunk in r.iter_bytes():
                        body += chunk
                        if len(body) > MAX_BYTES:
                            raise CaselawUnavailable("Judgment too large")
                    return bytes(body)
    except httpx.HTTPError as e:
        raise CaselawUnavailable("Find Case Law could not be reached") from e
    raise CaselawUnavailable("Too many redirects")


def _text(el: ET.Element) -> str:
    out: list[str] = []

    def walk(node: ET.Element) -> None:
        tag = node.tag.rsplit("}", 1)[-1]
        if tag not in SKIP:
            edge = " " if tag in BLOCKS else ""
            out.append(edge + (node.text or ""))
            for child in node:
                walk(child)
            out.append(edge)
        out.append(node.tail or "")

    walk(el)
    return "".join(out)


def parse_judgment(uri: str, xml: bytes) -> Judgment:
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise CaselawUnavailable("The judgment could not be read") from e
    judgment = root.find(f"{AKN}judgment")
    work = root.find(f".//{AKN}FRBRWork")
    if judgment is None or work is None:
        raise InvalidReference  # a press summary or another kind of document

    def value(tag: str, attr: str) -> str:
        el = work.find(f"{AKN}{tag}")
        return (el.get(attr) or "").strip() if el is not None else ""

    author = value("FRBRauthor", "href").lstrip("#")
    court = next((o.get("showAs") or "" for o in root.iter(f"{AKN}TLCOrganization")
                  if o.get("eId") == author), "")
    try:
        decided = date.fromisoformat(value("FRBRdate", "date"))
    except ValueError:
        decided = None
    paragraphs = []
    for p in judgment.iter(f"{AKN}paragraph"):
        eid = p.get("eId") or ""
        if re.fullmatch(r"para_[\w.-]+", eid):
            number = " ".join((p.findtext(f"{AKN}num") or "").split()).rstrip(".")
            paragraphs.append((eid, number, _norm(_text(p))))
    return Judgment(
        uri=uri,
        title=value("FRBRname", "value") or "Untitled judgment",
        citation=" ".join((root.findtext(f".//{UK}cite") or "").split()),
        court=court,
        decided=decided,
        text=_norm(_text(judgment)),
        paragraphs=tuple(paragraphs),
    )


def fetch_judgment(uri: str) -> Judgment:
    return parse_judgment(uri, _download(uri))
