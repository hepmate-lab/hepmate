"""A thin client for OpenAI-compatible chat-completion endpoints, local and cloud alike.

Ollama, LM Studio, vLLM, llama.cpp's server, OpenAI, OpenRouter, Mistral, Gemini and Anthropic (through its
OpenAI-compatibility layer) all accept ``POST <base_url>/chat/completions`` with the same messages and tools, so
one client serves them all. It uses only the standard library.

Two tool modes:

* ``native``: the tools go in the ``tools`` field and the model answers with ``tool_calls``.
* ``json``: for models without native tool calling. The tools are described in the system prompt and the model
  answers with one JSON object, ``{"tool": NAME, "arguments": {...}}`` or ``{"answer": TEXT}``.

Answers are streamed by default (server-sent events): the timeout is then the longest wait without receiving
anything (the first token included), not the total time, and the front end sees the text as it is written.
``reasoning_effort`` is passed to the server when set (Ollama: ``none`` turns off the thinking of models that can
switch it off). Reasoning text, whether in a ``reasoning``/``reasoning_content`` field or between ``<think>`` tags,
is shown to the front end but never kept in the conversation.

``auto`` (the default) starts native and falls back to ``json`` for the rest of the session if the server rejects
the tools. In both modes a tool call written as JSON in the text of the answer is recognised (some local models do
that even with native tools). Internally the conversation is always kept in the OpenAI format; the JSON mode
translates it on the way out.
"""
import http.client
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field

PRESETS = {
    # name: base_url, environment variable of the key (None: no key needed), runs locally
    "ollama": ("http://localhost:11434/v1", None, True),
    "lmstudio": ("http://localhost:1234/v1", None, True),
    "vllm": ("http://localhost:8000/v1", None, True),
    "llamacpp": ("http://localhost:8080/v1", None, True),
    "openai": ("https://api.openai.com/v1", "OPENAI_API_KEY", False),
    "anthropic": ("https://api.anthropic.com/v1", "ANTHROPIC_API_KEY", False),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY", False),
    "mistral": ("https://api.mistral.ai/v1", "MISTRAL_API_KEY", False),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY", False),
    "custom": (None, None, None),
}
TOOL_MODES = ("auto", "native", "json")
ANTHROPIC_VERSION = "2023-06-01"


class ProviderError(Exception):
    def __init__(self, message, status=None, kind=None):
        super().__init__(message)
        self.status = status
        self.kind = kind            # "timeout", "connection", "http", "format"


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: object          # dict, or the raw text if it was not valid JSON
    extra: dict = None         # provider fields to send back with the call (Gemini: extra_content.thought_signature)


@dataclass
class Reply:
    content: str = ""
    tool_calls: list = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    mode: str = "native"
    shown: bool = False        # the content was already passed to on_delta while streaming


def _tracking(base, owner):
    """A connection class that tells ``owner`` which socket it opened (so that Stop can close it)."""
    class Tracked(base):
        def connect(self):
            super().connect()
            owner._sock = self.sock
    return Tracked


class _HTTP(urllib.request.HTTPHandler):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner

    def http_open(self, req):
        return self.do_open(_tracking(http.client.HTTPConnection, self.owner), req)


class _HTTPS(urllib.request.HTTPSHandler):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner

    def https_open(self, req):
        return self.do_open(_tracking(http.client.HTTPSConnection, self.owner), req, context=self._context)


def is_local(base_url):
    host = (urllib.parse.urlparse(base_url or "").hostname or "").lower()
    return host in ("localhost", "127.0.0.1", "::1", "0.0.0.0") or host.endswith(".local")


