"""Structural chunking, content hashes and version diffs for knowledge documents (Implements F-46, F-47).

Documents are split along their own structure (headings, then paragraphs) instead of fixed character windows,
so an edit in one section changes only that section's chunk. Every chunk carries a hash of its normalised text:
changes that only touch whitespace or Markdown formatting keep the same hash. `align` compares two versions
chunk by chunk and reports which chunks are unchanged, modified, deleted or added. Pure Python, no AWS calls.
"""
import difflib
import hashlib
import re
import unicodedata

MAX_CHARS = 1600        # a section longer than this is split at paragraph boundaries
MIN_CHARS = 120         # a tiny leading section (a title, a version line) is merged into the next one
SIMILAR_RATIO = 0.6     # two unmatched chunks at least this similar count as the same chunk, modified

_HEADING = re.compile(r"^(#{1,6}\s+\S.*|\d+(\.\d+)*\.?\s+[A-Z][^.!?]{0,80})$")
_LABEL = re.compile(r"^[A-Z][A-Za-z0-9/&() .'-]{1,40}:\s+\S")   # "Hiring: ...", "SOC 2 Type II: ..." starts a paragraph


def normalize(text: str) -> str:
    """Text without formatting noise: Unicode-normalised, no Markdown markers or bullets, single spaces."""
    t = unicodedata.normalize("NFKC", text or "")
    t = re.sub(r"(?m)^\s*(#{1,6}|[-*+•]|>)\s+", "", t)
    t = re.sub(r"[*_`]+", "", t)
    return re.sub(r"\s+", " ", t).strip()


def content_hash(text: str) -> str:
    return hashlib.sha256(normalize(text).encode("utf-8")).hexdigest()[:32]


def is_heading(line: str) -> bool:
    s = line.strip()
    return bool(s) and len(s) <= 90 and bool(_HEADING.match(s))


def paragraphs(text: str) -> list:
    """Split text into (kind, text) blocks: kind is 'h' for headings, 'p' for paragraphs.
    Blank lines, headings and 'Label: value' lines start a new block; wrapped lines (PDF) are joined."""
    blocks, cur = [], []

    def flush():
        if cur:
            blocks.append(("p", " ".join(x.strip() for x in cur)))
            cur.clear()

    for raw in (text or "").replace("\r", "").split("\n"):
        line = raw.rstrip()
        if not line.strip():
            flush()
        elif is_heading(line):
            flush()
            blocks.append(("h", line.strip().lstrip("#").strip()))
        elif _LABEL.match(line.strip()):
            flush()
            cur.append(line)
        else:
            cur.append(line)
    flush()
    return blocks


def build_chunks(text: str, max_chars=MAX_CHARS, min_chars=MIN_CHARS) -> list:
    """Chunks along the document structure. Each chunk: {idx, section, text, hash}."""
    sections, title, body = [], "", []
    for kind, t in paragraphs(text):
        if kind == "h":
            if title or body:
                sections.append((title, body))
            title, body = t, []
        else:
            body.append(t)
    if title or body:
        sections.append((title, body))

    # "Label: value" paragraphs without headings (plain text policies): one section per labelled paragraph
    if len(sections) == 1 and not sections[0][0] and len(sections[0][1]) > 1:
        sections = [(p.split(":", 1)[0].strip() if _LABEL.match(p) else "", [p]) for p in sections[0][1]]

    # a short block without a heading (document title, version line) is kept as context for the next section
    merged, prefix = [], []
    for i, (title, body) in enumerate(sections):
        size = len(title) + sum(len(p) for p in body)
        if not title and size < min_chars and i < len(sections) - 1:
            prefix += body
            continue
        merged.append((title, prefix + body if not title else body, [] if not title else prefix))
        prefix = []

    chunks = []
    for title, body, lead in merged:
        body = [piece for p in body for piece in split_long(p, max_chars)]
        groups, cur, size = [], [], len(title)
        for p in body:
            if cur and size + len(p) > max_chars:
                groups.append(cur)
                cur, size = [], len(title)
            cur.append(p)
            size += len(p) + 1
        groups.append(cur)
        for n, g in enumerate(groups):
            show_title = title and not (g and g[0].startswith(title + ":"))  # "Label: text" already names itself
            txt = "\n".join((lead if n == 0 else []) + ([title] if show_title else []) + g).strip()
            if txt:
                chunks.append({"idx": len(chunks), "section": title, "text": txt, "hash": content_hash(txt)})
    return chunks


def split_long(paragraph: str, max_chars: int) -> list:
    """A paragraph longer than max_chars is cut at sentence ends (or hard, if it has none)."""
    if len(paragraph) <= max_chars:
        return [paragraph]
    out, cur = [], ""
    for sentence in re.split(r"(?<=[.!?])\s+", paragraph):
        while len(sentence) > max_chars:
            if cur:
                out.append(cur)
                cur = ""
            out.append(sentence[:max_chars])
            sentence = sentence[max_chars:]
        if cur and len(cur) + len(sentence) + 1 > max_chars:
            out.append(cur)
            cur = ""
        cur = f"{cur} {sentence}".strip()
    if cur:
        out.append(cur)
    return out


def align(old: list, new: list) -> dict:
    """Compare two versions. old/new: lists of {idx, hash, section, text, ...} in document order.
    Returns pairs (old_chunk, new_chunk) for unchanged and modified chunks, lists for deleted and added ones,
    and the share of chunks that changed (0..1)."""
    old_left, new_left = list(old), list(new)
    unchanged, modified = [], []

    by_hash = {}
    for o in old_left:
        by_hash.setdefault(o.get("hash"), []).append(o)
    for n in list(new_left):  # 1. identical content (after normalisation)
        bucket = by_hash.get(n.get("hash"))
        if n.get("hash") and bucket:
            o = bucket.pop(0)
            unchanged.append((o, n))
            old_left.remove(o)
            new_left.remove(n)

    for n in list(new_left):  # 2. same section heading, different content
        key = normalize(n.get("section", "")).lower()
        if not key:
            continue
        match = next((o for o in old_left if normalize(o.get("section", "")).lower() == key), None)
        if match:
            modified.append((match, n))
            old_left.remove(match)
            new_left.remove(n)

    scored = sorted(((difflib.SequenceMatcher(None, normalize(o["text"]), normalize(n["text"])).ratio(), i, j)
                     for i, o in enumerate(old_left) for j, n in enumerate(new_left)), reverse=True)
    used_o, used_n = set(), set()
    for ratio, i, j in scored:  # 3. similar text (edited paragraph without a heading)
        if ratio < SIMILAR_RATIO:
            break
        if i in used_o or j in used_n:
            continue
        used_o.add(i)
        used_n.add(j)
        modified.append((old_left[i], new_left[j]))
    deleted = [o for i, o in enumerate(old_left) if i not in used_o]
    added = [n for j, n in enumerate(new_left) if j not in used_n]

    total = max(len(old), len(new), 1)
    return {"unchanged": unchanged, "modified": modified, "deleted": deleted, "added": added,
            "changed_ratio": round((len(modified) + len(deleted) + len(added)) / total, 3)}
