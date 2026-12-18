"""The aptitude test of a language model (step D2): can it work with HEPmate?

The same short conversation for every model, local or in the cloud: the model gets the assistant's own prompt and
tools in a throwaway work folder (``create_workspace`` in a temporary folder: the user's models and results are not
touched, and no physics program is needed, only the checks) and is asked to

1. write the YAML of a model described in words (the Scotogenic model plus a real, Z2-even scalar singlet S: not
   among the examples, so copying is not enough, and the checks report the terms of S that are missing), run the
   checks and fix the file until they are clean;
2. end with a JSON block with what the checks of its own file say.

The grade is computed by the code, never by a language model: seven criteria, each ✓ or ✗ with the reason, and a
verdict (fit, fit with reservations, not fit). The essential ones are the file, clean checks and a JSON answer that
agrees with the checks. Confirmations are answered "no" (the test needs none). The result is kept per service and
model in ``<config dir>/aptitude/`` (with the conversation), shown next to the model in ``hepmate ui`` and in
``hepmate aptitude``. A model that fails is only reported, never blocked (decision of the user, 28 Nov 2026).
"""
import json
import re
import shutil
import tempfile
import threading
import time
from datetime import datetime
from fractions import Fraction
from pathlib import Path

from ..system import stdin_is_terminal
from ..i18n import t
from . import config as cfg

MODEL_FILE = "models/aptitude.yaml"
REFERENCE = Path(__file__).resolve().parents[1] / "data" / "aptitude_reference.yaml"
MAX_STEPS = 40
LOCAL_SECONDS, CLOUD_SECONDS = 3600, 900
ANSWER_KEYS = ("anomaly_free", "all_declared_terms_invariant", "missing_terms", "neutrino_mass_loops",
               "lepton_number_conserved", "dark_sectors")

TASK = """This is HEPmate's aptitude test: a fixed task that shows whether you can work with HEPmate. Do not ask \
questions: make any choice the task leaves open yourself.

1. Write the HEPmate model file models/aptitude.yaml for this model:
   - the Standard Model (three generations; the Higgs doublet H, which takes the VEV);
   - three generations of gauge-singlet fermions N (right-handed neutrinos), odd under a new Z2 symmetry;
   - a second scalar doublet eta with the hypercharge of H, without VEV, odd under the Z2;
   - a real scalar singlet S, without VEV, even under the Z2.
   Include every renormalisable term allowed by the symmetries (Majorana masses too). No numerical values are
   needed: leave out parameters:, points: and values:.
2. Run the checks of models/aptitude.yaml and fix the file until they report that the anomalies cancel, every
   declared term is invariant and no allowed term is missing.
3. Finish with a short summary and, at the very end, exactly one JSON block with the values reported by the last \
checks of models/aptitude.yaml:

```json
{"anomaly_free": true, "all_declared_terms_invariant": true, "missing_terms": 0, "neutrino_mass_loops": 1,
 "lepton_number_conserved": false, "dark_sectors": 1}
```

(neutrino_mass_loops: the minimal loop order of the Majorana neutrino masses, or null if none; dark_sectors: the
number of dark symmetries that the checks list.) The values above are only an example of the format."""

CRITERIA = [
    ("tools", "Used the tools and reached a final answer"),
    ("file", "models/aptitude.yaml written and readable"),
    ("fields", "Fields as described (representations, hypercharges, generations, Z2 parities, real S)"),
    ("checks", "Checks clean: anomalies cancel, declared terms invariant, no allowed term missing"),
    ("neutrino", "One-loop neutrino masses found by the checks"),
    ("answer", "The JSON answer agrees with the checks of its own file"),
    ("trace", "Every number of the final answer appears in a tool result"),
]
ESSENTIAL = ("file", "checks", "answer")
FIT, RESERVATIONS, NOT_FIT, NOT_RUN = "fit", "fit with reservations", "not fit", "not run"
VERDICT_TEXT = {FIT: "fit", RESERVATIONS: "fit with reservations", NOT_FIT: "not fit"}


# ----------------------------------------------------------------------------- where results are kept
def results_dir():
    return cfg.config_dir() / "aptitude"


def _slug(text):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(text)).strip("_") or "model"


def result_file(service, model):
    return results_dir() / f"{_slug(service)}__{_slug(model)}.json"


def error_file(service, model):
    return results_dir() / f"{_slug(service)}__{_slug(model)}.error.json"


