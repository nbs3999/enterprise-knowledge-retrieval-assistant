"""Corpus loading and structure-aware chunking.

Manuals and release notes (.md) are split on headings so each chunk is one procedure or section.
Tickets (.jsonl) are one chunk per ticket (summary + resolution).
Every chunk carries metadata from data/manifest.json (status, access_tier, revision).
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
HEADING_RE = re.compile(r"^(#{2,3})\s+(.*)$")


@dataclass
class Chunk:
    chunk_id: str
    source: str          # path relative to data/, e.g. "manuals/x200-server-manual-rev2.1.md"
    text: str
    heading: str
    meta: dict = field(default_factory=dict)  # status, access_tier, revision, date, type, product


def load_manifest(data_dir: Path = DATA_DIR) -> dict:
    """Return {relative_path: manifest_entry} for all documents."""
    with open(data_dir / "manifest.json", encoding="utf-8") as f:
        docs = json.load(f)["documents"]
    return {d["path"]: d for d in docs}


def chunk_markdown(text: str, source: str, meta: dict) -> list[Chunk]:
    """Split a markdown document on '##' / '###' headings. Text before the first heading is kept as a chunk."""
    chunks, current_heading, buf = [], "(intro)", []

    def flush():
        body = "\n".join(buf).strip()
        if body:
            idx = len(chunks)
            chunks.append(Chunk(f"{source}#{idx}", source, f"{current_heading}\n{body}", current_heading, meta))

    for line in text.splitlines():
        m = HEADING_RE.match(line)
        if m:
            flush()
            current_heading, buf = m.group(2).strip(), []
        else:
            buf.append(line)
    flush()
    return chunks


def chunk_faq(text: str, source: str, meta: dict) -> list[Chunk]:
    """One chunk per '**Q:' question/answer pair (plus any trailing text up to the next question)."""
    parts = re.split(r"(?m)^(?=\*\*Q:)", text)
    chunks = []
    for part in parts:
        part = part.strip()
        if not part.startswith("**Q:"):
            continue  # document title / preamble
        question = part.splitlines()[0].replace("**", "").strip()
        chunks.append(Chunk(f"{source}#{len(chunks)}", source, part, question, meta))
    return chunks


def chunk_tickets(text: str, source: str, meta: dict) -> list[Chunk]:
    """One chunk per ticket line: summary plus resolution."""
    chunks = []
    for line in text.splitlines():
        if not line.strip():
            continue
        t = json.loads(line)
        body = f"Ticket {t['ticket_id']} ({t['product']}, {t['date']})\nProblem: {t['summary']}\nResolution: {t['resolution']}"
        chunks.append(Chunk(f"{source}#{t['ticket_id']}", source, body, t["ticket_id"], meta))
    return chunks


def load_corpus(data_dir: Path = DATA_DIR) -> list[Chunk]:
    """Load every document in the manifest and return all chunks."""
    chunks = []
    for path, meta in load_manifest(data_dir).items():
        text = (data_dir / path).read_text(encoding="utf-8")
        if path.endswith(".jsonl"):
            chunks.extend(chunk_tickets(text, path, meta))
        elif meta.get("type") == "faq":
            chunks.extend(chunk_faq(text, path, meta))
        else:
            chunks.extend(chunk_markdown(text, path, meta))
    return chunks


if __name__ == "__main__":
    import collections
    corpus = load_corpus()
    per_source = collections.Counter(c.source for c in corpus)
    for src, n in per_source.items():
        print(f"{n:3d} chunks  {src}")
    print(f"total: {len(corpus)} chunks")
