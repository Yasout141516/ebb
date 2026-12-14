"""The study-session service the CLI and the API share (MemoryStore + InMemorySaver)."""

import io
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command, Interrupt
from rich.console import Console

from ebb.db.repo import PgStore
from ebb.graph.build import build_graph
from ebb.graph.nodes import FALLBACK_NOTICE
from ebb.llm import request
from ebb.study import (
    LEASE,
    Event,
    Finished,
    Offer,
    Pending,
    SessionBusy,
    SessionNotFound,
    Step,
    StudySessions,
)
from ebb.ui import render_turn
from tests.fakes import FakeTutor, MemoryStore, learn, make_subject

USER = UUID("00000000-0000-0000-0000-0000000000aa")


class Clock:
    """Starts at the real time, as MemoryStore stamps new sessions with it."""

    def __init__(self) -> None:
        self.at = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.at

    def advance(self, **delta: float) -> None:
        self.at += timedelta(**delta)


@dataclass
class Setup:
    store: MemoryStore
    tutor: FakeTutor
    clock: Clock
    subject_id: UUID
    graph: CompiledStateGraph
    saver: InMemorySaver
    sessions: StudySessions

    def another_process(self) -> StudySessions:
        """A second service on the same database, as the API is to the CLI."""
        return StudySessions(self.store, self.graph, self.saver, self.clock)


@pytest.fixture
def s() -> Setup:
    store, tutor, clock = MemoryStore(), FakeTutor(), Clock()
    subject_id = make_subject(store, USER, concepts=2)
    saver = InMemorySaver()
    graph = build_graph(tutor, store, saver, now=clock)
    sessions = StudySessions(store, graph, saver, clock)
    return Setup(store, tutor, clock, subject_id, graph, saver, sessions)


def ending(events: Iterator[Event]) -> Event:
    return list(events)[-1]


def right(pending: Event) -> dict[str, Any]:
    assert isinstance(pending, Pending)
    options = pending.payload["question"]["options"]
    return {"answer": "1" if options else "right", "attempt_id": str(uuid4())}


def started(s: Setup, driver: str = "tab-a") -> tuple[str, Pending]:
    thread_id, _, events = s.sessions.start(USER, s.subject_id, driver)
    first = ending(events)
    assert isinstance(first, Pending)
    return thread_id, first


def session(s: Setup, thread_id: str) -> dict[str, Any]:
    [found] = [row for row in s.store.sessions.values() if row["thread_id"] == thread_id]
    return found


def test_start_yields_steps_then_the_first_question(s):
    thread_id, greeting, events = s.sessions.start(USER, s.subject_id, "tab-a")

    got = list(events)

    assert greeting == "Nothing is due. Let's learn something new."
    assert got[:-1] == [Step("Writing questions…"), Step("Checking citations against your notes…")]
    [last] = got[-1:]
    assert isinstance(last, Pending)
    assert (last.payload["concept"], last.payload["number"]) == ("Concept 1", 1)
    assert session(s, thread_id)["driver"] == "tab-a"
    assert s.store.locks == set()  # released before the question is handed over


def test_start_refuses_another_users_subject(s):
    with pytest.raises(LookupError):
        s.sessions.start(uuid4(), s.subject_id, "tab-a")


def test_reply_counts_an_answer_once_when_sent_twice(s):
    thread_id, first = started(s)
    answer = right(first)

    once = list(s.sessions.reply(USER, thread_id, "tab-a", answer))
    twice = list(s.sessions.reply(USER, thread_id, "tab-a", answer))

    assert len(s.store.attempts) == 1
    assert isinstance(once[-1], Pending) and once[-1].payload["number"] == 2
    assert twice == [once[-1]]  # the graph didn't run again


