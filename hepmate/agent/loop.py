"""The agent loop: send the conversation and the tools to the model, run the tools it asks for, repeat.

It is deliberately plain (no agent framework): one conversation in the OpenAI message format, a step limit per
user message, and trimming of old tool results when the conversation outgrows the model's context. A model that makes many tool
calls without a word to the user gets a reminder in the last tool result (``SILENT_NOTE``; 9 Dec 2026: the assistant
read documentation for a quarter of an hour without saying that it would not run the scan it was asked for). Trimming never
removes a message of the user (9 Dec 2026: with the whole oldest exchanges removed, the assistant forgot the user's
instructions during long scans), and at the step limit the model is asked once more, without tools, to say where it
stands. The front end
(terminal or interface) sees what happens through ``on_event(kind, **data)`` and answers confirmations through
``confirm(reason, details) -> bool``. An interface stops a turn with ``cancel()`` (from another thread): ``ask``
then raises ``Cancelled`` at the next piece of the model's answer, before the next step or tool, or while a tool
waits for a command (the command itself keeps running as a background job).
"""
import json
import threading

from .compact import dumps
from .tools import Context

KEEP_TOOL_RESULTS = 4          # the latest tool results are never shortened
STOPPED = "[stopped by the user]"
STEPS_REMOVED = "[the tool calls of this request were removed to save space; their results are in the files]"
ANSWER_CUT = 600               # characters kept of an old answer when even the collapsed exchanges do not fit
SILENT_STEPS = 6               # model steps with tool calls and no word to the user before the reminder below
SILENT_NOTE = ("[automatic note] You have made {0} tool calls in a row without writing to the user, who cannot see "
               "what you are doing. Before any other tool call, tell the user in one or two sentences what you are "
               "doing and whether the calculation they asked for is already running (with its job number) or not, "
               "and why. If something they asked for cannot be done under the rules, say so now.")
STEP_LIMIT_NOTE = ("[automatic message] You have used the {0} steps allowed for one message. Do not call any tool "
                   "now: tell the user briefly what you did, what is still running in the background (with its job "
                   "number) and what remains to do, so that they can ask you to continue.")


class Cancelled(Exception):
    """The user stopped the assistant in the middle of a turn."""