class Provider:
    def __init__(self, base_url, model, api_key=None, tool_mode="auto", timeout=300, temperature=None,
                 max_tokens=None, retries=2, name=None, stream=True, reasoning_effort=None):
        if not base_url:
            raise ProviderError("no base_url for the model")
        if tool_mode not in TOOL_MODES:
            raise ProviderError(f"tool_mode must be one of {', '.join(TOOL_MODES)}")
        self.base_url = base_url.rstrip("/")
        self.model, self.api_key, self.timeout = model, api_key, float(timeout)
        self.temperature, self.max_tokens, self.retries = temperature, max_tokens, retries
        self.stream, self.reasoning_effort = bool(stream), reasoning_effort
        self.mode = "native" if tool_mode == "auto" else tool_mode
        self.auto = tool_mode == "auto"
        self.name = name or model
        self.on_mode_change = None
        self._sock, self._aborted = None, False
        self.native_ok = False      # a native tool call already worked: a later 400 is not "no tool support"
        self.usage_in_stream = True  # ask for the token counts at the end of a streamed answer (stream_options)

    @property
    def local(self):
        return is_local(self.base_url)

    # ------------------------------------------------------------------ HTTP
    def abort(self):
        """Close the connection of the request in progress (thread-safe), whatever it is waiting for: the server
        notices and stops generating, which a local model on a CPU otherwise keeps doing for minutes. The pending
        call fails with ``ProviderError(kind="aborted")``."""
        self._aborted = True
        sock = self._sock
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass

    def rearm(self):
        """Allow requests again after ``abort()`` (the next turn)."""
        self._aborted, self._sock = False, None

    def _aborted_error(self):
        return ProviderError("stopped by the user", kind="aborted")

    def _headers(self, stream=False):
        headers = {"Content-Type": "application/json", "User-Agent": "hepmate-assistant",
                   "Accept": "text/event-stream" if stream else "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if "anthropic.com" in self.base_url:
            # Anthropic's native endpoints (GET /v1/models, used to list the models) require the API version; the
            # OpenAI-compatible /chat/completions accepts it too
            headers["anthropic-version"] = ANTHROPIC_VERSION
        return headers

    def _open(self, method, path, body=None, stream=False):
        """An open HTTP response. Retries connection errors and 408/409/429/5xx, never a timeout (a slow model
        would only be asked again from the start)."""
        headers = self._headers(stream)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        last = None
        opener = urllib.request.build_opener(_HTTP(self), _HTTPS(self))
        for attempt in range(self.retries + 1):
            if self._aborted:
                raise self._aborted_error()
            req = urllib.request.Request(self.base_url + path, data=data, headers=headers, method=method)
            try:
                return opener.open(req, timeout=self.timeout)
            except urllib.error.HTTPError as e:
                text = e.read().decode("utf-8", errors="replace")[:2000]
                last = ProviderError(f"HTTP {e.code} from {self.base_url}: {_error_text(text)}", e.code, "http")
                if e.code not in (408, 409, 429, 500, 502, 503, 504):
                    raise last from None
                wait = _retry_after(e.headers)
                if wait is not None and attempt < self.retries:
                    time.sleep(wait)
                    continue
            except urllib.error.URLError as e:
                if self._aborted:
                    raise self._aborted_error() from None
                if isinstance(e.reason, (TimeoutError, socket.timeout)):
                    raise self._timeout_error() from None
                last = ProviderError(f"cannot reach {self.base_url}: {e.reason}", kind="connection")
            except (TimeoutError, socket.timeout):
                if self._aborted:
                    raise self._aborted_error() from None
                raise self._timeout_error() from None
            except OSError as e:
                if self._aborted:
                    raise self._aborted_error() from None
                last = ProviderError(f"cannot reach {self.base_url}: {e}", kind="connection")
            if attempt < self.retries:
                time.sleep(min(2 * 3 ** attempt, 20))
        raise last

    def _timeout_error(self):
        return ProviderError(f"no answer from {self.base_url} for {self.timeout:.0f} s", kind="timeout")

    def _request(self, method, path, body=None):
        try:
            with self._open(method, path, body) as r:
                return json.loads(r.read().decode("utf-8"))
        except (TimeoutError, socket.timeout):
            raise (self._aborted_error() if self._aborted else self._timeout_error()) from None
        except (ConnectionError, http.client.HTTPException, OSError) as e:
            if isinstance(e, ProviderError):
                raise
            if self._aborted:
                raise self._aborted_error() from None
            raise ProviderError(f"connection to {self.base_url} lost: {e}", kind="connection") from None
        except json.JSONDecodeError:
            raise ProviderError(f"{self.base_url} did not answer with JSON", kind="format") from None

    def list_models(self):
        # Anthropic lists 20 models unless asked for more (the newest first)
        d = self._request("GET", "/models?limit=1000" if "anthropic.com" in self.base_url else "/models")
        return [m.get("id") for m in d.get("data", []) if isinstance(m, dict)]

    def _chat(self, body, on_delta=None, show_content=True):
        """POST /chat/completions; returns {"content", "reasoning", "tool_calls", "usage"}, streaming if enabled.
        ``on_delta(kind, text)`` receives "reasoning" and "content" pieces as they arrive; content is held back
        while it may still be a tool call written as JSON, and not shown at all if ``show_content`` is False."""
        body = dict(body)
        if self.reasoning_effort:
            body["reasoning_effort"] = self.reasoning_effort
        if not self.stream:
            d = self._request("POST", "/chat/completions", body)
            msg = _message(d)
            content, think = split_think(_text(msg.get("content")))
            reasoning = (msg.get("reasoning") or msg.get("reasoning_content") or "") + think
            return {"content": content, "reasoning": reasoning, "tool_calls": msg.get("tool_calls") or [],
                    "usage": d.get("usage") or {}}
        body["stream"] = True
        if self.usage_in_stream:
            body["stream_options"] = {"include_usage": True}
        try:
            return self._stream(body, on_delta, show_content)
        except ProviderError as e:
            # a server that does not know stream_options (its error names it): ask again without it, and never
            # again in this session; any other error (no tool support, a missing signature...) is not touched
            if "stream_options" not in body or e.status not in (400, 422) or \
                    not any(w in str(e).lower() for w in ("stream_options", "include_usage", "stream options")):
                raise
            self.usage_in_stream = False
            body.pop("stream_options")
            return self._stream(body, on_delta, show_content)

    def _stream(self, body, on_delta, show_content):
        out = _StreamState(on_delta, show_content)
        try:
            with self._open("POST", "/chat/completions", body, stream=True) as r:
                for raw in r:
                    line = raw.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(chunk, dict) and chunk.get("error"):
                        e = chunk["error"]
                        raise ProviderError(f"error from {self.base_url}: "
                                            f"{e.get('message', e) if isinstance(e, dict) else e}", kind="http")
                    out.feed(chunk)
        except (TimeoutError, socket.timeout):
            if self._aborted:
                raise self._aborted_error() from None
            raise ProviderError(f"no answer from {self.base_url} for {self.timeout:.0f} s"
                                + (" (in the middle of the answer)" if out.started else ""), kind="timeout") \
                from None
        except (ConnectionError, http.client.HTTPException, urllib.error.URLError, OSError) as e:
            if isinstance(e, ProviderError):
                raise
            if self._aborted:
                raise self._aborted_error() from None
            raise ProviderError(f"connection to {self.base_url} lost: {e}", kind="connection") from None
        return out.result()

    # ------------------------------------------------------------------ chat
    def complete(self, messages, tools, on_delta=None):
        """One step of the conversation: returns a Reply with text and/or tool calls."""
        if self.mode == "native":
            try:
                return self._native(messages, tools, on_delta)
            except ProviderError as e:
                if not (self.auto and tools and not self.native_ok and e.status in (400, 404, 422, 500, 501)
                        and _about_tools(str(e))):
                    raise
                self.mode = "json"
                if self.on_mode_change:
                    self.on_mode_change("json", str(e))
        return self._json_mode(messages, tools, on_delta)

    def _body(self, messages):
        body = {"model": self.model, "messages": messages}
        if self.temperature is not None:
            body["temperature"] = self.temperature
        if self.max_tokens:
            body["max_tokens"] = self.max_tokens
        return body

    def _native(self, messages, tools, on_delta=None):
        body = self._body(messages)
        if tools:
            body["tools"] = tools
        msg = self._chat(body, on_delta)
        calls = []
        for c in msg["tool_calls"]:
            fn = c.get("function") or {}
            extra = c.get("extra_content") if isinstance(c.get("extra_content"), dict) else None
            calls.append(ToolCall(c.get("id") or _new_id(), fn.get("name") or "", _parse_args(fn.get("arguments")),
                                  extra))
        if calls:
            self.native_ok = True
        content = msg["content"]
        if not calls and tools and content.lstrip().startswith(_JSONISH):
            # a tool call written in the text (only when the answer starts with it, not an example inside prose)
            found = parse_json_reply(content, {t["function"]["name"] for t in tools})
            if found and found[0] == "tool":
                calls = [ToolCall(_new_id(), found[1], found[2])]
                content = ""
        return Reply(content=content, tool_calls=calls, usage=msg["usage"], mode="native",
                     shown=bool(msg.get("shown")) and bool(content))

    def _json_mode(self, messages, tools, on_delta=None):
        names = {t["function"]["name"] for t in tools or []}
        msg = self._chat(self._body(to_json_mode(messages, tools)), on_delta, show_content=False)
        content = msg["content"]
        found = parse_json_reply(content, names)
        if found and found[0] == "tool":
            return Reply(content="", tool_calls=[ToolCall(_new_id(), found[1], found[2])],
                         usage=msg["usage"], mode="json")
        if found and found[0] == "answer":
            content = found[1]
        return Reply(content=content, usage=msg["usage"], mode="json")


_JSONISH = ("{", "<tool_call>", "```", "[")


class _StreamState:
    """Accumulates the chunks of a streamed chat completion."""

    def __init__(self, on_delta, show_content):
        self.on_delta, self.show_content = on_delta or (lambda kind, text: None), show_content
        self.content, self.reasoning, self.calls, self.usage = [], [], {}, {}
        self.started = False
        self.decided = None          # None: not yet known whether the content is prose or a JSON tool call
        self.shown = 0               # characters of content already passed to on_delta
        self.in_think = False
        self.pending = ""

    def feed(self, chunk):
        self.started = True
        if chunk.get("usage"):
            self.usage = chunk["usage"]
        for choice in chunk.get("choices") or []:
            d = choice.get("delta") or choice.get("message") or {}
            r = d.get("reasoning") or d.get("reasoning_content")
            if isinstance(r, str) and r:
                self.reasoning.append(r)
                self.on_delta("reasoning", r)
            c = d.get("content")
            if isinstance(c, list):
                c = "".join(p.get("text", "") for p in c if isinstance(p, dict))
            if c:
                self._content(c)
            for tc in d.get("tool_calls") or []:
                i = tc.get("index", len(self.calls))
                slot = self.calls.setdefault(i, {"id": None, "name": "", "arguments": "", "extra": None})
                if tc.get("id"):
                    slot["id"] = tc["id"]
                if isinstance(tc.get("extra_content"), dict):     # Gemini's thought signature
                    slot["extra"] = tc["extra_content"]
                fn = tc.get("function") or {}
                if fn.get("name"):
                    slot["name"] += fn["name"]
                a = fn.get("arguments")
                if isinstance(a, dict):
                    slot["arguments"] = a
                elif isinstance(a, str) and isinstance(slot["arguments"], str):
                    slot["arguments"] += a

    def _content(self, c, final=False):
        # route <think>...</think> to the reasoning; a tag may be split across chunks, so a tail that could be the
        # start of a tag waits for the next chunk
        c = self.pending + c
        self.pending = ""
        while c:
            tag = "</think>" if self.in_think else "<think>"
            j = c.find(tag)
            if j < 0:
                keep = 0 if final else _partial_tag(c, tag)
                part, self.pending, c = c[:len(c) - keep], c[len(c) - keep:], ""
            else:
                part, c = c[:j], c[j + len(tag):]
            if part:
                if self.in_think:
                    self.reasoning.append(part)
                    self.on_delta("reasoning", part)
                else:
                    self.content.append(part)
            if j >= 0:
                self.in_think = not self.in_think
        self._show()

    def _show(self, final=False):
        text = "".join(self.content)
        if self.decided is None:
            head = text.lstrip()
            if head.startswith(_JSONISH):
                self.decided = "json"
            elif len(head) >= 12 or (final and head):
                self.decided = "prose"
        if self.decided == "prose" and self.show_content and len(text) > self.shown:
            self.on_delta("content", text[self.shown:] if self.shown else text.lstrip())
            self.shown = len(text)

    def result(self):
        if self.pending:
            self._content("", final=True)
        self._show(final=True)
        calls = [dict({"id": v["id"], "type": "function",
                       "function": {"name": v["name"], "arguments": v["arguments"]}},
                      **({"extra_content": v["extra"]} if v["extra"] else {}))
                 for _, v in sorted(self.calls.items())]
        return {"content": "".join(self.content).strip(), "reasoning": "".join(self.reasoning),
                "tool_calls": calls, "usage": self.usage, "shown": self.shown > 0}


def _partial_tag(text, tag):
    """Length of the longest end of ``text`` that is the beginning of ``tag``."""
    for n in range(min(len(tag) - 1, len(text)), 0, -1):
        if tag.startswith(text[-n:]):
            return n
    return 0


def split_think(text):
    """(text without <think>...</think> blocks, the reasoning inside them)."""
    if "<think>" not in (text or ""):
        return text or "", ""
    inner = "".join(re.findall(r"<think>(.*?)(?:</think>|$)", text, re.S))
    return re.sub(r"<think>.*?(?:</think>|$)", "", text, flags=re.S).strip(), inner


# ------------------------------------------------------------------ JSON mode
JSON_MODE_INSTRUCTIONS = """\
# How to use the tools
You cannot call tools natively. To use a tool, answer with ONLY one JSON object and nothing else:
{"tool": "<tool name>", "arguments": {<arguments>}}
You will then receive the result and can continue. When you have the final answer for the user, answer with:
{"answer": "<your answer>"}
(plain text without JSON is also taken as the final answer). One tool per message.

Tools (name: description; arguments as JSON schema):
"""


def to_json_mode(messages, tools):
    """Translate an OpenAI-format conversation for a model without native tool calling."""
    out = []
    spec = "\n".join(f"- {t['function']['name']}: {t['function']['description']}\n  arguments: "
                     f"{json.dumps(t['function']['parameters'], ensure_ascii=False)}" for t in tools or [])
    for m in messages:
        role = m.get("role")
        if role == "system":
            out.append({"role": "system", "content": m["content"] + ("\n\n" + JSON_MODE_INSTRUCTIONS + spec
                                                                       if tools else "")})
        elif role == "assistant" and m.get("tool_calls"):
            c = m["tool_calls"][0]["function"]
            args = c.get("arguments")
            try:
                args = json.loads(args) if isinstance(args, str) else args
            except json.JSONDecodeError:
                pass
            out.append({"role": "assistant", "content": json.dumps({"tool": c["name"], "arguments": args},
                                                                   ensure_ascii=False)})
        elif role == "tool":
            out.append({"role": "user", "content": f"Result of the tool {m.get('name', '')}:\n{m['content']}"})
        else:
            out.append({"role": role, "content": m.get("content") or ""})
    return _merge_same_role(out)


def _merge_same_role(msgs):
    """Some chat templates reject two consecutive messages with the same role."""
    out = []
    for m in msgs:
        if out and m["role"] == out[-1]["role"] and m["role"] in ("user", "assistant"):
            out[-1] = {"role": m["role"], "content": out[-1]["content"] + "\n\n" + m["content"]}
        else:
            out.append(dict(m))
    return out


def parse_json_reply(text, tool_names):
    """('tool', name, arguments), ('answer', text) or None, from the first suitable JSON object in ``text``."""
    if not text or "{" not in text:
        return None
    dec = json.JSONDecoder()
    i = text.find("{")
    while i != -1:
        try:
            obj, _ = dec.raw_decode(text[i:])
        except json.JSONDecodeError:
            i = text.find("{", i + 1)
            continue
        if isinstance(obj, dict):
            fn = obj.get("function")
            name = obj.get("tool") or obj.get("name") or (fn.get("name") if isinstance(fn, dict) else None)
            args = obj.get("arguments", obj.get("parameters", obj.get("args")))
            if args is None and isinstance(fn, dict):
                args = fn.get("arguments")
            if isinstance(name, str) and name in tool_names:
                return ("tool", name, _parse_args(args))
            if isinstance(obj.get("answer"), str) and len(obj) == 1:
                return ("answer", obj["answer"])
        i = text.find("{", i + 1)
    return None


# ------------------------------------------------------------------ helpers
def _new_id():
    return "call_" + uuid.uuid4().hex[:12]


def _parse_args(a):
    if a is None or a == "":
        return {}
    if isinstance(a, dict):
        return a
    if isinstance(a, str):
        try:
            v = json.loads(a)
            return v if isinstance(v, dict) else a
        except json.JSONDecodeError:
            return a
    return a


def _message(d):
    try:
        return d["choices"][0]["message"] or {}
    except (KeyError, IndexError, TypeError):
        raise ProviderError(f"unexpected answer: {json.dumps(d)[:300]}") from None


def _text(content):
    if isinstance(content, list):                       # list of parts
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return content or ""


def _retry_after(headers):
    """Seconds asked by a Retry-After header (capped at 60), or None."""
    try:
        v = float((headers or {}).get("Retry-After"))
    except (TypeError, ValueError):
        return None
    return min(max(v, 0.0), 60.0)


def _error_text(text):
    try:
        d = json.loads(text)
        if isinstance(d, list) and d:              # Gemini's compatibility layer wraps the error in a list
            d = d[0]
        e = d.get("error", d)
        return e.get("message", text) if isinstance(e, dict) else str(e)
    except (json.JSONDecodeError, AttributeError):
        return text


def _about_tools(msg):
    m = msg.lower()
    return any(w in m for w in ("tool", "function", "does not support"))