def test_a_dispute_sent_twice_is_rechecked_once(s):
    thread_id, first = started(s)  # Q1 is a short answer, graded by the model
    second = ending(s.sessions.reply(USER, thread_id, "tab-a", right(first)))
    assert second.payload["can_dispute"] is True
    dispute = {"dispute": {"id": str(uuid4()), "reason": "correct", "explanation": ""}}

    once = ending(s.sessions.reply(USER, thread_id, "tab-a", dispute))
    twice = list(s.sessions.reply(USER, thread_id, "tab-a", dispute))

    assert len(s.tutor.regrade_calls) == 1 and len(s.store.disputes) == 1
    assert once.payload["dispute_result"] is not None
    assert twice == [once]


def test_pending_is_the_waiting_question_for_its_user_only(s):
    thread_id, first = started(s)

    assert s.sessions.pending(USER, thread_id) == first.payload
    assert s.sessions.pending(uuid4(), thread_id) is None
    assert s.sessions.pending(USER, str(uuid4())) is None
    answer = right(first)
    second = ending(s.sessions.reply(USER, thread_id, "tab-a", answer))
    assert s.sessions.pending(USER, thread_id, right(second)) == second.payload
    assert s.sessions.pending(USER, thread_id, answer) is None  # sent again: already applied
    ending(s.sessions.reply(USER, thread_id, "tab-a", {"quit": True}))
    assert s.sessions.pending(USER, thread_id) is None


def test_quit_finishes_with_the_summary_and_a_repeat_gets_it_again(s):
    thread_id, first = started(s)
    ending(s.sessions.reply(USER, thread_id, "tab-a", right(first)))

    finished = ending(s.sessions.reply(USER, thread_id, "tab-a", {"quit": True}))
    again = list(s.sessions.reply(USER, thread_id, "tab-a", {"quit": True}))

    assert isinstance(finished, Finished)
    assert finished.subject_id == s.subject_id
    assert [r["concept"] for r in finished.results] == ["Concept 1"]
    assert finished.final == {"grade": None, "lesson": None, "notices": []}
    assert finished.caught_up is False
    assert finished.next_review_at == s.store.next_review_at(USER, s.subject_id)
    assert again == [finished]
    assert session(s, thread_id)["ended_at"] is not None


def learning(s: Setup) -> tuple[str, Pending]:
    """A web session, waiting on its first concept's lesson."""
    thread_id, _, events = s.sessions.start(USER, s.subject_id, "tab-a", learn_first=True)
    first = ending(events)
    assert isinstance(first, Pending)
    return thread_id, first


def test_web_session_pauses_on_a_new_concept(s):
    thread_id, _, events = s.sessions.start(USER, s.subject_id, "tab-a", learn_first=True)

    got = list(events)

    concept = s.store.list_concepts(USER, s.subject_id)[0]
    payload = {
        "kind": "learn",
        "concept": "Concept 1",
        "concept_id": str(concept.id),
        "number": 0,
        # No answer before it: nothing of a last answer to show.
        "feedback": None,
        "lesson": None,
        "notices": [],
        "can_dispute": False,
        "dispute_result": None,
    }
    assert got == [Pending(payload)]
    assert s.tutor.generate_calls == []  # no questions are written before the lesson
    assert s.sessions.pending(USER, thread_id) == payload
    offer = s.sessions.offer(USER, s.subject_id, "tab-a")
    # Number 0: stopped on the lesson, before its questions (the resume card says so).
    assert offer is not None and (offer.concept, offer.number) == ("Concept 1", 0)


def test_quit_on_a_lesson_turn_ends_the_session(s):
    thread_id, _ = learning(s)

    finished = ending(s.sessions.reply(USER, thread_id, "tab-a", {"quit": True}))

    assert isinstance(finished, Finished) and finished.results == []
    assert session(s, thread_id)["ended_at"] is not None
    assert s.sessions.offer(USER, s.subject_id, "tab-a") is None


