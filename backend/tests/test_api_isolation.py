"""Nobody reaches another user's data: user B gets each route's "not found" answer for user
A's subject, session, draft and concept, and A's data stays as it was."""

import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from ebb.api.drafts import EXPIRED
from ebb.api.services import Services
from tests.api_support import USER, client, make_services, token_for

OTHER = UUID("00000000-0000-0000-0000-000000000002")
NOT_FOUND = (404, {"error": "Not found."})
DRIVER = {"driver": "tab-a"}  # the tab driving A's session


def _upload(name: str) -> dict[str, Any]:
    text = f"{name} notes. They are explained here in a few plain sentences.".encode()
    return {"file": (name, text, "application/octet-stream")}


def _events(response) -> list[tuple[str, dict[str, Any]]]:
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    events = []
    for block in response.text.strip().split("\n\n"):
        event, data = block.split("\n")
        events.append((event.removeprefix("event: "), json.loads(data.removeprefix("data: "))))
    return events


@dataclass
class World:
    """A's subject, session, draft and lesson, made through the API."""

    services: Services
    mine: TestClient  # signed in as A
    subject: UUID
    thread: str
    draft: str
    file: str  # the draft's one ready file
    concept: UUID  # the one with a written lesson

    def ids(self) -> dict[str, Any]:
        return {
            "a": self.subject,
            "t": self.thread,
            "d": self.draft,
            "f": self.file,
            "c": self.concept,
        }

    def snapshot(self) -> dict[str, Any]:
        """Everything A sees of their data. The session is asked about from another of A's
        tabs, so the offer shows whether tab-a still drives it."""
        a = self.subject
        paths = {
            "subjects": "/subjects",
            "sources": f"/subjects/{a}/sources",
            "concepts": f"/subjects/{a}/concepts",
            "progress": f"/subjects/{a}/progress",
            "session": f"/subjects/{a}/session?driver=tab-b",
            "lesson": f"/concepts/{self.concept}/lesson",
        }
        seen = {}
        for name, path in paths.items():
            response = self.mine.get(path)
            assert response.status_code == 200, (path, response.text)
            seen[name] = response.json()
        return seen


def _world() -> World:
    services = make_services()
    web = client(services)
    created = web.post("/subjects", json={"topic": "Biology"})
    assert created.status_code == 201
    subject = UUID(created.json()["id"])
    draft = web.post("/drafts", json={"name": "Chemistry"}).json()["id"]
    added = _events(web.post(f"/drafts/{draft}/files", files=_upload("a.txt")))
    assert added[-1][1]["status"] == "ready"
    file = added[-1][1]["file_id"]
    events = _events(web.post(f"/subjects/{subject}/session", json=DRIVER))
    assert events[0][0] == "started" and events[-1][0] == "turn"
    concepts = web.get(f"/subjects/{subject}/concepts").json()["concepts"]
    concept = UUID(concepts[-1]["id"])  # not the one the session is on
    assert _events(web.post(f"/concepts/{concept}/learn"))[-1][0] == "learn"
    thread = events[0][1]["thread_id"]
    return World(services, web, subject, thread, draft, file, concept)


def _ask() -> dict[str, Any]:
    return {"reply": {"ask": "What is it?", "kind": "typed", "ask_id": str(uuid4())}}


