"""Smart Indonesian liturgical text cleaner and slide splitter.

Avoids awkward mid-phrase breaks, dangling conjunctions/prepositions,
broken copy-paste hyphens, and single-word orphans.
"""

import re
from typing import List

DANGLING_WORDS = {
    "yang", "dan", "atau", "tetapi", "tapi", "namun", "melainkan", "serta",
    "di", "ke", "dari", "pada", "dalam", "untuk", "bagi", "dengan", "oleh",
    "sebab", "karena", "bahwa", "agar", "supaya", "jika", "jikalau", "kalau",
    "bila", "apabila", "ketika", "saat", "waktu", "seperti", "sebagai",
    "akan", "telah", "sudah", "sedang", "masih", "belum", "tidak", "tak",
    "bukan", "jangan", "para", "sang", "si", "seorang", "suatu", "segala",
    "seluruh", "semua", "setiap", "tiap", "antara", "kepada", "terhadap",
    "tentang", "melalui", "demi", "hingga", "sampai", "sambil", "seraya",
    "tanpa", "pun", "maka", "lalu", "kemudian", "adalah", "ialah", "yaitu",
    "yakni", "menjadi", "harus", "dapat", "bisa", "hendak", "mau", "ingin",
    "dalam", "atas", "bawah", "depan", "belakang", "sekitar", "selama",
    "sebelum", "sesudah", "setelah", "sangat", "amat", "paling", "lebih",
    "kurang", "hanya", "cuma", "bahkan", "juga", "pula", "pernah",
    "l", "u", "i",
}

BROKEN_PREFIXES = {
    "di", "ke", "se", "me", "mem", "men", "meng", "meny",
    "ber", "ter", "per", "pe", "pem", "pen", "peng", "peny",
    "memper", "diper", "berke", "kebe", "ke", "me",
}

BROKEN_SUFFIXES = {
    "an", "kan", "kanlah", "i", "nya", "lah", "kah",
}


def _looks_like_reduplication(left: str, right: str) -> bool:
    l_low = left.lower()
    r_low = right.lower()
    if l_low == r_low:
        return True
    if len(l_low) >= 3 and len(r_low) >= 3:
        if l_low in r_low or r_low in l_low:
            return True
        if l_low[:3] == r_low[:3]:
            return True
        if l_low[-3:] == r_low[-3:] and len(l_low) >= 4 and len(r_low) >= 4:
            return True
    return False


def clean_liturgical_text(text: str) -> str:
    """Clean soft hyphens, copy-paste line-break hyphens, OCR typos, and extra spaces."""
    if not text:
        return ""

    # Remove soft hyphens and zero-width characters
    text = text.replace("\u00ad", "").replace("\u200b", "").replace("\ufeff", "")
    # Normalize curly quotes and dashes slightly while keeping clean punctuation
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # Fix broken copy-paste hyphens inside words (e.g. "memper-hatikan", "Ke-setiaan", "kebahagia-an")
    def _fix_hyphen(match: re.Match) -> str:
        left, right = match.group(1), match.group(2)
        # Keep capitalized enclitics / proper reduplications like "-Nya", "-Mu", "-Ku", "Saudara-Saudara"
        if right[0].isupper():
            return f"{left}-{right}"
        if _looks_like_reduplication(left, right):
            return f"{left}-{right}"
        if left.lower() in BROKEN_PREFIXES or right.lower() in BROKEN_SUFFIXES:
            return f"{left}{right}"
        # Keep legitimate compound words otherwise
        return f"{left}-{right}"

    text = re.sub(r"\b([A-Za-z]+)-([A-Za-z]+)\b", _fix_hyphen, text)

    # Fix common OCR typo in Indonesian liturgical Word files: "la " -> "Ia ", "lapun" -> "Ia pun"
    text = re.sub(r"(?<=[\s\"'(])la(?=\s)", "Ia", text)
    text = re.sub(r"^la(?=\s)", "Ia", text)
    text = re.sub(r"\blapun\b", "Ia pun", text)

    # Collapse multiple spaces (preserve newlines)
    lines = []
    for line in text.split("\n"):
        cleaned = re.sub(r"[ \t]+", " ", line).strip()
        if cleaned:
            lines.append(cleaned)
    return "\n".join(lines)


def _ends_with_dangling(fragment: str) -> bool:
    """Return True if fragment ends with a word/quote that should not dangle at slide end."""
    stripped = fragment.rstrip()
    if not stripped:
        return True
    if stripped[-1] in {'"', "'", "“", "‘", "(", "["}:
        return True

    words = stripped.split()
    if not words:
        return True

    last_raw = words[-1]
    # If the last token starts with an opening quote (e.g. '"Hai' or "'Lihat,"),
    # avoid splitting right after the opening of a quote
    if last_raw[0] in {'"', "'", "“", "‘"} and last_raw[-1] not in {'.', '?', '!', '"', "'", "”", "’"}:
        return True

    # If the previous token started an opening quote and we only have 1-2 words of the quote
    if len(words) >= 2 and words[-2][0] in {'"', "'", "“", "‘"} and stripped[-1] not in {'.', '?', '!', '"', "'", "”", "’"}:
        return True

    # If ends with sentence punctuation, it's NOT dangling
    if stripped[-1] in {'.', '?', '!', ';', ':', '”', '’', '"'}:
        return False

    last_word = re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9]+$", "", last_raw).lower()
    if last_word in DANGLING_WORDS:
        return True

    return False