def test_learned_reply_continues_to_questions_mcq_first(s):
    thread_id, first = learning(s)
    learn(s.store, USER, UUID(first.payload["concept_id"]))

    turn = ending(s.sessions.reply(USER, thread_id, "tab-a", {"learned": True}))
    again = ending(s.sessions.reply(USER, thread_id, "tab-a", {"learned": True}))  # pressed twice

    assert isinstance(turn, Pending)
    assert (turn.payload["concept"], turn.payload["number"]) == ("Concept 1", 1)
    # The batch's easiest multiple-choice question, not its easiest question (a short answer).
    assert (turn.payload["question"]["type"], turn.payload["question"]["difficulty"]) == ("mcq", 1)
    assert again == turn
    assert s.tutor.generate_calls == ["Concept 1"]
    wrong = {"answer": "2", "attempt_id": str(uuid4())}
    second = ending(s.sessions.reply(USER, thread_id, "tab-a", wrong))
    # From the second question on, the usual rules: same difficulty after a wrong answer.
    assert isinstance(second, Pending)
    assert (second.payload["question"]["type"], second.payload["question"]["difficulty"]) == (
        "short",
        1,
    )


def test_learned_reply_without_lesson_learned_repeats_the_offer(s):
    thread_id, first = learning(s)

    refused = ending(s.sessions.reply(USER, thread_id, "tab-a", {"learned": True}))
    answer = {"answer": "right", "attempt_id": str(uuid4())}
    stray = ending(s.sessions.reply(USER, thread_id, "tab-a", answer))
    skipped = ending(s.sessions.reply(USER, thread_id, "tab-a", {"skip": True}))
    resent = ending(s.sessions.reply(USER, thread_id, "tab-a", {"skip": True}))

    assert refused == first
    assert stray == first  # an answer is no reply to a lesson
    assert isinstance(skipped, Pending)
    assert (skipped.payload["concept"], skipped.payload["number"]) == ("Concept 1", 1)
    assert skipped.payload["question"]["type"] == "short"  # skipped: the easiest question
    assert resent == skipped
    assert not s.store.is_learned(USER, UUID(first.payload["concept_id"]))
    assert s.store.attempts == {}


def at_second_lesson(s: Setup, ready: bool = False) -> tuple[str, Pending]:
    """A web session at Concept 2's lesson turn. Concept 1's lesson was skipped (or learned,
    if `ready`), then its two questions, short answers, were answered wrong: each was graded
    by the model and taught, with the backup model's notice."""
    s.tutor.batch_size = 1  # one short answer per batch
    s.tutor.fell_back = True
    thread_id, first = learning(s)
    if ready:
        learn(s.store, USER, UUID(first.payload["concept_id"]))
    turn = ending(
        s.sessions.reply(USER, thread_id, "tab-a", {"learned" if ready else "skip": True})
    )
    for _ in range(2):
        # Answers a second apart: only the latest answer can be disputed, and the store
        # breaks a tie on graded_at by (random) attempt id.
        s.clock.advance(seconds=1)
        wrong = {"answer": "no idea", "attempt_id": str(uuid4())}
        turn = ending(s.sessions.reply(USER, thread_id, "tab-a", wrong))
    assert isinstance(turn, Pending)
    assert (turn.payload["kind"], turn.payload["concept"]) == ("learn", "Concept 2")
    return thread_id, turn


def test_learn_turn_shows_the_last_answers_turn(s):
    _, turn = at_second_lesson(s)

    payload = turn.payload
    assert payload["number"] == 0
    assert payload["feedback"]["value"] == "incorrect"
    assert payload["lesson"]["text"] == "Here is the idea, with an example."
    assert payload["notices"] == [FALLBACK_NOTICE]
    assert payload["can_dispute"] is True
    assert payload["dispute_result"] is None


def test_dispute_on_a_learn_turn_is_rechecked_once_and_returns_to_it(s):
    thread_id, turn = at_second_lesson(s)
    dispute = {"dispute": {"id": str(uuid4()), "reason": "correct", "explanation": ""}}

    once = ending(s.sessions.reply(USER, thread_id, "tab-a", dispute))
    twice = list(s.sessions.reply(USER, thread_id, "tab-a", dispute))

    assert isinstance(once, Pending)
    assert (once.payload["kind"], once.payload["concept"]) == ("learn", "Concept 2")
    assert once.payload["dispute_result"]["concept"] == "Concept 1"
    assert once.payload["can_dispute"] is False
    assert len(s.tutor.regrade_calls) == 1 and len(s.store.disputes) == 1
    assert twice == [once]


