from ebb.domain import Source
from ebb.llm import budget
from ebb.llm.budget import fit_sources, prompt_chars, shorten

SENTENCES = "One short sentence. Another one follows here! And a third, longer one ends it."


def prose(chars: int) -> str:
    """`chars` characters of sentences, as a page of notes or the web reads."""
    return ("A sentence of source text. " * (chars // 27 + 1))[:chars]


def note(n: int, text: str = prose(2000), offsets: tuple[int, ...] = ()) -> Source:
    return Source(f"N{n}", "chunk", f"c{n}", "notes.pdf", text, None, 3, offsets)


def web(n: int, text: str = prose(4000)) -> Source:
    return Source(f"W{n}", "web", f"https://x.test/{n}", "x.test · Page", text)


def test_a_prompt_leaves_room_for_its_reply_inside_the_request_cap():
    assert budget.REQUEST_TOKENS == 8000
    for endpoint, reply in budget.REPLY_TOKENS.items():
        assert prompt_chars(reply) == (8000 - reply) * budget.CHARS_PER_TOKEN, endpoint
    assert prompt_chars(budget.REPLY_TOKENS["lesson"]) == 15000


def test_text_that_fits_is_not_shortened():
    assert shorten(SENTENCES, len(SENTENCES)) == SENTENCES
    assert shorten(SENTENCES, 10_000) == SENTENCES


def test_text_is_cut_at_the_end_of_a_sentence():
    assert shorten(SENTENCES, 60) == "One short sentence. Another one follows here!"
    assert shorten(SENTENCES, 45) == "One short sentence. Another one follows here!"
    assert shorten(SENTENCES, 30) == "One short sentence."
    # A sentence end in the first half would throw away too much: a word boundary instead.
    assert shorten(SENTENCES, 44) == "One short sentence. Another one follows"


def test_without_a_sentence_end_text_is_cut_at_a_word():
    text = "words without any full stop going on and on"
    assert shorten(text, 20) == "words without any"
    assert shorten(text, 17) == "words without any"
    assert shorten("unbroken" * 10, 20) == ""


def test_a_sentence_end_far_back_gives_way_to_a_word():
    text = "Hi. " + "word " * 40
    cut = shorten(text, 100)
    assert cut.startswith("Hi. word") and len(cut) <= 100 and len(cut) > 90


def test_sources_that_fit_come_back_unchanged():
    sources = [note(1), web(1)]
    assert fit_sources(sources, 6000) == sources


def test_web_pages_are_cut_before_notes_and_labels_keep_their_numbers():
    sources = [note(1), note(2), web(1), web(2), web(3)]
    kept = fit_sources(sources, 4000 + 4000 + 1500)
    assert [s.label for s in kept] == ["N1", "N2", "W1", "W2"]
    assert kept[:3] == sources[:3]
    assert 1400 < len(kept[3].text) <= 1500 and sources[3].text.startswith(kept[3].text)


def test_notes_lose_their_lowest_ranked_after_every_web_page():
    sources = [note(1), note(2), note(3), web(1)]
    kept = fit_sources(sources, 3000)
    assert [s.label for s in kept] == ["N1", "N2"]
    assert 900 < len(kept[1].text) <= 1000


def test_notes_come_first_whatever_order_they_are_given_in():
    sources = [web(1), note(1)]
    assert [s.label for s in fit_sources(sources, 2000)] == ["N1"]


def test_a_cut_source_is_a_prefix_ending_at_a_sentence_and_keeps_only_its_pages():
    text = "First page sentence one. First page sentence two. " * 20  # 1,000 characters
    source = note(1, text + "Second page starts here. " * 40, offsets=(0, len(text)))
    [cut] = fit_sources([source], 700)
    assert source.text.startswith(cut.text) and cut.text.endswith(".")
    assert len(cut.text) <= 700
    assert cut.page_offsets == (0,)
    assert (cut.label, cut.ref, cut.title) == (source.label, source.ref, source.title)


def test_too_little_room_drops_a_source_instead_of_leaving_a_scrap():
    kept = fit_sources([note(1), web(1)], 2000 + budget.MIN_EXCERPT - 1)
    assert [s.label for s in kept] == ["N1"]
    assert fit_sources([web(1)], 0) == []
