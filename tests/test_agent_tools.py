"""The assistant's tool layer: confinement of files, jobs, compaction and the hepmate tool (with the real CLI)."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

from hepmate.agent import STATE_DIR
from hepmate.agent.compact import compact, dumps
from hepmate.agent.files import CONFIRM, FREE, READ_ONLY, AccessError, WorkFolder
from hepmate.agent.jobs import JobManager
from hepmate.agent.tools import Context, Toolbox

REPO = Path(__file__).resolve().parents[1]
SCOTO = REPO / "examples" / "scotogenic.yaml"


@pytest.fixture(autouse=True)
def english():
    """The texts shown to the user follow the interface language (the confirmations since step C2)."""
    from hepmate import i18n
    i18n.set_language("en")


@pytest.fixture
def work(tmp_path):
    """A work folder like the user's: models/, results/, tools/ and a checkout of the repository inside."""
    w = tmp_path / "work"
    for d in ("models", "results/Scoto/spheno", "tools/SARAH/Models", "hepmate/docs"):
        (w / d).mkdir(parents=True)
    (w / "workspace.yaml").write_text("sarah: tools/SARAH\n", encoding="utf-8")
    (w / "results/Scoto/spheno/summary.json").write_text('{"ok": true}', encoding="utf-8")
    (w / "tools/SARAH/Models/a.m").write_text("(* model *)\n", encoding="utf-8")
    (w / "hepmate/README.md").write_text("repo\n", encoding="utf-8")       # a folder named hepmate, no __init__
    (w / "models/scoto.yaml").write_text(SCOTO.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside\n", encoding="utf-8")
    return w


def yes(reason, details=None):
    return True


def no(reason, details=None):
    return False


# ------------------------------------------------------------------ files
def test_zones(work):
    wf = WorkFolder(work)
    assert wf.zone("models/x.yaml") == FREE
    assert wf.zone("tools/SARAH/Models/a.m") == CONFIRM and wf.zone("workspace.yaml") == CONFIRM
    for p in ("results/Scoto/spheno/summary.json", "hepmate/README.md", f"{STATE_DIR}/x", ".", "models",
              "tools", "new.txt"):
        assert wf.zone(p) == READ_ONLY, p


@pytest.mark.parametrize("path", ["../secret.txt", "models/../../secret.txt", "/etc/passwd", "~/x",
                                  "models/../../work2/x"])
def test_paths_outside_are_refused(work, path):
    wf = WorkFolder(work)
    with pytest.raises(AccessError, match="outside the work folder"):
        wf.resolve(path)


def test_dotdot_that_stays_inside_is_fine(work):
    wf = WorkFolder(work)
    assert wf.resolve("results/../models/scoto.yaml") == (work / "models/scoto.yaml").resolve()
    assert wf.zone("results/../models/new.yaml") == FREE


def test_symbolic_links_are_resolved(work, tmp_path):
    wf = WorkFolder(work)
    os.symlink(tmp_path / "secret.txt", work / "models/link.yaml")          # file link to outside
    os.symlink(tmp_path, work / "models/outdir")                            # folder link to outside
    os.symlink(work / "results", work / "models/res")                    # link into a read-only zone
    with pytest.raises(AccessError, match="outside"):
        wf.read("models/link.yaml")
    with pytest.raises(AccessError, match="outside"):
        wf.plan_write("models/outdir/new.yaml", "x")
    with pytest.raises(AccessError, match="read-only"):
        wf.plan_write("models/res/Scoto/new.txt", "x")
    assert (tmp_path / "secret.txt").read_text(encoding="utf-8") == "outside\n"


def test_write_edit_backup_and_diff(work):
    wf = WorkFolder(work)
    r = wf.apply(wf.plan_write("models/new.yaml", "a: 1\n"))
    assert r["created"] and "backup" not in r and "+a: 1" in r["diff"]
    r = wf.apply(wf.plan_edit("models/new.yaml", "a: 1", "a: 2"))
    assert not r["created"] and "-a: 1" in r["diff"] and "+a: 2" in r["diff"]
    backup = work / r["backup"]
    assert backup.read_text(encoding="utf-8") == "a: 1\n" and backup.is_relative_to(work / STATE_DIR / "backups")
    assert (work / "models/new.yaml").read_text(encoding="utf-8") == "a: 2\n"
    with pytest.raises(AccessError, match="occurs 2 times"):
        wf.plan_edit("models/scoto.yaml", "type: SU", "type: XX")
    with pytest.raises(AccessError, match="not found"):
        wf.plan_edit("models/scoto.yaml", "no such text", "x")
    with pytest.raises(AccessError, match="read-only"):
        wf.plan_write("results/Scoto/x.txt", "x")
    with pytest.raises(AccessError, match="read-only"):
        wf.plan_write("hepmate/README.md", "x")
    assert not list(work.glob("models/.*tmp*"))


def test_read_and_list(work):
    wf = WorkFolder(work)
    r = wf.read("models/scoto.yaml", offset=0, limit=3)
    assert r["text"].splitlines()[0].strip().startswith("1") and "more" in r
    (work / "models/bin.dat").write_bytes(b"\x00\x01\x02")
    assert wf.read("models/bin.dat")["binary"]
    names = [e["path"] for e in wf.list(".")["entries"]]
    assert "models" in names and not any(n.startswith(STATE_DIR) for n in names)
    hits = [e["path"] for e in wf.list(".", "summary.json")["entries"]]
    assert hits == ["results/Scoto/spheno/summary.json"]
    with pytest.raises(AccessError, match="pattern"):
        wf.list(".", "../*")


# ------------------------------------------------------------------ compaction
def test_compact_keeps_small_results_and_fits_the_budget():
    small = {"a": 1, "b": [1, 2]}
    assert compact(small, 100) is small
    big = {"rows": [{"x": i, "name": "n" * 50, "deep": {"a": {"b": {"c": list(range(30))}}}} for i in range(500)],
           "text": "y" * 20000}
    for budget in (500, 2000, 8000):
        c = compact(big, budget)
        assert len(dumps(c)) <= budget and "_compacted" in c


# ------------------------------------------------------------------ jobs
def test_job_finishes_in_background_and_can_be_cancelled(work):
    jm = JobManager(work)
    j = jm.start([sys.executable, "-c", "import sys,time; print('{\"a\": 1}'); "
                                        "sys.stderr.write('step 1\\n⚠ careful\\n'); sys.stderr.flush(); time.sleep(0.3)"])
    assert j.wait(20) and j.returncode == 0 and j.status == "finished"
    assert json.loads(j.stdout()) == {"a": 1} and "⚠ careful" in j.warnings and "step 1" in j.tail
    assert (j.folder / "result.json").is_file() and j.folder.is_relative_to(work / STATE_DIR / "jobs")
    slow = jm.start([sys.executable, "-c", "import time; time.sleep(60)"])
    assert not slow.wait(0.2) and jm.running() == [slow]
    t0 = time.time()
    assert slow.cancel(grace=2) and slow.status == "cancelled" and time.time() - t0 < 15


# ------------------------------------------------------------------ toolbox
def test_hepmate_check_with_the_real_cli(work):
    """The tool runs `python -m hepmate MODEL --json --lang en` inside the work folder, which contains a folder
    called hepmate (the repository); --lang and --workspace given by the model are dropped."""
    tb = Toolbox(work, max_chars=6000)
    r = tb.call("hepmate", {"command": "check", "args": ["models/scoto.yaml", "--lang", "es", "--workspace", "/tmp"],
                            "wait": 120})
    assert r["returncode"] == 0, r
    assert r["command"] == "hepmate models/scoto.yaml" and any("--workspace ignored" in n for n in r["notes"])
    res = r["result"]
    assert res["model"].startswith("Scotogenic") and res["verdict"] == "all checks pass"
    assert "✓ Gauge anomalies: all cancel" in res["summary"] and "✓ Neutrino masses: 1 loop" in res["summary"]
    assert "✓ Declared terms: all 12 declared terms invariant" in res["summary"]
    assert "· Gauge unification: α₁ = α₂ at 1.3e+13, α₂ = α₃ at 2.3e+16, α₁ = α₃ at 1.88e+14 GeV; spread 3.25 " \
           "decades" in res["summary"]
    assert "The lightest state with a non-trivial charge under it is stable." in res["details"]
    assert "Lowest order: **1 loop**" in res["details"] and "quote it as it is" in res["about"]
    assert len(dumps(r)) <= 6000
    full = json.loads((work / r["full_output"]).read_text(encoding="utf-8"))
    assert all(x["ok"] for x in full["anomalies"]) and full["summary"][0]["check"] == "Gauge anomalies"


def test_check_summary_with_failures_and_fallback():
    from hepmate.agent.summaries import summarize
    d = {"model": "M", "summary": [{"check": "Gauge anomalies", "status": "fail", "result": "do not cancel: X"},
                                   {"check": "Completeness", "status": "warning", "result": "1 allowed term missing"}]}
    s = summarize("check", d)
    assert s["verdict"] == "checks failed: Gauge anomalies"
    assert s["summary"] == ["✗ Gauge anomalies: do not cancel: X", "⚠ Completeness: 1 allowed term missing"]
    d["summary"] = d["summary"][1:]
    assert summarize("check", d)["verdict"] == "all checks pass, with warnings in: Completeness"
    assert summarize("check", {"model": "M"}) is None            # old output without a summary: raw JSON
    assert summarize("spheno", d) is None and summarize(None, d) is None


def test_copy_file(work):
    tb = Toolbox(work)
    src = (work / "models/scoto.yaml").read_bytes()
    r = tb.call("copy_file", {"source": "models/scoto.yaml", "destination": "models/copy.yaml"})
    assert r["created"] and "diff" not in r and r["lines"] == len(src.decode().splitlines())
    assert (work / "models/copy.yaml").read_bytes() == src
    # from the examples of the repository, given as an absolute path (the repository is outside this work folder)
    r = tb.call("copy_file", {"source": str(SCOTO), "destination": "models/ex.yaml"})
    assert "error" not in r and r["copied_from"] == SCOTO.resolve().as_posix()
    assert (work / "models/ex.yaml").read_bytes() == SCOTO.read_bytes()
    # an existing different destination needs overwrite, and then keeps a backup
    (work / "models/copy.yaml").write_text("other\n", encoding="utf-8")
    assert "overwrite=true" in tb.call("copy_file", {"source": "models/scoto.yaml",
                                                     "destination": "models/copy.yaml"})["error"]
    r = tb.call("copy_file", {"source": "models/scoto.yaml", "destination": "models/copy.yaml", "overwrite": True})
    assert r["backup"] and (work / r["backup"]).read_text(encoding="utf-8") == "other\n"
    # the same zones as write_file, and nothing else outside the work folder can be read
    assert "read-only" in tb.call("copy_file", {"source": "models/scoto.yaml",
                                                "destination": "results/x.yaml"})["error"]
    assert "outside" in tb.call("copy_file", {"source": str(work.parent / "secret.txt"),
                                              "destination": "models/s.txt"})["error"]
    assert "outside" in tb.call("copy_file", {"source": str(SCOTO.parent / ".." / "README.md"),
                                              "destination": "models/r.md"})["error"]
    asked = []
    r = tb.call("copy_file", {"source": "models/scoto.yaml", "destination": "tools/x.yaml"},
                Context(confirm=lambda reason, details=None: asked.append(reason) or False))
    assert asked and "did not confirm" in r["error"] and not (work / "tools/x.yaml").exists()


def test_prompt_points_to_the_examples(work):
    from hepmate.agent.prompt import build
    p = build(work)
    assert "scotogenic.yaml" in p and "copy_file" in p and "never retype a model file" in p
    assert f"in {SCOTO.parent.resolve().as_posix()}/" in p           # outside this work folder: absolute path


def test_hepmate_background_and_job_status(work):
    tb = Toolbox(work, default_wait=0)
    r = tb.call("hepmate", {"command": "cite", "args": [], "wait": 0})
    assert r["status"] in ("running", "finished")
    done = tb.call("job_status", {"job_id": r["job_id"], "wait": 60})
    assert done["status"] == "finished" and done["returncode"] == 0 and "references" in done["result"]
    assert tb.call("list_jobs", {})["jobs"][0]["job_id"] == r["job_id"]
    assert "error" in tb.call("job_status", {"job_id": "nope"})


def test_confirmations(work):
    tb = Toolbox(work)
    asked = []
    ctx = Context(confirm=lambda reason, details=None: asked.append((reason, details)) or False)
    r = tb.call("hepmate", {"command": "clean", "args": ["--full", "--yes"]}, ctx)
    assert "did not confirm" in r["error"] and "scans, fits and profiles" in asked[-1][1]
    r = tb.call("hepmate", {"command": "sarah", "args": ["models/scoto.yaml", "--sarah-dir", "/opt/SARAH"]}, ctx)
    assert "did not confirm" in r["error"] and "--sarah-dir" in asked[-1][1]
    r = tb.call("write_file", {"path": "workspace.yaml", "content": "x: 1\n"}, ctx)
    assert "did not confirm" in r["error"] and "+x: 1" in asked[-1][1]
    assert (work / "workspace.yaml").read_text(encoding="utf-8") == "sarah: tools/SARAH\n"
    r = tb.call("edit_file", {"path": "tools/SARAH/Models/a.m", "old_string": "model", "new_string": "edited"},
                Context(confirm=yes))
    assert "backup" in r and (work / "tools/SARAH/Models/a.m").read_text(encoding="utf-8") == "(* edited *)\n"
    n = len(asked)
    r = tb.call("hepmate", {"command": "clean", "args": []}, ctx)           # listing only: no question
    assert len(asked) == n and r["returncode"] == 0


def test_argument_validation(work):
    tb = Toolbox(work)
    assert "missing argument 'path'" in tb.call("read_file", {})["error"]
    assert "unknown argument" in tb.call("read_file", {"path": "x", "colour": 1})["error"]
    assert "list of strings" in tb.call("hepmate", {"command": "check", "args": "models/scoto.yaml"})["error"]
    assert "unknown tool" in tb.call("rm", {})["error"]
    r = tb.call("read_file", {"path": "models/scoto.yaml", "limit": "2"})     # quoted number accepted
    assert r["lines"].startswith("1-2")


def test_run_command_is_off_by_default_and_allow_listed(work):
    tb = Toolbox(work)
    assert "run_command" not in tb.tools
    tb = Toolbox(work, settings={"run_command": {"enabled": True, "allow": ["echo"]}})
    assert "not allowed" in tb.call("run_command", {"argv": ["rm", "-rf", "x"]}, Context(confirm=yes))["error"]
    assert "not allowed" in tb.call("run_command", {"argv": ["/bin/echo", "x"]}, Context(confirm=yes))["error"]
    assert "outside" in tb.call("run_command", {"argv": ["echo", "x"], "cwd": ".."}, Context(confirm=yes))["error"]
    assert "did not confirm" in tb.call("run_command", {"argv": ["echo", "hi"]}, Context(confirm=no))["error"]
    r = tb.call("run_command", {"argv": ["echo", "hi"], "cwd": "models"}, Context(confirm=yes))
    assert r["returncode"] == 0 and r["stdout_tail"].strip() == "hi"


def test_docs_skills_and_help(work):
    tb = Toolbox(work)
    pages = [p["page"] for p in tb.call("read_doc", {})["pages"]]
    assert "model-format" in pages and "steps/smelli" in pages
    r = tb.call("read_doc", {"page": "steps/smelli", "section": "several points"})
    assert r["text"].startswith("## Several points")
    assert "error" in tb.call("read_doc", {"page": "../CLAUDE"})
    assert set(tb.call("load_skill", {})["skills"]) >= {"analyze-model", "scan-and-fit", "write-model-yaml"}
    assert "scan-and-fit" in tb.call("load_skill", {"name": "scan-and-fit"})["text"]
    assert "--grid" in tb.call("command_help", {"command": "profile"})["help"]


def test_no_way_around_the_confirmations(work):
    """Abbreviated options (argparse accepts unique prefixes), a subcommand hidden in the arguments of `check`,
    and paths outside the work folder."""
    tb = Toolbox(work)
    asked = []
    ctx = Context(confirm=lambda reason, details=None: asked.append(details) or False)
    assert "command='clean'" in tb.call("hepmate", {"command": "check", "args": ["clean", "--yes"]}, ctx)["error"]
    assert "command='init'" in tb.call("hepmate", {"command": "check", "args": ["init", "x"]}, ctx)["error"]
    assert "did not confirm" in tb.call("hepmate", {"command": "clean", "args": ["--ye"]}, ctx)["error"]
    assert "did not confirm" in tb.call("hepmate", {"command": "all", "args": ["models/scoto.yaml", "--forc"]},
                                        ctx)["error"]
    assert "did not confirm" in tb.call("hepmate", {"command": "sarah", "args": ["models/scoto.yaml",
                                                                                 "--sarah-d=/opt/S"]}, ctx)["error"]
    for args in (["/etc/model.yaml"], ["../model.yaml"], ["models/scoto.yaml", "--out", "/tmp/r.md"]):
        r = tb.call("hepmate", {"command": "check", "args": args}, ctx)
        assert "did not confirm" in r["error"] and "outside the work folder" in asked[-1], args
    r = tb.call("hepmate", {"command": "plot", "args": ["models/scoto.yaml", "p1", "--curve=/tmp/c.dat;label=x"]}, ctx)
    assert "did not confirm" in r["error"] and "/tmp/c.dat" in asked[-1]
    n = len(asked)
    r = tb.call("hepmate", {"command": "check", "args": ["models/scoto.yaml", "--works", "/tmp", "--la=es",
                                                         "--only", "neutrinos"], "wait": 120}, ctx)
    assert len(asked) == n and r["command"] == "hepmate models/scoto.yaml --only neutrinos" and r["notes"]


def test_confirmations_in_the_language_of_the_interface(work):
    """The question and its reasons follow the interface language; the model still gets English (step C2)."""
    from hepmate import i18n
    tb = Toolbox(work)
    asked = []
    ctx = Context(confirm=lambda reason, details=None: asked.append((reason, details)) or False)
    try:
        i18n.set_language("es")
        r = tb.call("hepmate", {"command": "clean", "args": ["--full", "--yes"]}, ctx)
        assert asked[-1][0] == "¿Ejecutar `hepmate clean --full --yes`?"
        assert "borra ficheros generados, también scans, ajustes y perfiles" in asked[-1][1]
        assert "deletes generated files, including scans, fits and profiles" in r["error"]
        r = tb.call("hepmate", {"command": "sarah", "args": ["models/scoto.yaml", "--force"]}, ctx)
        assert "--force: sobrescribe la carpeta de un modelo" in asked[-1][1] and "overwrites a model folder" in r["error"]
        tb.call("write_file", {"path": "workspace.yaml", "content": "x: 1\n"}, ctx)
        assert asked[-1][0] == "¿Escribir workspace.yaml?"
        i18n.set_language("de")
        tb.call("hepmate", {"command": "sarah", "args": ["models/scoto.yaml", "--sarah-dir", "/opt/SARAH"]}, ctx)
        assert asked[-1][0].endswith("ausführen?") and "verweist HEPmate auf" in asked[-1][1]
    finally:
        i18n.set_language("en")
        tb.close()


def test_line_ends_are_kept(work):
    """A file is written byte for byte (no \\r added on Windows), and an edit of a file with Windows line ends,
    whose old_string has plain \\n, keeps the file's \\r\\n."""
    wf = WorkFolder(work)
    wf.apply(wf.plan_write("models/lf.yaml", "a: 1\nb: 2\n"))
    assert (work / "models" / "lf.yaml").read_bytes() == b"a: 1\nb: 2\n"
    (work / "models" / "crlf.yaml").write_bytes(b"a: 1\r\nb: 2\r\nc: 3\r\n")
    wf.apply(wf.plan_edit("models/crlf.yaml", "a: 1\nb: 2", "a: 1\nb: 5\nd: 4"))
    assert (work / "models" / "crlf.yaml").read_bytes() == b"a: 1\r\nb: 5\r\nd: 4\r\nc: 3\r\n"


def test_calchep_without_dark_matter_is_confirmed(work):
    """Beta test, 7 Dec 2026: MakeCHep[] hung for an hour on the Zee-Babu model, which has no dark matter."""
    zb = (Path(__file__).parent / "data" / "models" / "zee_babu.yaml").read_text(encoding="utf-8")
    (work / "models/zb.yaml").write_text(zb, encoding="utf-8")
    tb = Toolbox(work)
    asked = []
    ctx = Context(confirm=lambda reason, details=None: asked.append(details) or False)
    r = tb.call("hepmate", {"command": "sarah", "args": ["models/zb.yaml", "--run", "calchep"]}, ctx)
    assert "did not confirm" in r["error"] and "no dark-matter candidate" in asked[-1]
    argv, label, _ = tb._hepmate_argv("sarah", ["models/zb.yaml", "--run", "calchep"], Context(confirm=yes))
    assert "--yes" in argv
    n = len(asked)
    tb._hepmate_argv("sarah", ["models/scoto.yaml", "--run", "calchep"], ctx)     # Scotogenic: dark matter
    tb._hepmate_argv("sarah", ["models/zb.yaml", "--run", "spheno"], ctx)
    assert len(asked) == n


def test_every_step_command_is_available():
    from hepmate.agent.tools import COMMANDS
    assert {"higgstools", "zprime", "sym2int"} <= set(COMMANDS)