def test_learned_reply_starts_the_next_question_clean(s):
    thread_id, turn = at_second_lesson(s)
    learn(s.store, USER, UUID(turn.payload["concept_id"]))
    s.tutor.fell_back = False  # so a notice could only be Concept 1's

    question = ending(s.sessions.reply(USER, thread_id, "tab-a", {"learned": True}))

    assert isinstance(question, Pending)
    assert (question.payload["concept"], question.payload["number"]) == ("Concept 2", 1)
    assert question.payload["feedback"] is None and question.payload["lesson"] is None
    assert question.payload["notices"] == []
    assert question.payload["can_dispute"] is False
    assert question.payload["dispute_result"] is None


def test_skipped_lesson_leaves_the_last_answers_turn_to_the_next_question(s):
    thread_id, _ = at_second_lesson(s)

    question = ending(s.sessions.reply(USER, thread_id, "tab-a", {"skip": True}))

    # As a terminal session shows it: the grade comes with the next question.
    assert isinstance(question, Pending)
    assert question.payload["concept"] == "Concept 2"
    assert question.payload["feedback"]["value"] == "incorrect"
    assert question.payload["lesson"]["text"] == "Here is the idea, with an example."
    assert question.payload["can_dispute"] is True


def test_a_late_ready_for_one_concept_does_not_pass_the_next_ones_lesson(s):
    thread_id, turn = at_second_lesson(s, ready=True)

    late = ending(s.sessions.reply(USER, thread_id, "tab-a", {"learned": True}))  # Concept 1's

    assert late == turn
    assert not s.store.is_learned(USER, UUID(turn.payload["concept_id"]))


def test_reply_to_another_users_session_is_refused(s):
    thread_id, first = started(s)

    with pytest.raises(SessionNotFound):
        list(s.sessions.reply(uuid4(), thread_id, "tab-a", right(first)))


def test_offer_names_concept_and_question_number(s):
    assert s.sessions.offer(USER, s.subject_id, "tab-a") is None
    thread_id, first = started(s)
    ending(s.sessions.reply(USER, thread_id, "tab-a", right(first)))

    offer = s.sessions.offer(USER, s.subject_id, "tab-a")

    assert offer == Offer(thread_id, "Concept 1", 2, s.clock(), busy=False)


def test_offer_ends_a_session_with_nothing_to_carry_on_with(s):
    # A session whose process died before its first checkpoint was written.
    session_id = s.store.create_session(USER, s.subject_id, "never-saved")

    assert s.sessions.offer(USER, s.subject_id, "tab-a") is None
    assert s.store.sessions[session_id]["ended_at"] is not None


def test_resuming_a_session_with_nothing_saved_is_refused(s):
    s.store.create_session(USER, s.subject_id, "never-saved")

    with pytest.raises(SessionNotFound):
        list(s.sessions.resume(USER, "never-saved", "tab-a"))
    assert s.store.locks == set()


def test_offer_of_a_cut_off_step_and_resume_finishes_it_once(s, monkeypatch):
    thread_id, first = started(s)
    real_grade = s.tutor.grade
    calls = []

    def killed_once(*args, **kwargs):
        calls.append(args)
        if len(calls) == 1:
            raise RuntimeError("killed while grading")
        return real_grade(*args, **kwargs)

    monkeypatch.setattr(s.tutor, "grade", killed_once)
    with pytest.raises(RuntimeError):
        list(s.sessions.reply(USER, thread_id, "tab-a", right(first)))
    assert s.store.locks == set()

    offer = s.sessions.offer(USER, s.subject_id, "tab-a")
    resumed = list(s.sessions.resume(USER, thread_id, "tab-a"))
    again = list(s.sessions.resume(USER, thread_id, "tab-a"))

    assert (offer.concept, offer.number) == ("Concept 1", 1)
    assert resumed[0] == Step("Grading…")
    last = resumed[-1]
    assert isinstance(last, Pending)
    assert last.payload["number"] == 2 and last.payload["feedback"]["value"] == "correct"
    assert again == [last]
    assert len(s.store.attempts) == 1 and len(calls) == 2