# Each route as B tries it on A's ids: method, path, request options, and the answer B gets.
ROUTES: list[tuple[str, str, Any, tuple[int, Any]]] = [
    ("GET", "/subjects", None, (200, [])),
    ("GET", "/subjects/{a}/sources", None, NOT_FOUND),
    ("GET", "/subjects/{a}/concepts", None, NOT_FOUND),
    ("GET", "/subjects/{a}/progress", None, NOT_FOUND),
    ("POST", "/subjects/{a}/sources", {"files": _upload("b.txt")}, NOT_FOUND),
    ("GET", "/subjects/{a}/session?driver=tab-a", None, NOT_FOUND),
    ("POST", "/subjects/{a}/session", {"json": DRIVER}, NOT_FOUND),
    ("POST", "/sessions/{t}/resume", {"json": DRIVER}, NOT_FOUND),
    # Quitting is a reply A's waiting lesson turn takes: a leak would end A's session.
    ("POST", "/sessions/{t}/reply", {"json": {**DRIVER, "reply": {"quit": True}}}, NOT_FOUND),
    # Discarding a session that isn't there is already a quiet no-op, for anyone.
    ("POST", "/sessions/{t}/discard", {"json": DRIVER}, (204, None)),
    ("POST", "/sessions/{t}/heartbeat", {"json": DRIVER}, NOT_FOUND),
    ("POST", "/sessions/{t}/release?driver=tab-a", None, NOT_FOUND),
    ("POST", "/drafts/{d}/files", {"files": _upload("b.txt")}, (410, {"error": EXPIRED})),
    ("DELETE", "/drafts/{d}/files/{f}", None, (410, {"error": EXPIRED})),
    ("POST", "/drafts/{d}/commit", None, (410, {"error": EXPIRED})),
    ("POST", "/concepts/{c}/learn", None, NOT_FOUND),
    ("POST", "/concepts/{c}/learn/reply", _ask, NOT_FOUND),
    ("GET", "/concepts/{c}/lesson", None, NOT_FOUND),
]


@pytest.mark.parametrize(
    ("method", "path", "options", "expected"),
    ROUTES,
    ids=[f"{method} {path.split('?')[0]}" for method, path, _, _ in ROUTES],
)
def test_another_user_gets_404_on(method, path, options, expected):
    world = _world()
    before = world.snapshot()
    theirs = client(world.services, user_id=OTHER, email="other@example.com")
    if callable(options):
        options = {"json": options()}  # fresh ids for each try

    response = theirs.request(method, path.format(**world.ids()), **(options or {}))

    status, body = expected
    assert response.status_code == status, response.text
    assert (response.json() if response.content else None) == body
    assert world.snapshot() == before
    assert before["session"]["offer"]["busy"] is True  # tab-a still drives it
    # A's draft is untouched: it commits for A with A's one file.
    committed = world.mine.post(f"/drafts/{world.draft}/commit")
    assert committed.status_code == 201
    sources = world.mine.get(f"/subjects/{committed.json()['subject_id']}/sources").json()
    assert [s["filename"] for s in sources] == ["a.txt"]


def test_release_takes_the_token_from_a_text_body():
    world = _world()
    anonymous = client(world.services, token=None)
    path = f"/sessions/{world.thread}/release?driver=tab-a"
    plain = {"content-type": "text/plain"}

    junk = anonymous.post(path, content="junk", headers=plain)
    empty = anonymous.post(path, content="", headers=plain)
    too_long = anonymous.post(path, content="x" * 20_000, headers=plain)
    foreign = anonymous.post(path, content=token_for(OTHER), headers=plain)
    held = world.snapshot()["session"]["offer"]
    world.services.seen.clear()  # as after a restart: the body's user is set up as any other
    released = anonymous.post(path, content=token_for(USER), headers=plain)

    for refused in (junk, empty, too_long):
        assert (refused.status_code, refused.json()) == (401, {"error": "Sign in to continue."})
    assert (foreign.status_code, foreign.json()) == NOT_FOUND
    assert held["busy"] is True
    assert released.status_code == 204
    assert USER in world.services.seen
    offer = world.snapshot()["session"]["offer"]
    assert offer["thread_id"] == world.thread and offer["busy"] is False


def test_release_reads_no_body_when_the_header_signs_it():
    world = _world()

    # The header names A and the body names B: the header wins.
    released = world.mine.post(
        f"/sessions/{world.thread}/release?driver=tab-a",
        content=token_for(OTHER),
        headers={"content-type": "text/plain"},
    )

    assert released.status_code == 204
    assert world.snapshot()["session"]["offer"]["busy"] is False
