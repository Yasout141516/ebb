"""How large one request may be. Groq's free tier refuses (HTTP 413) any request larger than
the model's tokens-per-minute cap, and sending it again can never succeed, so the tutor trims
a prompt's sources to fit before it is sent. Pure: tokens are estimated from characters, so
nothing is downloaded and nothing is slow."""

import re
from collections.abc import Sequence
from dataclasses import replace

from ebb.domain import Source
from ebb.llm.gateway import Endpoint

# No one request, prompt and reply together, may be larger than this many tokens: Groq's free
# tier caps openai/gpt-oss-120b at 8,000 tokens a minute. Raise it for a provider with more.
REQUEST_TOKENS = 8000

# Tokens are estimated as one per CHARS_PER_TOKEN characters, rounded up. gpt-oss's tokenizer
# (o200k) averages about 4 characters a token on English prose, fewer on code, numbers and
# URLs: 3 over-counts prose by a quarter or more, which covers those and the chat format the
# provider wraps the prompt in.
CHARS_PER_TOKEN = 3

# The reply each kind of work that carries sources is given room for, in tokens, reasoning
# included: above the longest seen in llm_calls so far (in brackets).
REPLY_TOKENS: dict[Endpoint, int] = {
    "lesson": 3000,  # (2,794) 600 to 1,200 words, then the trailer
    "learn_answer": 1200,  # (733) one to three short paragraphs
    "grade": 1000,  # (629)
    "regrade": 1000,  # (604)
    "reteach": 1000,  # (667)
    "write_questions": 3000,  # (2,835)
    "write_web_questions": 2500,  # (1,757)
    "rewrite_questions": 1500,  # (985)
}
# A citation retry of a lesson or an answer replies with its citations only.
CITATIONS_REPLY_TOKENS = 1000

# An answer keeps this many characters of sources (about two notes chunks, or one web page)
# before its earlier exchanges are dropped: a question's own sources outweigh old answers.
ANSWER_SOURCE_CHARS = 4000

# A source cut shorter than this is dropped instead: too little is left to quote from.
MIN_EXCERPT = 200

_SENTENCE_END = re.compile(r"[.!?][\"'”’)\]]*\s")


def estimate(text: str) -> int:
    """The tokens `text` may take, counted high (see CHARS_PER_TOKEN)."""
    return -(-len(text) // CHARS_PER_TOKEN)


def prompt_chars(reply_tokens: int) -> int:
    """The most characters a prompt may have and still leave `reply_tokens` for its reply."""
    return (REQUEST_TOKENS - reply_tokens) * CHARS_PER_TOKEN


def shorten(text: str, chars: int) -> str:
    """`text` cut to at most `chars` characters: at the end of a sentence if that keeps at
    least half of them, else at the end of a word, so what is left can still be quoted
    word for word; "" when not even one word fits."""
    if len(text) <= chars:
        return text
    head = text[: chars + 1]  # the character after the cut shows whether a word ends there
    ends = [match.end() - 1 for match in _SENTENCE_END.finditer(head)]
    if ends and ends[-1] * 2 >= chars:
        return head[: ends[-1]]
    space = max(head.rfind(" "), head.rfind("\n"), head.rfind("\t"))
    return head[:space].rstrip() if space > 0 else ""


def text_chars(sources: Sequence[Source]) -> int:
    return sum(len(s.text) for s in sources)


def fit_sources(sources: Sequence[Source], chars: int) -> list[Source]:
    """The sources whose texts fit in `chars` characters together. Notes come before web
    pages, each in the order given (best first); the first that doesn't fit whole is cut
    short (see shorten) and every one after it dropped. Labels are kept as they are, and
    so is the order the sources were given in."""
    kept: dict[str, Source] = {}
    left = chars
    for source in sorted(sources, key=lambda s: s.kind == "web"):  # sorted() is stable
        if len(source.text) <= left:
            kept[source.label] = source
            left -= len(source.text)
            continue
        cut = shorten(source.text, left)
        if len(cut) >= MIN_EXCERPT:
            offsets = tuple(o for o in source.page_offsets if o < len(cut))
            kept[source.label] = replace(source, text=cut, page_offsets=offsets)
        break
    return [kept[s.label] for s in sources if s.label in kept]