def test_second_driver_is_busy_while_the_lease_is_live(s):
    thread_id, first = started(s, "tab-a")

    offer = s.sessions.offer(USER, s.subject_id, "tab-b")

    assert offer is not None and offer.busy is True
    with pytest.raises(SessionBusy):
        list(s.sessions.resume(USER, thread_id, "tab-b"))
    with pytest.raises(SessionBusy):
        list(s.sessions.reply(USER, thread_id, "tab-b", right(first)))
    assert s.sessions.heartbeat(USER, thread_id, "tab-b") is False
    assert len(s.store.attempts) == 0
    assert session(s, thread_id)["driver"] == "tab-a"


def test_a_running_turn_makes_the_session_busy(s):
    thread_id, _ = started(s, "tab-a")
    s.store.locks.add(thread_id)  # a turn is running elsewhere

    assert s.sessions.offer(USER, s.subject_id, "tab-a").busy is True
    with pytest.raises(SessionBusy):
        list(s.sessions.resume(USER, thread_id, "tab-a"))


def test_lease_expires_after_90_seconds_without_heartbeat(s):
    thread_id, first = started(s, "tab-a")

    s.clock.advance(seconds=89)
    assert s.sessions.offer(USER, s.subject_id, "tab-b").busy is True
    s.clock.advance(seconds=2)
    assert s.sessions.offer(USER, s.subject_id, "tab-b").busy is False
    assert list(s.sessions.resume(USER, thread_id, "tab-b")) == [first]

    assert s.sessions.heartbeat(USER, thread_id, "tab-a") is False  # tab-b drives it now


def test_heartbeat_keeps_the_lease(s):
    thread_id, _ = started(s, "tab-a")

    s.clock.advance(seconds=60)
    assert s.sessions.heartbeat(USER, thread_id, "tab-a") is True
    s.clock.advance(seconds=60)

    assert s.sessions.offer(USER, s.subject_id, "tab-b").busy is True


def test_heartbeat_on_a_session_that_isnt_open_is_refused(s):
    thread_id, _ = started(s, "tab-a")
    with pytest.raises(SessionNotFound):
        s.sessions.heartbeat(uuid4(), thread_id, "tab-a")  # another user's
    ending(s.sessions.reply(USER, thread_id, "tab-a", {"quit": True}))

    for thread in (thread_id, str(uuid4())):  # ended, unknown
        with pytest.raises(SessionNotFound):
            s.sessions.heartbeat(USER, thread, "tab-a")


def test_same_driver_reconnects(s):
    thread_id, first = started(s, "tab-a")

    offer = s.sessions.offer(USER, s.subject_id, "tab-a")

    assert offer is not None and offer.busy is False
    assert list(s.sessions.resume(USER, thread_id, "tab-a")) == [first]


def test_discard_ends_the_session(s):
    thread_id, _ = started(s, "tab-a")
    s.clock.advance(seconds=91)  # the tab was closed

    s.sessions.discard(USER, thread_id, "tab-b")

    assert session(s, thread_id)["ended_at"] == s.clock()
    assert s.sessions.offer(USER, s.subject_id, "tab-b") is None


def test_discard_keeps_a_session_another_tab_is_driving(s):
    thread_id, _ = started(s, "tab-a")

    s.sessions.discard(USER, thread_id, "tab-b")

    assert session(s, thread_id)["ended_at"] is None


def test_discard_by_the_tab_driving_it_ends_the_session(s):
    # The tab's own lease, e.g. after a refresh while its turn ran: Start fresh must end
    # that session, not leave it open beside the new one.
    thread_id, _ = started(s, "tab-a")

    s.sessions.discard(USER, thread_id, "tab-a")

    assert session(s, thread_id)["ended_at"] == s.clock()