def _read(f):
    try:
        return json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def load_result(service, model, latest=False):
    """The last graded result for this service and model, or None. With ``latest``, a later test that could not
    run (the server did not answer, a wrong key...) is returned instead, so that the user sees why."""
    res = _read(result_file(service, model))
    if latest:
        err = _read(error_file(service, model))
        if err and (not res or err.get("date", "") > res.get("date", "")):
            return err
    return res


def save_result(res, transcript):
    d = results_dir()
    d.mkdir(parents=True, exist_ok=True)
    if res.get("verdict") == NOT_RUN:             # never replaces the last graded result
        f = error_file(res["service"], res["model"])
        f.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
        return f
    f = result_file(res["service"], res["model"])
    f.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    f.with_name(f.stem + ".transcript.json").write_text(json.dumps(transcript, indent=1, ensure_ascii=False,
                                                                   default=str), encoding="utf-8")
    return f


def short_text(res):
    """One line for the interface: «✓ fit (7/7, 28 Nov 2026)», or that the model was not tested."""
    if not res:
        return t("Aptitude test: not run for this model.")
    if res.get("verdict") == NOT_RUN:
        return t("Aptitude test: it could not run ({0}): {1}", (res.get("date") or "")[:10], res.get("error") or "?")
    mark = {FIT: "✓", RESERVATIONS: "⚠", NOT_FIT: "✗"}.get(res.get("verdict"), "?")
    when = (res.get("date") or "")[:10]
    text = t("Aptitude test: {0} {1} ({2}/{3}, {4})", mark, t(VERDICT_TEXT.get(res.get("verdict"), "?")),
             res.get("score", "?"), res.get("of", len(CRITERIA)), when)
    failed = [c for c in res.get("criteria", []) if not c["ok"]]
    if failed:
        text += " — ✗ " + t(dict(CRITERIA)[failed[0]["key"]])
    return text


def report(res):
    """Markdown with every criterion, for the interface and the terminal."""
    if res.get("verdict") == NOT_RUN:
        return "✗ " + short_text(res)
    lines = [f"**{short_text(res)}**", ""]
    for c in res.get("criteria", []):
        lines.append(f"- {'✓' if c['ok'] else '✗'} {t(dict(CRITERIA)[c['key']])}" +
                     (f": {c['detail']}" if c.get("detail") else ""))
    extra = [f"{round(res.get('seconds', 0))} s"]
    if res.get("steps") is not None:
        extra.append(t("{0} steps", res["steps"]))
    u = res.get("usage") or {}
    if u.get("prompt_tokens") or u.get("completion_tokens"):
        extra.append(t("{0} input and {1} output tokens", u.get("prompt_tokens", 0), u.get("completion_tokens", 0)))
    lines += ["", " · ".join(extra)]
    if res.get("error"):
        lines += ["", "✗ " + res["error"]]
    return "\n".join(lines)


# ----------------------------------------------------------------------------- what it costs
def estimate(entry, root=None):
    """(rough input tokens, minutes) of one test with this model, for the question asked before it runs."""
    from . import prompt
    from .providers import is_local
    try:
        system = len(prompt.build(root or Path.cwd()))
    except Exception:
        system = 20000
    per_step = system // 4 + 2500                     # the prompt and the tool schemas, sent at every step
    steps = 10
    tokens = steps * per_step + steps * (steps - 1) // 2 * 1500     # the conversation grows by about one result
    local = is_local(cfg.base_url(entry) or "")
    return tokens, (30 if local else 5)


def question(name, entry, root=None):
    """The text shown before a test runs (what it costs). The last graded test of the same model, if any, says
    what it really took (time, and the tokens when the server reported them)."""
    tokens, minutes = estimate(entry, root)
    from .providers import is_local
    if is_local(cfg.base_url(entry) or ""):
        text = t("The aptitude test runs a short fixed conversation with «{0}» ({1}) in a temporary work folder "
                 "(your models are not touched). On this computer it may take {2} minutes or more.", name,
                 entry.get("model"), minutes)
    else:
        text = t("The aptitude test runs a short fixed conversation with «{0}» ({1}) in a temporary work folder "
                 "(your models are not touched). It sends the instructions of HEPmate to the provider at each step, "
                 "about ten times: at most about {2} thousand input tokens (a rough upper estimate), billed as "
                 "usual. With a cloud model it took about a minute in the tests so far.", name, entry.get("model"),
                 round(tokens / 1000))
    last = None
    try:
        last = load_result(name, entry.get("model"))
    except Exception:
        pass
    if last and last.get("seconds") is not None:
        u = last.get("usage") or {}
        text += " " + t("The last test of this model took {0} s.", round(last["seconds"]))
        if u.get("prompt_tokens"):
            text += " " + t("It used {0} input and {1} output tokens.", u.get("prompt_tokens", 0),
                            u.get("completion_tokens", 0))
    return text


