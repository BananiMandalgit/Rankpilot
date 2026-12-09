from dataclasses import dataclass, field
from typing import Literal

from bs4 import BeautifulSoup


EvidenceAvailability = Literal["present", "absent", "unavailable"]

_EVIDENCE_FIELDS = (
    "title",
    "meta_description",
    "h1",
    "headings",
    "images",
    "text",
    "document_structure",
)
_STRUCTURAL_TAGS = ("h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "dt", "dd", "blockquote")


def _unavailable_evidence() -> dict[str, EvidenceAvailability]:
    return {field_name: "unavailable" for field_name in _EVIDENCE_FIELDS}


@dataclass(slots=True)
class DocumentBlock:
    tag: str
    text: str


@dataclass(slots=True)
class PageData:
    url: str
    title: str = ""
    meta_description: str = ""
    h1_tags: list[str] = field(default_factory=list)
    h1_count: int = 0
    images: list[dict] = field(default_factory=list)
    image_count: int = 0
    images_missing_alt: int = 0
    text: str = ""
    word_count: int = 0
    raw_html: str = ""
    status_code: int = 0
    error: str = ""
    document_structure: list[DocumentBlock] = field(default_factory=list)
    evidence_availability: dict[str, EvidenceAvailability] = field(
        default_factory=_unavailable_evidence
    )


def parse_html(html: str) -> BeautifulSoup:
    return BeautifulSoup(html, 'html.parser')


def extract_seo_data(soup: BeautifulSoup, url: str, raw_html: str = "") -> PageData:
    """Pull title, meta description, H1s, images, and text from parsed HTML,
    and return it as a structured PageData object."""

    title = soup.title.string.strip() if soup.title and soup.title.string else ""

    meta_tag = soup.find("meta", attrs={"name": "description"})
    meta_description = meta_tag["content"].strip() if meta_tag and meta_tag.get("content") else ""

    h1_elements = soup.find_all("h1")
    h1_tags = [h1.get_text(" ", strip=True) for h1 in h1_elements]
    headings = soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])
    document_structure = [
        DocumentBlock(tag=tag.name, text=tag.get_text(" ", strip=True))
        for tag in soup.find_all(_STRUCTURAL_TAGS)
    ]

    images = [
        {"src": img.get("src", ""), "alt": img.get("alt", "")}
        for img in soup.find_all("img")
    ]
    images_missing_alt = sum(1 for img in images if not img["alt"])

    for tag in soup(["script", "style"]):
        tag.decompose()
    text = soup.get_text(separator=" ", strip=True)
    word_count = len(text.split())
    evidence_availability: dict[str, EvidenceAvailability] = {
        "title": "present" if soup.title is not None else "absent",
        "meta_description": "present" if meta_tag is not None else "absent",
        "h1": "present" if h1_elements else "absent",
        "headings": "present" if headings else "absent",
        "images": "present" if images else "absent",
        "text": "present" if text else "absent",
        "document_structure": "present" if document_structure else "absent",
    }

    return PageData(
        url=url,
        title=title,
        meta_description=meta_description,
        h1_tags=h1_tags,
        h1_count=len(h1_tags),
        images=images,
        image_count=len(images),
        images_missing_alt=images_missing_alt,
        text=text,
        word_count=word_count,
        raw_html=raw_html,
        document_structure=document_structure,
        evidence_availability=evidence_availability,
    )


def extract_page_data_from_html(
    html: str,
    url: str,
    status_code: int = 0,
) -> PageData:
    """Extract PageData from supplied HTML without making a network request."""
    page_data = extract_seo_data(parse_html(html), url, raw_html=html)
    page_data.status_code = status_code
    return page_data