def test_discard_keeps_a_session_whose_turn_is_running(s):
    thread_id, _ = started(s, "tab-a")
    s.store.locks.add(thread_id)

    s.sessions.discard(USER, thread_id, "tab-a")

    assert session(s, thread_id)["ended_at"] is None


def test_release_lets_another_tab_take_the_session_at_once(s):
    thread_id, first = started(s, "tab-a")

    s.sessions.release(USER, thread_id, "tab-b")  # someone else's lease: kept
    assert s.sessions.offer(USER, s.subject_id, "tab-b").busy is True
    s.sessions.release(USER, thread_id, "tab-a")  # the tab closed

    assert s.sessions.offer(USER, s.subject_id, "tab-b").busy is False
    assert list(s.sessions.resume(USER, thread_id, "tab-b")) == [first]
    assert session(s, thread_id)["driver"] == "tab-b"


def test_release_of_a_session_that_isnt_open_is_refused(s):
    thread_id, _ = started(s, "tab-a")
    with pytest.raises(SessionNotFound):
        s.sessions.release(uuid4(), thread_id, "tab-a")  # another user's
    ending(s.sessions.reply(USER, thread_id, "tab-a", {"quit": True}))

    for thread in (thread_id, str(uuid4())):  # ended, unknown
        with pytest.raises(SessionNotFound):
            s.sessions.release(USER, thread, "tab-a")


def test_a_held_thread_runs_without_a_lease_and_is_busy_elsewhere(s):
    thread_id, _, events = s.sessions.start(USER, s.subject_id, "cli:1")

    with s.sessions.hold(USER, thread_id) as held:
        first = ending(events)
        busy = s.sessions.offer(USER, s.subject_id, "tab-b").busy

    assert held is True and isinstance(first, Pending)
    assert busy is True
    assert session(s, thread_id)["driver"] is None
    assert s.sessions.offer(USER, s.subject_id, "tab-b").busy is False


def test_hold_refuses_a_session_a_tab_is_driving(s):
    thread_id, _ = started(s, "tab-a")

    with s.sessions.hold(USER, thread_id) as held:
        assert held is False


def test_closing_the_events_mid_turn_releases_the_lock(s):
    thread_id, first = started(s)
    events = s.sessions.reply(USER, thread_id, "tab-a", right(first))

    assert next(events) == Step("Grading…")
    assert s.store.locks == {thread_id}
    events.close()  # the browser went away

    assert s.store.locks == set()


def test_a_stream_closed_mid_turn_finishes_the_turn(s):
    thread_id, first = started(s)
    events = s.sessions.reply(USER, thread_id, "tab-a", right(first))
    assert next(events) == Step("Grading…")
    events.close()  # the browser went away while grading

    offer = s.sessions.offer(USER, s.subject_id, "tab-a")
    resumed = list(s.sessions.resume(USER, thread_id, "tab-a"))

    assert (offer.concept, offer.number) == ("Concept 1", 2)
    [question] = resumed  # the turn was finished when the stream closed
    assert isinstance(question, Pending)
    assert question.payload["number"] == 2 and question.payload["feedback"]["value"] == "correct"
    assert len(s.store.attempts) == 1


def test_a_step_cut_off_after_it_ran_is_carried_on_once(s):
    thread_id, first = started(s)
    # A process that died mid-turn: grading ran, but no checkpoint was written after it.
    stream = s.graph.stream(
        Command(resume=right(first)),
        {"configurable": {"thread_id": thread_id}},
        stream_mode=["custom", "values"],
    )
    assert ("custom", {"step": "grade_answer", "label": "Grading…"}) in stream
    stream.close()

    offer = s.sessions.offer(USER, s.subject_id, "tab-a")
    resumed = list(s.sessions.resume(USER, thread_id, "tab-a"))
    again = list(s.sessions.resume(USER, thread_id, "tab-a"))

    assert (offer.concept, offer.number) == ("Concept 1", 1)
    last = resumed[-1]
    assert isinstance(last, Pending)
    assert last.payload["number"] == 2 and last.payload["feedback"]["value"] == "correct"
    assert again == [last]
    assert len(s.store.attempts) == 1


