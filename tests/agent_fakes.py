"""A fake OpenAI-compatible chat server for the assistant tests (standard library only).

``FakeLLM(script)`` answers ``POST /v1/chat/completions`` with the next entry of ``script``:

* ``("tool", name, arguments)``: a native tool call; ``("tool", name, arguments, extra)`` adds
  ``extra_content: extra`` to the call (as Gemini does with its thought signatures);
* ``("text", content)``: a plain answer (also used for JSON-mode replies, written as text);
* ``("think", reasoning, content)``: an answer with reasoning in the ``reasoning`` field;
* ``("status", code, message)``: an HTTP error;
* ``("raw", code, body, headers)``: any HTTP answer, ``body`` serialised as JSON (e.g. Gemini's error list);
* a callable ``f(body) -> entry``: decided from the request.

Every request body is kept in ``requests``. ``reject_tools=True`` answers 400 to any request with ``tools`` (a
model without native tool calling). A request with ``"stream": true`` is answered with server-sent events, the text
in pieces of a few characters and the tool arguments in two halves, as real servers do; ``delay`` seconds pass
before the first byte.
"""
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeLLM:
    def __init__(self, script, reject_tools=False, key=None, delay=0):
        self.script, self.reject_tools, self.key, self.delay = list(script), reject_tools, key, delay
        self.requests, self.headers = [], []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj, headers=None):
                data = json.dumps(obj).encode()
                self.send_response(code)
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path.endswith("/models"):
                    self._send(200, {"data": [{"id": "fake-model"}, {"id": "other"}]})
                else:
                    self._send(404, {"error": {"message": "not found"}})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(body)
                outer.headers.append(dict(self.headers))
                if outer.key and self.headers.get("Authorization") != f"Bearer {outer.key}":
                    return self._send(401, {"error": {"message": "invalid key"}})
                if outer.reject_tools and body.get("tools"):
                    return self._send(400, {"error": {"message": "this model does not support tools"}})
                entry = outer.script.pop(0) if outer.script else ("text", "(script finished)")
                if callable(entry):
                    entry = entry(body)
                if entry[0] == "status":
                    return self._send(entry[1], {"error": {"message": entry[2]}})
                if entry[0] == "raw":
                    return self._send(entry[1], entry[2], entry[3] if len(entry) > 3 else None)
                if outer.delay:
                    time.sleep(outer.delay)
                if body.get("stream"):
                    return self._stream(entry)
                if entry[0] == "think":
                    msg = {"role": "assistant", "content": entry[2], "reasoning": entry[1]}
                elif entry[0] == "tool":
                    msg = {"role": "assistant", "content": None,
                           "tool_calls": [dict({"id": f"call_{len(outer.requests)}", "type": "function",
                                                "function": {"name": entry[1], "arguments": json.dumps(entry[2])}},
                                               **({"extra_content": entry[3]} if len(entry) > 3 else {}))]}
                else:
                    msg = {"role": "assistant", "content": entry[1]}
                self._send(200, {"id": "x", "object": "chat.completion", "model": body.get("model"),
                                 "choices": [{"index": 0, "message": msg, "finish_reason": "stop"}],
                                 "usage": {"prompt_tokens": 1, "completion_tokens": 1}})

            def _stream(self, entry):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()

                def send(delta):
                    chunk = {"id": "x", "object": "chat.completion.chunk",
                             "choices": [{"index": 0, "delta": delta, "finish_reason": None}]}
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                    self.wfile.flush()

                send({"role": "assistant"})
                if entry[0] == "tool":
                    args = json.dumps(entry[2])
                    half = len(args) // 2
                    send({"tool_calls": [dict({"index": 0, "id": f"call_{len(outer.requests)}", "type": "function",
                                               "function": {"name": entry[1], "arguments": args[:half]}},
                                              **({"extra_content": entry[3]} if len(entry) > 3 else {}))]})
                    send({"tool_calls": [{"index": 0, "function": {"arguments": args[half:]}}]})
                else:
                    if entry[0] == "think":
                        for i in range(0, len(entry[1]), 7):
                            send({"reasoning": entry[1][i:i + 7]})
                    text = entry[-1]
                    for i in range(0, len(text), 5):
                        send({"content": text[i:i + 5]})
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()

    def tool_results(self, i=-1):
        """The tool messages (parsed JSON) of request ``i``."""
        out = []
        for m in self.requests[i]["messages"]:
            if m["role"] == "tool":
                out.append(json.loads(m["content"]))
        return out