def _find_best_split(text: str, max_chars: int, min_chars: int) -> int:
    """Find the most natural index to split text <= max_chars (with slight flex for sentence end)."""
    n = len(text)
    if n <= max_chars:
        return n

    # Allow slight overflow (+14%) if a sentence ends right there
    sentence_flex = min(n, int(max_chars * 1.14))

    # Tier 1: Sentence end (., ?, ! optionally followed by closing quote)
    sentence_matches = list(re.finditer(r'[.?!]["”’\']?(?=\s|$)', text[:sentence_flex]))
    valid_sent = [m.end() for m in sentence_matches if m.end() >= min_chars]
    if valid_sent:
        # Prefer the latest sentence end <= max_chars; otherwise the earliest in flex zone
        under = [pos for pos in valid_sent if pos <= max_chars]
        return under[-1] if under else valid_sent[0]

    # Tier 2: Semicolon or colon
    clause_matches = list(re.finditer(r'[;:](?=\s)', text[:max_chars]))
    valid_clause = [m.end() for m in clause_matches if m.end() >= min_chars]
    if valid_clause:
        return valid_clause[-1]

    # Tier 3: Comma (avoid splitting right inside a very short opening quote like 'Hai Sion,)
    comma_matches = list(re.finditer(r',(?=\s)', text[:max_chars]))
    valid_commas = []
    for m in comma_matches:
        pos = m.end()
        if pos < min_chars:
            continue
        candidate = text[:pos]
        # Check if an unclosed opening quote appeared within the last 30 chars
        tail = candidate[-32:]
        open_q = max(tail.rfind('"'), tail.rfind("'"), tail.rfind("“"), tail.rfind("‘"))
        if open_q != -1:
            # Prefer splitting right before the opening quote instead
            quote_abs = pos - len(tail) + open_q
            if quote_abs >= min_chars * 0.7:
                valid_commas.append(quote_abs)
                continue
        valid_commas.append(pos)
    if valid_commas:
        return valid_commas[-1]

    # Tier 4: Word boundary that avoids dangling words and opening quotes
    spaces = [m.start() for m in re.finditer(r"\s+", text[:max_chars])]
    for pos in reversed(spaces):
        if pos < min_chars * 0.65:
            break
        if not _ends_with_dangling(text[:pos]):
            return pos

    # Fallback: latest space <= max_chars
    if spaces:
        return spaces[-1]
    return max_chars


def split_text_smart(
    text: str,
    max_chars: int = 230,
    min_chars: int = 90,
    first_slide_max: int | None = None,
) -> List[str]:
    """Split a long Indonesian liturgical text into natural, readable slide chunks."""
    cleaned = clean_liturgical_text(text)
    if not cleaned:
        return []

    # Join lines into paragraphs; keep explicit paragraph breaks if user had multiple paragraphs
    paragraphs = [p.strip() for p in cleaned.split("\n") if p.strip()]

    # Merge very short adjacent paragraphs if they fit comfortably? No, keep paragraph breaks
    # for prayers/warta, but split long paragraphs smartly.
    chunks: List[str] = []
    is_first = True

    for para in paragraphs:
        remaining = para
        while remaining:
            limit = first_slide_max if (is_first and first_slide_max) else max_chars
            min_len = min(min_chars, int(limit * 0.45))

            if len(remaining) <= limit:
                chunks.append(remaining.strip())
                is_first = False
                break

            split_idx = _find_best_split(remaining, limit, min_len)
            head = remaining[:split_idx].strip()
            tail = remaining[split_idx:].strip()

            # Orphan balancing: if tail is very short (< 50 chars) and doesn't start a new sentence nicely
            if tail and len(tail) < 55 and len(head) > min_len:
                combined = f"{head} {tail}"
                if len(combined) <= int(limit * 1.15):
                    chunks.append(combined)
                    is_first = False
                    break
                # Otherwise rebalance near the midpoint
                target = len(combined) // 2
                rebalance_idx = _find_best_split(combined, int(target * 1.15), int(target * 0.7))
                if 40 <= rebalance_idx < len(combined) - 35:
                    chunks.append(combined[:rebalance_idx].strip())
                    chunks.append(combined[rebalance_idx:].strip())
                    is_first = False
                    break

            chunks.append(head)
            remaining = tail
            is_first = False

    return [c for c in chunks if c]


def split_song_lyrics(lyrics: str, lines_per_slide: int = 2) -> List[str]:
    """Split song lyrics by stanza/lines cleanly for lower-third slides."""
    if not lyrics or not lyrics.strip():
        return []

    raw = lyrics.replace("\r\n", "\n").replace("\r", "\n").strip()
    # Split into stanzas separated by blank lines
    stanzas = re.split(r"\n\s*\n", raw)
    slides: List[str] = []

    for stanza in stanzas:
        lines = [ln.strip() for ln in stanza.split("\n") if ln.strip()]
        if not lines:
            continue
        if len(lines) <= lines_per_slide:
            slides.append("\n".join(lines))
        else:
            for i in range(0, len(lines), lines_per_slide):
                group = lines[i : i + lines_per_slide]
                slides.append("\n".join(group))

    return slides