def test_a_call_refused_by_the_lock_claims_nothing(s):
    cli = s.another_process()
    thread_id, _, events = cli.start(USER, s.subject_id, "cli:1")
    with cli.hold(USER, thread_id) as held:
        assert held is True
        ending(events)
        with pytest.raises(SessionBusy):
            list(s.sessions.resume(USER, thread_id, "tab-b"))
        assert s.sessions.offer(USER, s.subject_id, "tab-b").busy is True

    assert session(s, thread_id)["driver"] is None
    assert s.another_process().offer(USER, s.subject_id, "cli:2").busy is False  # the CLI exited


def test_a_tab_closed_mid_turn_leaves_the_session_free_for_another_tab(s):
    thread_id, first = started(s, "tab-a")
    events = s.sessions.reply(USER, thread_id, "tab-a", right(first))
    assert next(events) == Step("Grading…")

    s.sessions.release(USER, thread_id, "tab-a")  # pagehide, while the turn still runs
    events.close()  # the server notices the tab is gone and finishes the turn

    assert session(s, thread_id)["driver"] is None
    assert s.sessions.offer(USER, s.subject_id, "tab-b").busy is False
    [question] = s.sessions.resume(USER, thread_id, "tab-b")
    assert isinstance(question, Pending) and question.payload["number"] == 2


OLD_CITATION = {"kind": "chunk", "ref": "r1", "label": "a.pdf · p. 3", "page": 3, "quote": "Q."}
CITATION = OLD_CITATION | {"name": "a.pdf", "heading": None, "title": None}


class _Milestone3Payload:
    """The graph, with the waiting question as milestone 3 saved it: the lesson a string
    with its citations beside it, and citations without name, heading or title."""

    def __init__(self, graph: CompiledStateGraph) -> None:
        self._graph = graph

    def __getattr__(self, name: str) -> Any:
        return getattr(self._graph, name)

    def get_state(self, config: Any) -> Any:
        saved = self._graph.get_state(config)
        if not saved.interrupts:
            return saved
        [waiting] = saved.interrupts
        old = {k: v for k, v in waiting.value.items()} | {
            "feedback": {
                "value": "incorrect",
                "explanation": "No.",
                "misconception": None,
                "citations": [OLD_CITATION],
                "general_knowledge": False,
            },
            "lesson": "An old lesson.",
            "lesson_citations": [OLD_CITATION],
        }
        return saved._replace(interrupts=(Interrupt(value=old, id=waiting.id),))


def test_a_question_saved_by_milestone_3_is_handed_out_in_the_current_shape(s):
    thread_id, _ = started(s, "tab-a")
    old = StudySessions(s.store, _Milestone3Payload(s.graph), s.saver, s.clock)

    [resumed] = old.resume(USER, thread_id, "tab-a")
    waiting = old.pending(USER, thread_id)

    assert isinstance(resumed, Pending)
    for payload in (resumed.payload, waiting):
        assert payload["lesson"] == {"text": "An old lesson.", "citations": [CITATION]}
        assert "lesson_citations" not in payload
        assert payload["feedback"]["citations"] == [CITATION]
    render_turn(Console(file=io.StringIO()), resumed.payload)  # the CLI shows it


def test_pending_question_touches_the_session(s):
    thread_id, _ = started(s, "tab-a")
    s.clock.advance(hours=23)
    ending(s.sessions.resume(USER, thread_id, "tab-a"))  # the question is shown again

    s.clock.advance(hours=2)
    s.sessions.housekeeping(USER)

    assert session(s, thread_id)["ended_at"] is None
    assert s.sessions.offer(USER, s.subject_id, "tab-a") is not None