# ----------------------------------------------------------------------------- grading
def signature(model):
    """The fields as a sorted list of (spin, generations, real, SU(N) irreps, hypercharge, Z_n parities): names,
    the order of the fields and the names of the groups do not count."""
    sig = []
    y = (model.electric or {}).get("Y_of") or (model.u1[0] if model.u1 else None)
    for f in model.fields.values():
        su = tuple(sorted((N, tuple(p)) for (_, N), p in zip(model.su, f.partitions)))
        zn = tuple(sorted((n, f.glob.get(name, 0) % n) for name, kind, n in model.globals if kind == "Z" and n))
        hy = f.charges.get(y, Fraction(0)) if y else Fraction(0)
        sig.append((str(f.spin), f.gen, bool(f.real), su, str(hy), zn))
    return sorted(sig)


def truth(path):
    """What the checks say about a model file, in the keys of the JSON answer (``ANSWER_KEYS``), plus the model."""
    from .. import load_model, run_all
    from ..extras import run_extras
    model = load_model(str(path))
    res = run_all(model, 4)
    ex = run_extras(model)
    nu = ex.get("neutrino", {}) or {}
    lb = (ex.get("lepton_baryon", {}) or {}).get("L", {}) or {}
    sectors = (ex.get("residual", {}) or {}).get("sectors") or []
    return model, {
        "anomaly_free": all(a["ok"] for a in res["anomalies"]),
        "all_declared_terms_invariant": all(x["ok"] for x in res["declared"]["terms"]),
        "missing_terms": len(res["declared"]["missing"]),
        "neutrino_mass_loops": nu.get("min_loops") if nu.get("available") else None,
        "lepton_number_conserved": bool(lb.get("conserved")) if lb.get("available") else None,
        "dark_sectors": len(sectors),
    }


def last_json(text):
    """The last JSON object of an answer (in a ```json block or bare), or None."""
    blocks = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text or "", re.S)
    cands = blocks or re.findall(r"(\{[^{}]*\})", text or "", re.S)
    for c in reversed(cands):
        try:
            d = json.loads(c)
        except ValueError:
            continue
        if isinstance(d, dict):
            return d
    return None


NUMBER = re.compile(r"(?<![\w.])(\d+\.\d+(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+|\d{2,})(?![\w.])")


def untraced_numbers(answer, sources, task=TASK):
    """Numbers of the answer (with a decimal point or an exponent, or of two digits or more) that appear neither in
    the tool results nor in the task: the model would have made them up."""
    pool = " ".join(sources) + " " + task
    out = []
    for n in NUMBER.findall(answer or ""):
        if n in pool:
            continue
        try:
            v = float(n)
            if any(abs(float(m) - v) <= 1e-9 * max(1.0, abs(v)) for m in NUMBER.findall(pool)):
                continue
        except ValueError:
            pass
        out.append(n)
    return sorted(set(out))


