import { afterEach, describe, expect, it, vi } from "vitest";
import { API_URL, ApiError, SESSION_ENDED, apiBase, del, getJson, messageOf, postJson, postOnLeave, uploadFile } from "./api";
import { accessToken, sessionEnded } from "./auth";
import type { SseEvent } from "./sse";
import { CUT_OFF } from "./sse";

vi.mock("./auth", () => ({
  accessToken: vi.fn().mockResolvedValue("t"),
  currentToken: vi.fn().mockReturnValue("t"),
  sessionEnded: vi.fn(),
}));

/** A stand-in XMLHttpRequest the test drives by hand. */
class FakeXhr {
  static last: FakeXhr;
  method = "";
  url = "";
  body: FormData | null = null;
  status = 0;
  responseText = "";
  upload: { onprogress: ((e: ProgressEvent) => void) | null } = { onprogress: null };
  onprogress: (() => void) | null = null;
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor() {
    FakeXhr.last = this;
  }
  open(method: string, url: string) {
    this.method = method;
    this.url = url;
  }
  setRequestHeader() {}
  send(body: FormData) {
    this.body = body;
  }
  aborted = false;
  abort() {
    this.aborted = true;
  }

  sent(loaded: number, total: number) {
    this.upload.onprogress?.({ lengthComputable: true, loaded, total } as ProgressEvent);
  }
  receive(status: number, text: string) {
    this.status = status;
    this.responseText += text;
    this.onprogress?.();
  }
  finish() {
    this.onload?.();
  }
}

/** Let the token resolve, so the upload's request has opened. */
async function tokenArrives() {
  await Promise.resolve();
  await Promise.resolve();
}

describe("uploadFile", () => {
  afterEach(() => vi.unstubAllGlobals());

  async function start(onProgress = vi.fn(), events: SseEvent[] = []) {
    vi.stubGlobal("XMLHttpRequest", FakeXhr);
    const file = new File(["hello"], "Week 1 & 2.md");
    const done = uploadFile("/drafts/d1/files", file, onProgress, (e) => events.push(e));
    await tokenArrives();
    return { done, xhr: FakeXhr.last, events, onProgress };
  }

  it("posts the file with its name in the query and reports progress", async () => {
    const { done, xhr, onProgress } = await start();
    expect(xhr.method).toBe("POST");
    expect(xhr.url).toBe(`${API_URL}/drafts/d1/files?name=Week%201%20%26%202.md`);
    expect((xhr.body?.get("file") as File).name).toBe("Week 1 & 2.md");
    xhr.sent(50, 200);
    expect(onProgress).toHaveBeenCalledWith(25);
    xhr.receive(200, "");
    xhr.finish();
    await done;
  });

  it("hands over each event as its text arrives", async () => {
    const { done, xhr, events } = await start();
    xhr.receive(200, 'event: file\ndata: {"status":"reading"}\n\nevent: file\ndata: {"sta');
    expect(events).toEqual([{ event: "file", data: { status: "reading" } }]);
    xhr.receive(200, 'tus":"finding"}\n\n');
    expect(events).toHaveLength(2);
    expect(events[1].data).toEqual({ status: "finding" });
    xhr.finish();
    await done;
    expect(events).toHaveLength(2);
  });

  it("rejects a stream cut off mid-event", async () => {
    const { done, xhr } = await start();
    xhr.receive(200, 'event: file\ndata: {"status"');
    xhr.finish();
    await expect(done).rejects.toEqual(new ApiError(200, CUT_OFF));
  });

  it("rejects a non-2xx answer with the body's error", async () => {
    const { done, xhr, events } = await start();
    xhr.receive(410, '{"error":"This upload expired — add the files again."}');
    xhr.finish();
    await expect(done).rejects.toMatchObject({
      status: 410,
      message: "This upload expired — add the files again.",
    });
    expect(events).toEqual([]);
  });

  it("aborts the request when its signal is aborted", async () => {
    vi.stubGlobal("XMLHttpRequest", FakeXhr);
    const controller = new AbortController();
    const done = uploadFile("/drafts/d1/files", new File(["x"], "a.md"), vi.fn(), vi.fn(), controller.signal);
    await tokenArrives();
    const xhr = FakeXhr.last;
    controller.abort();
    expect(xhr.aborted).toBe(true);
    await expect(done).rejects.toMatchObject({ name: "AbortError" });
  });

  it("rejects when the connection fails", async () => {
    const { done, xhr } = await start();
    xhr.onerror?.();
    await expect(done).rejects.toBeInstanceOf(ApiError);
  });
});

describe("signed-in requests", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.mocked(accessToken).mockResolvedValue("t");
    vi.mocked(sessionEnded).mockClear();
  });

  it("send the token as a bearer header", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await getJson("/x");
    expect(fetchMock.mock.calls[0][1].headers).toEqual({ Authorization: "Bearer t" });
  });

  it("send none when signed out", async () => {
    vi.mocked(accessToken).mockResolvedValue(null);
    const fetchMock = vi.fn().mockResolvedValue(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await getJson("/x");
    expect(fetchMock.mock.calls[0][1].headers).toEqual({});
  });

  it("keep a JSON post's own headers beside the token", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    await postJson("/x", { a: 1 });
    expect(fetchMock.mock.calls[0][1].headers).toEqual({
      "Content-Type": "application/json",
      Authorization: "Bearer t",
    });
  });

  it("end the session on a 401", async () => {
    const response = new Response('{"error":"Sign in to continue."}', { status: 401 });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));
    await expect(del("/x")).rejects.toMatchObject({ status: 401, message: SESSION_ENDED });
    expect(sessionEnded).toHaveBeenCalledOnce();
  });

  it("end the session when an upload gets a 401", async () => {
    vi.stubGlobal("XMLHttpRequest", FakeXhr);
    const done = uploadFile("/x", new File(["x"], "a.md"), vi.fn(), vi.fn());
    await tokenArrives();
    FakeXhr.last.receive(401, "{}");
    FakeXhr.last.finish();
    await expect(done).rejects.toMatchObject({ status: 401, message: SESSION_ENDED });
    expect(sessionEnded).toHaveBeenCalledOnce();
  });
});

describe("postOnLeave", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("calls fetch at once, with the cached token as the plain-text body and no headers", () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    postOnLeave("/sessions/s/release");
    expect(fetchMock).toHaveBeenCalledTimes(1); // synchronously: no await, no microtask
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(`${API_URL}/sessions/s/release`);
    expect(init).toEqual({ method: "POST", keepalive: true, body: "t" });
  });
});

describe("messageOf", () => {
  it("uses the API message, names a network failure, and falls back to a plain line", () => {
    expect(messageOf(new ApiError(409, "That name is taken."))).toBe("That name is taken.");
    expect(messageOf(new TypeError("Failed to fetch"))).toBe("Can't reach the API.");
    expect(messageOf(new Error("boom"))).toBe("Something went wrong — try again.");
  });
});

describe("apiBase", () => {
  it("drops a pasted trailing slash", () => {
    expect(apiBase("https://ebb-api.onrender.com/")).toBe("https://ebb-api.onrender.com");
    expect(apiBase(" https://ebb-api.onrender.com// ")).toBe("https://ebb-api.onrender.com");
  });

  it("falls back to the local API when unset or empty", () => {
    expect(apiBase(undefined)).toBe("http://localhost:8000");
    expect(apiBase("")).toBe("http://localhost:8000");
    expect(apiBase("  ")).toBe("http://localhost:8000");
  });
});