class Agent:
    def __init__(self, provider, toolbox, system, confirm=None, on_event=None, max_steps=25,
                 max_context_chars=60000):
        self.provider, self.toolbox, self.system = provider, toolbox, system
        self.confirm = confirm or (lambda reason, details=None: False)
        self.on_event = on_event or (lambda kind, **data: None)
        self.max_steps, self.max_context_chars = max_steps, max_context_chars
        self.messages = [{"role": "system", "content": system}]
        self.steps = 0
        self.last_shown = False      # the last answer was already shown to the user while it was streamed
        self.cancel_event = threading.Event()

    def cancel(self):
        """Stop the running turn (thread-safe); a no-op between turns."""
        self.cancel_event.set()
        abort = getattr(self.provider, "abort", None)
        if abort:
            abort()                  # also closes a request the model is still working on

    def _check(self):
        if self.cancel_event.is_set():
            raise Cancelled()

    def _delta(self, part, text):
        self._check()
        self.on_event("delta", part=part, text=text)

    def reset(self):
        self.messages = [{"role": "system", "content": self.system}]

    def ask(self, text):
        """Process one user message; returns the final answer (tool calls happen on the way). Raises Cancelled
        if ``cancel()`` is called meanwhile; the conversation is then left consistent for the next message."""
        self.cancel_event.clear()
        rearm = getattr(self.provider, "rearm", None)
        if rearm:
            rearm()
        self.repair()
        self.messages.append({"role": "user", "content": text})
        try:
            return self._turn()
        except Cancelled:
            self.repair()
            self.messages.append({"role": "assistant", "content": STOPPED})
            self.last_shown = False
            raise

    def _turn(self):
        ctx = Context(confirm=self.confirm, cancelled=self.cancel_event)
        tools = self.toolbox.schemas()
        silent = 0                   # steps with tool calls since the model last wrote to the user
        for step in range(self.max_steps):
            self._check()
            self.trim()
            self.on_event("model", step=step)
            try:
                reply = self.provider.complete(self.messages, tools, on_delta=self._delta)
            except Exception as e:
                if self.cancel_event.is_set():
                    raise Cancelled() from None       # the request was closed by Stop
                raise
            self._check()
            self.steps += 1
            self.on_event("model_done", shown=reply.shown)
            if not reply.tool_calls:
                answer = (reply.content or "").strip()
                self.messages.append({"role": "assistant", "content": answer})
                self.last_shown = reply.shown
                return answer
            self.messages.append({
                "role": "assistant", "content": reply.content or None,
                "tool_calls": [dict({"id": c.id, "type": "function",
                                     "function": {"name": c.name,
                                                  "arguments": c.arguments if isinstance(c.arguments, str)
                                                  else json.dumps(c.arguments, ensure_ascii=False)}},
                                    # sent back as received (Gemini rejects a call without its thought signature)
                                    **({"extra_content": c.extra} if getattr(c, "extra", None) else {}))
                               for c in reply.tool_calls]})
            if reply.content and reply.content.strip() and not reply.shown:
                self.on_event("text", text=reply.content.strip())
            silent = 0 if reply.content and reply.content.strip() else silent + 1
            for c in reply.tool_calls:
                self._check()
                self.on_event("tool_start", name=c.name, arguments=c.arguments)
                if isinstance(c.arguments, str):
                    result = {"error": f"the arguments are not valid JSON: {c.arguments[:200]}"}
                else:
                    result = self.toolbox.call(c.name, dict(c.arguments), ctx)
                self.on_event("tool_end", name=c.name, arguments=c.arguments, result=result)
                self.messages.append({"role": "tool", "tool_call_id": c.id, "name": c.name, "content": dumps(result)})
            if silent >= SILENT_STEPS:           # the note rides on the last result: valid for every provider
                self.messages[-1]["content"] += "\n" + SILENT_NOTE.format(silent)
                self.on_event("silent_note", steps=silent)
                silent = 0
        self.on_event("step_limit", steps=self.max_steps)
        return self._wrap_up()

    def _wrap_up(self):
        """At the step limit: one more call without tools, so that the model tells the user where it stands; the
        fixed note if that fails."""
        self.messages.append({"role": "user", "content": STEP_LIMIT_NOTE.format(self.max_steps)})
        try:
            self._check()
            self.trim()
            self.on_event("model", step=self.max_steps)
            reply = self.provider.complete(self.messages, [], on_delta=self._delta)
            self._check()
            self.steps += 1
            self.on_event("model_done", shown=reply.shown)
            answer = (reply.content or "").strip()
            if answer and not reply.tool_calls:
                self.messages.append({"role": "assistant", "content": answer})
                self.last_shown = reply.shown
                return answer
        except Cancelled:
            raise
        except Exception:
            if self.cancel_event.is_set():
                raise Cancelled() from None
        note = (f"I stopped after {self.max_steps} steps without a final answer. Running jobs continue in the "
                "background; ask me to continue or to check them.")
        self.messages.append({"role": "assistant", "content": note})
        self.last_shown = False
        return note

    def repair(self):
        """After an interruption, give every tool call without a result an error result (the servers reject a
        conversation with unanswered tool calls)."""
        fixed, i = [], 0
        while i < len(self.messages):
            m = self.messages[i]
            fixed.append(m)
            i += 1
            if m["role"] == "assistant" and m.get("tool_calls"):
                answered = set()
                while i < len(self.messages) and self.messages[i]["role"] == "tool":
                    answered.add(self.messages[i].get("tool_call_id"))
                    fixed.append(self.messages[i])
                    i += 1
                for c in m["tool_calls"]:
                    if c["id"] not in answered:
                        fixed.append({"role": "tool", "tool_call_id": c["id"], "name": c["function"]["name"],
                                      "content": dumps({"error": "interrupted by the user before it ran"})})
        self.messages = fixed

    # ------------------------------------------------------------------ context
    def size(self):
        return sum(len(dumps(m)) for m in self.messages)

    def trim(self):
        """Make the conversation fit in ``max_context_chars`` without ever removing a message of the user: shorten
        old tool results, then replace the tool calls of the oldest requests by their final answer, then shorten
        old answers, then drop old answers. The request being answered is never touched beyond its old results."""
        if self.size() <= self.max_context_chars:
            return
        tool_idx = [i for i, m in enumerate(self.messages) if m["role"] == "tool"]
        for i in tool_idx[:-KEEP_TOOL_RESULTS]:
            c = self.messages[i]["content"]
            if len(c) > 400:
                self.messages[i] = {**self.messages[i],
                                    "content": c[:400] + "…[older result shortened; run the tool again if needed]"}
        # the earlier requests: [user, (assistant with tool calls, tool...)*, assistant answer] -> [user, answer]
        k = 0
        while self.size() > self.max_context_chars:
            users = [i for i, m in enumerate(self.messages) if m["role"] == "user"]
            if k >= len(users) - 1:
                break
            a, b = users[k] + 1, users[k + 1]
            part = self.messages[a:b]
            if any(m["role"] == "tool" or m.get("tool_calls") for m in part):
                answers = [m for m in part if m["role"] == "assistant" and not m.get("tool_calls")]
                keep = answers[-1:] or [{"role": "assistant", "content": STEPS_REMOVED}]
                self.messages[a:b] = keep
                self.on_event("trimmed")
            k += 1
        for cut in (ANSWER_CUT, 0):                       # then shorten, then drop, the old answers
            if self.size() <= self.max_context_chars:
                return
            users = [i for i, m in enumerate(self.messages) if m["role"] == "user"]
            last = users[-1] if users else len(self.messages)
            for i in range(len(self.messages)):
                if i >= last or self.size() <= self.max_context_chars:
                    break
                m = self.messages[i]
                if m["role"] == "assistant" and not m.get("tool_calls") and len(m.get("content") or "") > cut:
                    c = m.get("content") or ""
                    self.messages[i] = {**m, "content": (c[:cut] + "…[answer shortened]") if cut else
                                        "[earlier answer removed to save space]"}
                    self.on_event("trimmed")