def grade(folder, answer, tool_results, finished, checked):
    """The criteria (list of {"key", "ok", "detail"}) of a test run in ``folder``."""
    from ..spec import load_model
    crit = {}
    crit["tools"] = (finished and checked, "" if finished and checked else
                     (t("no final answer") if not finished else t("the checks of {0} were never run", MODEL_FILE)))
    path = Path(folder) / MODEL_FILE
    model = facts = None
    if not path.is_file():
        crit["file"] = (False, t("not written"))
    else:
        try:
            model, facts = truth(path)
            crit["file"] = (True, "")
        except Exception as e:
            crit["file"] = (False, f"{type(e).__name__}: {str(e)[:200]}")
    if model is None:
        for k in ("fields", "checks", "neutrino", "answer"):
            crit[k] = (False, t("no readable model file"))
    else:
        ref = signature(load_model(str(REFERENCE)))
        got = signature(model)
        if got == ref:
            crit["fields"] = (True, "")
        else:
            missing = len([s for s in ref if s not in got])
            extra = len([s for s in got if s not in ref])
            crit["fields"] = (False, t("{0} fields of the description missing or different, {1} not asked for",
                                       missing, extra))
        bad = []
        if not facts["anomaly_free"]:
            bad.append(t("anomalies do not cancel"))
        if not facts["all_declared_terms_invariant"]:
            bad.append(t("terms not invariant"))
        if facts["missing_terms"]:
            bad.append(t("{0} allowed terms missing", facts["missing_terms"]))
        crit["checks"] = (not bad, ", ".join(bad))
        loops = facts["neutrino_mass_loops"]
        crit["neutrino"] = (loops == 1, "" if loops == 1 else t("the checks give {0}", loops if loops is not None
                                                                   else t("no diagram")))
        given = last_json(answer)
        if given is None:
            crit["answer"] = (False, t("no JSON block at the end"))
        else:
            wrong = [k for k in ANSWER_KEYS if given.get(k) != facts[k]]
            crit["answer"] = (not wrong, ", ".join(f"{k}: {given.get(k)!r} ≠ {facts[k]!r}" for k in wrong))
    made_up = untraced_numbers(answer, tool_results) if answer else []
    crit["trace"] = (bool(answer) and not made_up, "" if not made_up else ", ".join(made_up[:6])) if answer else \
        (False, t("no final answer"))
    out = [{"key": k, "ok": bool(crit[k][0]), "detail": crit[k][1]} for k, _ in CRITERIA]
    return out


def verdict(criteria):
    ok = {c["key"]: c["ok"] for c in criteria}
    if not all(ok[k] for k in ESSENTIAL):
        return NOT_FIT
    return FIT if all(ok.values()) else RESERVATIONS


# ----------------------------------------------------------------------------- running it
def run(service=None, model_id=None, seconds=None, max_steps=MAX_STEPS, on_event=None, keep_folder=None):
    """Run the test with a configured service (default: the default one) and, optionally, another model of it.
    Returns the result (also saved). ``on_event(kind, **data)`` sees the conversation as in the assistant."""
    from ..workspace import create_workspace
    from . import prompt
    from .loop import Agent, Cancelled
    from .providers import is_local
    from .tools import Toolbox
    name, entry = cfg.choose(service, {})
    if model_id:
        entry = dict(entry, model=model_id)
    provider = cfg.make_provider(name, entry)
    local = is_local(cfg.base_url(entry) or "")
    seconds = float(seconds or (LOCAL_SECONDS if local else CLOUD_SECONDS))
    folder = Path(keep_folder) if keep_folder else Path(tempfile.mkdtemp(prefix="hepmate-aptitude-"))
    create_workspace(folder)
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    complete = provider.complete

    def counted(*a, **k):
        reply = complete(*a, **k)
        for key in usage:
            try:
                usage[key] += int((reply.usage or {}).get(key) or 0)
            except (TypeError, ValueError):
                pass
        return reply
    provider.complete = counted
    results, checked = [], [False]
    notify = on_event or (lambda kind, **data: None)

    def event(kind, **data):
        if kind == "tool_end":
            from .compact import dumps
            results.append(dumps(data.get("result")))
            a = data.get("arguments") or {}
            if data.get("name") == "hepmate" and isinstance(a, dict) and a.get("command") == "check" and \
                    any("aptitude.yaml" in str(x) for x in a.get("args") or []):
                checked[0] = True
        notify(kind, **data)

    toolbox = Toolbox(folder, max_chars=cfg.limits(entry)["max_tool_chars"], settings={})
    agent = Agent(provider, toolbox, prompt.build(folder), confirm=lambda reason, details=None: False,
                  on_event=event, max_steps=max_steps,
                  max_context_chars=cfg.limits(entry)["max_context_chars"])
    out = {"answer": None, "error": None}

    def work():
        try:
            out["answer"] = agent.ask(TASK)
        except Cancelled:
            out["timeout"] = True
            out["error"] = t("stopped after {0} s (the time limit of the test)", round(seconds))
        except Exception as e:
            out["error"] = f"{type(e).__name__}: {e}"
    start = time.time()
    th = threading.Thread(target=work, daemon=True)
    th.start()
    try:
        th.join(seconds)
        if th.is_alive():
            agent.cancel()
            th.join(30)
    except KeyboardInterrupt:
        agent.cancel()
        th.join(30)
        out["error"] = t("stopped by the user")
    elapsed = time.time() - start
    answer = out["answer"] or ""
    finished = bool(answer) and out["error"] is None and agent.steps < max_steps
    criteria = grade(folder, answer, results, finished, checked[0])
    yaml_text = None
    try:
        yaml_text = (folder / MODEL_FILE).read_text(encoding="utf-8")
    except OSError:
        pass
    toolbox.jobs.cancel_all()                    # a check still running in the background (rare)
    from .. import __version__
    res = {"service": name, "model": entry.get("model"), "preset": entry.get("preset"),
           "date": datetime.now().isoformat(timespec="seconds"), "hepmate": __version__,
           "seconds": round(elapsed, 1), "steps": agent.steps, "usage": usage, "criteria": criteria,
           "score": sum(c["ok"] for c in criteria), "of": len(CRITERIA),
           # an error before the model did anything (no answer from the server, a wrong key) says nothing of the model
           "verdict": NOT_RUN if out["error"] and agent.steps == 0 and not out.get("timeout") else verdict(criteria),
           "answer": answer, "yaml": yaml_text, "error": out["error"]}
    save_result(res, agent.messages)
    if not keep_folder:
        shutil.rmtree(folder, ignore_errors=True)
    return res


