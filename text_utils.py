"""Text cleaning and sentence-aware chunking."""
import re

_END = ".!?:;,।…"
_SENT_SPLIT = re.compile(r"(?<=[.!?।…][\"'”’)])\s+|(?<=[.!?।…])\s+")


def clean_text(raw: str, linebreak_is_sentence_end: bool = True) -> str:
    lines = [ln.strip() for ln in raw.replace("\r", "").split("\n")]
    lines = [ln for ln in lines if ln]
    if linebreak_is_sentence_end:
        lines = [ln if ln[-1] in _END else ln + "." for ln in lines]
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def split_sentences(text: str):
    return [s for s in _SENT_SPLIT.split(text) if s]


def chunk_text(text: str, first_words: int = 40, max_words: int = 120):
    """Pack whole sentences into chunks. First chunk is small for fast start."""
    chunks, cur, count, limit = [], [], 0, first_words

    def flush():
        nonlocal cur, count, limit
        if cur:
            chunks.append(" ".join(cur))
            cur, count, limit = [], 0, max_words

    for sentence in split_sentences(text):
        words = sentence.split()
        n = len(words)
        if n > max_words:                       # very long sentence: cut by words
            flush()
            for i in range(0, n, max_words):
                chunks.append(" ".join(words[i:i + max_words]))
            limit = max_words
            continue
        if cur and count + n > limit:
            flush()
        cur.append(sentence)
        count += n
    flush()
    return chunks