def test_housekeeping_closes_an_idle_session(s):
    thread_id, _ = started(s, "tab-a")
    s.clock.advance(hours=25)

    s.sessions.housekeeping(USER)

    assert session(s, thread_id)["ended_at"] is not None


@pytest.mark.db
def test_housekeeping_skips_a_session_whose_lock_is_held(pg_pool):
    store = PgStore(pg_pool)
    store.ensure_profile(USER)
    subject_id = store.create_subject(USER, "Networks", [("DNS", "d")])
    session_id = store.create_session(USER, subject_id, "t-1")
    now = datetime.now(UTC)
    with pg_pool.connection() as conn:
        conn.execute(
            "update study_sessions set last_active_at = %s where id = %s",
            (now - timedelta(hours=25), session_id),
        )
    saver = InMemorySaver()
    sessions = StudySessions(store, build_graph(FakeTutor(), store, saver), saver, lambda: now)

    with store.session_lock(USER, "t-1") as held:
        assert held is True
        sessions.housekeeping(USER)
        assert store.get_session(USER, "t-1") is not None

    sessions.housekeeping(USER)
    assert store.get_session(USER, "t-1") is None


def test_a_long_turn_renews_its_lease_when_it_ends(s):
    thread_id, first = started(s)
    events = s.sessions.reply(USER, thread_id, "tab-a", right(first))
    next(events)  # the run has begun, the lease was claimed at the start
    s.clock.advance(seconds=LEASE.total_seconds() - 30 + 1)  # the turn runs long
    last = list(events)[-1]

    assert isinstance(last, Pending)
    assert s.store.session_driver(USER, thread_id, s.clock(), LEASE) == "tab-a"
    s.clock.advance(seconds=45)  # past the start's lease, inside the renewed one
    assert s.store.session_driver(USER, thread_id, s.clock(), LEASE) == "tab-a"


def _advance_in_workers(events: Iterator[Event]) -> list[Event]:
    """Every next() on its own worker thread with a copy of the caller's context, as the
    API's run_in_threadpool does."""
    got: list[Event] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        while True:
            try:
                got.append(pool.submit(copy_context().run, next, events).result())
            except StopIteration:
                return got


def _record_requests(tutor: FakeTutor, seen: list[tuple[str, UUID | None, UUID | None]]) -> None:
    for name in ("grade", "teach", "generate_questions"):
        original = getattr(tutor, name)

        def wrapped(*args, _name=name, _original=original, **kwargs):
            request_id, user_id = request.current()
            seen.append((_name, request_id, user_id))
            return _original(*args, **kwargs)

        setattr(tutor, name, wrapped)


def _wrong(pending: Event) -> str:
    assert isinstance(pending, Pending)
    return "2" if pending.payload["question"]["options"] else "wrong"


def test_one_quiz_turn_shares_one_request_id(s):
    seen: list[tuple[str, UUID | None, UUID | None]] = []
    _record_requests(s.tutor, seen)
    events = s.sessions.start(USER, s.subject_id, "tab-a")[2]
    thread_id = "unset"
    first = _advance_in_workers(events)[-1]
    assert isinstance(first, Pending)
    thread_id = [row for row in s.store.sessions.values()][0]["thread_id"]
    seen.clear()

    miss = {**right(first), "answer": _wrong(first)}
    second = _advance_in_workers(s.sessions.reply(USER, thread_id, "tab-a", miss))[-1]
    first_turn = list(seen)
    seen.clear()
    assert isinstance(second, Pending)
    again = {**right(second), "answer": _wrong(second)}
    _advance_in_workers(s.sessions.reply(USER, thread_id, "tab-a", again))

    assert {name for name, _, _ in first_turn} >= {"grade", "teach"}
    assert len({request_id for _, request_id, _ in first_turn}) == 1
    assert None not in {request_id for _, request_id, _ in first_turn}
    assert {user for _, _, user in first_turn} == {USER}
    next_turn = {request_id for _, request_id, _ in seen}
    assert len(next_turn) == 1 and None not in next_turn
    assert next_turn != {first_turn[0][1]}