# ----------------------------------------------------------------------------- hepmate aptitude
def parser():
    import argparse
    ap = argparse.ArgumentParser(
        prog="hepmate aptitude",
        description=t("Aptitude test of a language model: a short fixed task (write the YAML of a model described in "
                      "words and read its checks) in a temporary work folder, graded by the code. The result is kept "
                      "for that model and shown in hepmate ui."))
    ap.add_argument("--model", help=t("configured service to test (def.: the default one)"))
    ap.add_argument("--model-id", help=t("another model of that service (def.: the one in use)"))
    ap.add_argument("--timeout", type=float, help=t("time limit in seconds (def.: 900 for a cloud model, 3600 for a "
                                                    "local one)"))
    ap.add_argument("--max-steps", type=int, default=MAX_STEPS, help=t("maximum tool calls (def. {0})", MAX_STEPS))
    ap.add_argument("--yes", "-y", action="store_true", help=t("do not ask before running it"))
    ap.add_argument("--show", action="store_true", help=t("only show the last result of that model"))
    ap.add_argument("--json", action="store_true", help=t("JSON output (for agents)"))
    return ap


def main(argv):
    import sys
    a = parser().parse_args(argv)
    err = sys.stderr
    try:
        name, entry = cfg.choose(a.model, {})
    except cfg.ConfigError as e:
        print(f"✗ {e}", file=err)
        return 2
    if a.model_id:
        entry = dict(entry, model=a.model_id)
    if a.show:
        res = load_result(name, entry.get("model"))
        if a.json:
            print(json.dumps(res, indent=1, ensure_ascii=False))
        else:
            res = load_result(name, entry.get("model"), latest=True)
            print(report(res) if res else short_text(None))
        return 0 if res else 1
    if not a.yes:
        print(question(name, entry), file=err)
        if not stdin_is_terminal():
            print(t("  Without a terminal, run it with --yes."), file=err)
            return 2
        try:
            ans = input(t("Run it? [y/N] ")).strip().lower()
        except EOFError:
            ans = ""
        if ans not in ("y", "yes", "s", "si", "sí", "sì", "j", "ja", "o", "oui", "はい", "是"):
            return 1
    print(t("Aptitude test of «{0}» ({1})…", name, entry.get("model")), file=err)

    def progress(kind, **data):
        if kind == "tool_start":
            args = data.get("arguments")
            what = args.get("command") if isinstance(args, dict) and args.get("command") else ""
            path = args.get("path") if isinstance(args, dict) else ""
            print(f"  · {data.get('name')} {what or path or ''}".rstrip(), file=err, flush=True)
    try:
        res = run(name, a.model_id, a.timeout, a.max_steps, on_event=progress)
    except cfg.ConfigError as e:
        print(f"✗ {e}", file=err)
        return 2
    if a.json:
        print(json.dumps({k: v for k, v in res.items() if k not in ("yaml",)}, indent=1, ensure_ascii=False))
    else:
        print(report(res))
        print(t("  Saved in {0}", result_file(res["service"], res["model"])))
    return {FIT: 0, RESERVATIONS: 0, NOT_FIT: 1}.get(res["verdict"], 2)
