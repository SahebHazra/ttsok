"""Text cleaning and sentence-aware chunking."""
import re

_END = ".!?:;,।…"
_SENT_SPLIT = re.compile(r"(?<=[.!?।…][\"'”’)])\s+|(?<=[.!?।…])\s+")


_FENCE = re.compile(
    r"^[ \t]*(`{3,}|~{3,})([^\n]*)\n"     # was [ \t]{0,3}
    r".*?"
    r"^[ \t]*\1[`~]*[ \t]*$",             # was [ \t]{0,3}
    re.MULTILINE | re.DOTALL)

_UNTERMINATED = re.compile(
    r"^[ \t]*(`{3,}|~{3,})([^\n]*)\n.*\Z",
    re.MULTILINE | re.DOTALL)

def code_block_replacer(match):
    info = (match.group(2) or "").strip()          # group 2 = info string, NOT group 1
    lang = info.split()[0].strip("{}.") if info else ""   # first word: python, c++, {python}...
    lang_str = f" {lang}" if lang else ""
    return f"\nYou can see the{lang_str} code below.\n"

def markdown_to_text(text: str) -> str:
    """Strip Markdown so TTS reads prose, not syntax."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")     # Windows line endings
    text = _FENCE.sub(code_block_replacer, text)
    text = _UNTERMINATED.sub(code_block_replacer, text)
    
    text = re.sub(r"^[ \t]{0,3}(?:(?:[-*_]\s*){3,}|={2,})[ \t]*$", "", text, flags=re.MULTILINE)   # hr / setext
    text = re.sub(r"^[ \t]{0,3}#{1,6}[ \t]*", "", text, flags=re.MULTILINE)   # headings   
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)                 # images -> alt text
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)                  # links -> label
    text = re.sub(r"\[([^\]]+)\]\[[^\]]*\]", r"\1", text)                 # reference links
    text = re.sub(r"^\s*\[[^\]]+\]:\s.*$", "", text, flags=re.MULTILINE)  # link definitions
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text, flags=re.DOTALL)         # bold
    text = re.sub(r"(?<!\w)__(.+?)__(?!\w)", r"\1", text, flags=re.DOTALL)
    text = re.sub(r"(?<!\w)([*_])(?!\s)(.+?)(?<!\s)\1(?!\w)", r"\2", text)  # italic, keeps snake_case
    text = re.sub(r"~~(.+?)~~", r"\1", text, flags=re.DOTALL)             # strikethrough
    text = re.sub(r"`([^`]*)`", r"\1", text)                              # inline code: keep content
    text = re.sub(r"`+", "", text)                                        # stray backticks
    text = re.sub(r"^\s*(?:>\s?)+", "", text, flags=re.MULTILINE)         # blockquotes (nested)
    text = re.sub(r"^\s*[-+*]\s+(?:\[[ xX]\]\s+)?", "", text, flags=re.MULTILINE)  # bullets/tasks
    text = re.sub(r"^\s*(\d+)[.)]\s+", r" \1, ", text, flags=re.MULTILINE)        # numbered lists -> 1,
    text = re.sub(r"</?(?:div|p|br|li|ul|ol|table|tr|td|h[1-6]|section|article|blockquote|pre|hr)\b[^>]*>",
                  "\n", text, flags=re.IGNORECASE)                        # block html -> newline
    text = re.sub(r"</?[a-zA-Z][^>]*>", "", text)                         # inline html
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()

    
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
