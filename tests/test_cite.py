import json

from hepmate import cite
from hepmate.steps import STEPS


def test_every_step_has_references_and_keys_exist():
    data = cite.load()
    for st in STEPS:
        assert data["by_step"].get(st.name), st.name
        for k in data["by_step"][st.name]:
            assert k in data["references"], k
    for k, r in data["references"].items():
        assert r["eprint"] and r["year"] and r["author"] and r["title"], k


def test_select_dedupes_and_orders():
    keys = cite.select(["flavio", "smelli"])
    assert len(keys) == len(set(keys)) and keys[0] == "flavio"


def test_used_steps_from_results(tmp_path):
    from hepmate.workspace import Workspace, load_workspace
    (tmp_path / "workspace.yaml").write_text("sarah: tools/SARAH\nspheno: tools/SPheno\n", encoding="utf-8")
    ws = load_workspace(tmp_path)
    ws.results("M", "matchete").mkdir(parents=True)
    ws.results("M", "dsix").mkdir(parents=True)             # legacy folder name still counts
    assert cite.used_steps(ws, "M") == ["matchete", "dsixtools"]


def test_bibtex_is_wellformed():
    b = cite.bibtex(cite.select(["matchete"]))
    assert b.count("{") == b.count("}") and "Mart{\\'\\i}n" in b


def test_references_checked_against_inspire():
    """Every published reference has its DOI (checked against INSPIRE on 10 Dec 2026); flavio's paper has no
    journal; HEPmate's version is the package's, so that it cannot drift from __version__."""
    from hepmate import __version__
    data = cite.load()
    assert data["hepmate"]["version"] == __version__
    for k, r in data["references"].items():
        if k == "flavio":
            assert "journal" not in r and "doi" not in r
        else:
            assert r["journal"] and r["volume"] and r["pages"] and r["doi"].startswith("10."), k
    assert data["references"]["micromegas6"]["pages"] == "109133"
    b = cite.bibtex(["jms", "flavio"])
    assert "doi = {10.1007/JHEP03(2018)016}" in b and "note = {[Erratum: JHEP 12 (2023) 043]}" in b
    assert f"Version {__version__}" in b and b.count("{") == b.count("}")
    txt = cite.text(["jms"])
    assert "Erratum: JHEP 12 (2023) 043" in txt and "doi:10.1007/JHEP03(2018)016" in txt


def test_citation_cff_matches_package():
    from pathlib import Path
    from hepmate import __version__
    cff = (Path(__file__).resolve().parents[1] / "CITATION.cff").read_text(encoding="utf-8")
    assert f"\nversion: {__version__}\n" in cff
    for name in ("HiggsTools", "Z'-explorer", "Sym2Int", "assistant"):
        assert name in cff, name
    # the title that `hepmate cite` gives is the one of CITATION.cff (and of the paper)
    import json
    refs = json.loads((Path(__file__).resolve().parents[1] / "hepmate" / "data" / "references.json").read_text(encoding="utf-8"))
    assert f'\ntitle: "{refs["hepmate"]["title"]}"\n' in cff


def test_the_paper_is_cited_the_same_everywhere():
    """The arXiv number of HEPmate's paper: `hepmate cite`, CITATION.cff ("Cite this repository") and the README."""
    import yaml
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    hb = cite.load()["hepmate"]
    paper = yaml.safe_load((root / "CITATION.cff").read_text(encoding="utf-8"))["preferred-citation"]
    assert paper["title"] == hb["title"]
    assert paper["url"] == f"https://arxiv.org/abs/{hb['eprint']}"
    assert paper["doi"] == f"10.48550/arXiv.{hb['eprint']}"
    assert f"[arXiv:{hb['eprint']}]({paper['url']})" in (root / "README.md").read_text(encoding="utf-8")
    assert f"eprint = {{{hb['eprint']}}}" in cite.bibtex([]) and f"arXiv:{hb['eprint']}" in cite.text([])


# ---------------------------------------------------------------------- references of a model (12 Dec 2026)
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

REPO = Path(__file__).resolve().parents[1]
EXAMPLE = REPO / "examples" / "sm.yaml"       # a model with no references: block

# a fake INSPIRE that knows two records (made-up keys and titles: this tests the code, not the physics literature)
RECORDS = {
    "Alpha:2006ab": {"control_number": 11, "titles": [{"title": "A first model"}], "earliest_date": "2006-01",
                     "authors": [{"full_name": "Alpha, A."}], "citation_count": 1500, "texkeys": ["Alpha:2006ab"],
                     "document_type": ["article"]},
    "Beta:1996cd": {"control_number": 22, "titles": [{"title": "An earlier model"}], "earliest_date": "1996-03",
                    "authors": [{"full_name": f"Beta, B{i}."} for i in range(5)], "citation_count": 300,
                    "texkeys": ["Beta:1996xy", "Beta:1996cd"], "document_type": ["article"]},
}
REVIEW = {"control_number": 99, "titles": [{"title": "A review"}], "earliest_date": "2017-06-01",
          "authors": [{"full_name": "Gamma, G."}], "citation_count": 800, "texkeys": ["Gamma:2017ef"],
          "document_type": ["review"]}


@pytest.fixture
def inspire(monkeypatch):
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            u = urlsplit(self.path)
            q = parse_qs(u.query)
            seen.append((u.path, q, self.headers.get("User-Agent")))
            query = q.get("q", [""])[0]
            if query.startswith("texkey:"):
                key = query.split(":", 1)[1]
                rec = RECORDS.get(key)
                if q.get("format") == ["bibtex"]:
                    body = (f"@article{{{key},\n    title = \"{rec['titles'][0]['title']}\"\n}}\n" if rec else "")
                    ctype = "text/x-bibtex"
                else:
                    body = json.dumps({"hits": {"hits": [{"metadata": rec}] if rec else [], "total": int(bool(rec))}})
                    ctype = "application/json"
            elif query.startswith("refersto:recid:"):
                body = json.dumps({"hits": {"hits": [{"metadata": REVIEW}], "total": 1}})
                ctype = "application/json"
            else:
                self.send_response(400)
                self.end_headers()
                return
            data = body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    monkeypatch.setenv("HEPMATE_GET_BASE", base)
    yield {"base": base, "seen": seen}
    srv.shutdown()


def _model(tmp_path, block):
    f = tmp_path / "m.yaml"
    f.write_text(EXAMPLE.read_text(encoding="utf-8") + block, encoding="utf-8")
    return f


def _cite(*args, base=None, cwd=None):
    env = {**os.environ, "PYTHONPATH": str(REPO), "HEPMATE_LANG": "en"}
    if base:
        env["HEPMATE_GET_BASE"] = base
    return subprocess.run([sys.executable, "-m", "hepmate", "cite", *map(str, args)], capture_output=True,
                          text=True, encoding="utf-8", env=env, cwd=cwd)


def test_model_references_read_and_checked(tmp_path):
    assert cite.model_references(EXAMPLE) == []
    f = _model(tmp_path, "\nreferences: [Alpha:2006ab, Herrero-Garcia:2016uab, Alpha:2006ab]\n")
    assert cite.model_references(f) == ["Alpha:2006ab", "Herrero-Garcia:2016uab"]
    for bad in ("references: Alpha:2006ab\n", "references: [Alpha 2006]\n", "references: [{texkey: X}]\n"):
        with pytest.raises(cite.ReferencesError):
            cite.model_references(_model(tmp_path, "\n" + bad))


def test_cite_lists_the_model_references_offline(tmp_path):
    f = _model(tmp_path, "\nreferences: [Alpha:2006ab, Beta:1996cd]\n")
    p = _cite(f, cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "References of the model" in p.stdout and "Alpha:2006ab  https://inspirehep.net/literature?q=" in p.stdout
    p = _cite(f, "--json", cwd=tmp_path)
    out = json.loads(p.stdout)
    assert [r["texkey"] for r in out["model_references"]] == ["Alpha:2006ab", "Beta:1996cd"]
    assert "title" not in out["model_references"][0]             # nothing looked up without --inspire
    p = _cite(_model(tmp_path, "\nreferences: [Alpha 2006]\n"), cwd=tmp_path)
    assert p.returncode == 2 and "not INSPIRE texkeys" in p.stderr
    p = _cite(EXAMPLE, "--inspire", cwd=tmp_path)
    assert p.returncode == 2 and "Nothing to look up" in p.stderr


def test_cite_inspire_lookup_reviews_and_bibtex(tmp_path, inspire):
    f = _model(tmp_path, "\nreferences: [Alpha:2006ab, Beta:1996cd]\n")
    p = _cite(f, "--inspire", "--reviews", 3, base=inspire["base"], cwd=tmp_path)
    assert p.returncode == 0, p.stderr
    assert "A first model" in p.stdout and "1500 citations" in p.stdout
    assert "Beta, B0.; Beta, B1.; Beta, B2.; et al." in p.stdout
    assert "INSPIRE's main texkey for this record: Beta:1996xy" in p.stdout
    assert "Gamma:2017ef: A review (2017" in p.stdout
    assert all(ua.startswith("hepmate/") for _, _, ua in inspire["seen"])
    assert any(q.get("sort") == ["mostcited"] and "tc:r" in q["q"][0] for _, q, _ in inspire["seen"])
    p = _cite(f, "--inspire", "--bibtex", base=inspire["base"], cwd=tmp_path)
    assert p.returncode == 0 and "@article{Alpha:2006ab," in p.stdout and "@article{Beta:1996cd," in p.stdout
    assert p.stdout.index("@misc{hepmate") < p.stdout.index("@article{Alpha:2006ab")
    p = _cite(f, "--inspire", "--json", base=inspire["base"], cwd=tmp_path)
    out = json.loads(p.stdout)
    assert out["model_references"][0]["title"] == "A first model" and "bibtex" in out["model_references"][0]


def test_cite_unknown_key_and_candidates(tmp_path, inspire):
    f = _model(tmp_path, "\nreferences: [Alpha:2006ab, Nobody:2001zz]\n")
    p = _cite(f, "--inspire", "--json", base=inspire["base"], cwd=tmp_path)
    assert p.returncode == 1 and json.loads(p.stdout)["not_on_inspire"] == ["Nobody:2001zz"]
    p = _cite("--key", "Beta:1996cd", base=inspire["base"], cwd=tmp_path)     # a candidate, not in any YAML
    assert p.returncode == 0 and "Looked up on INSPIRE (not in the YAML)" in p.stdout and "An earlier model" in p.stdout
    p = _cite("--key", "not a key", cwd=tmp_path)
    assert p.returncode == 2


def test_references_rerun_nothing(tmp_path):
    from hepmate import runinfo
    from hepmate.pipeline import without_references
    text = EXAMPLE.read_text(encoding="utf-8")
    assert without_references(text) == text
    appended = text + "\nreferences:\n  - Alpha:2006ab\n  - Beta:1996cd\n"
    assert without_references(appended) == text
    head, rest = text.split("\nfields:", 1)
    inside = head + "\n\nreferences: [Alpha:2006ab]\n\nfields:" + rest
    assert without_references(inside) == head + "\n\nfields:" + rest
    a, b = runinfo.sections(text), runinfo.sections(appended)
    assert a == b


def test_agent_instructions_keep_references_to_the_user():
    for name in ("CLAUDE.md", "AGENTS.md"):
        txt = (REPO / name).read_text(encoding="utf-8")
        assert "leave the `references:` block out of a model you write" in txt
        assert "only when the user asks for it explicitly" in txt and "cite --key KEY" in txt
    skill = (REPO / ".claude" / "skills" / "write-model-yaml" / "SKILL.md").read_text(encoding="utf-8")
    assert "leave out the `references:` block" in skill and "unless the user asks for it" in skill


def test_example_references_are_texkeys_and_rerun_nothing():
    """The references: blocks of the examples (chosen by the user on 12 Dec 2026) are well-formed and leave the
    text that the stage hashes see as it was."""
    from hepmate.pipeline import without_references
    with_refs = 0
    for f in sorted((REPO / "examples").glob("*.yaml")):
        keys = cite.model_references(f)
        text = f.read_text(encoding="utf-8")
        if keys:
            with_refs += 1
            assert "references" not in without_references(text), f.name
    assert with_refs >= 13
    assert cite.model_references(REPO / "examples" / "scotogenic.yaml") == ["Tao:1996vb", "Ma:2006km"]


# ---------------------------------------------------------------------- references by version (16 Dec 2026)
def _ws_with_runs(tmp_path, versions):
    """A work folder whose model M has micromegas runs recorded with these versions of micrOMEGAs (None: a run
    recorded without versions, as before 29 Nov 2026), in order of time."""
    from hepmate.workspace import load_workspace
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "workspace.yaml").write_text("sarah: tools/SARAH\nspheno: tools/SPheno\n", encoding="utf-8")
    ws = load_workspace(tmp_path)
    ws.results("M", "micromegas").mkdir(parents=True)
    led = {}
    for i, v in enumerate(versions):
        key = "micromegas" if i == len(versions) - 1 else f"micromegas_p{i}"
        rec = {"key": key, "ok": True, "finished": f"2026-12-1{i}T10:00:00"}
        if v:
            rec["versions"] = {"micrOMEGAs": v}
        led[key] = rec
    (ws.results_dir / "M" / "runs.json").write_text(json.dumps(led), encoding="utf-8")
    return ws


def test_version_ranges_choose_the_references():
    assert cite.version_tuple("5.3.41") == (5, 3, 41) and cite.version_tuple("1.3.0 (HB v1.7, HS v1.1)") == (1, 3, 0)
    assert cite.version_tuple("main") is None and cite.version_tuple(None) is None
    assert cite.keys_for("micromegas", "5.3.41") == ["micromegas5"]
    assert cite.keys_for("micromegas", "6.0.5") == ["micromegas5", "micromegas6"]
    assert cite.keys_for("micromegas", None) == ["micromegas5", "micromegas6"]          # not known: the whole list
    assert cite.keys_for("spheno", "4.0.5") == cite.load()["by_step"]["spheno"]          # no ranges: the whole list
    data = cite.load()
    for step, entry in data["by_version"].items():
        if step.startswith("_"):
            continue
        assert step in data["by_step"]
        for rng in entry["ranges"]:
            assert all(k in data["references"] for k in rng["keys"])


def test_cite_takes_the_version_of_the_latest_recorded_run(tmp_path, monkeypatch):
    from hepmate import i18n, runinfo
    monkeypatch.setenv("HEPMATE_LANG", "en")
    i18n.set_language("en")
    monkeypatch.setattr(runinfo, "program_versions", lambda ws, key, cache=None: {"micrOMEGAs": "6.1.0"})
    ws = _ws_with_runs(tmp_path / "a", ["6.0.1", "5.3.41"])           # the latest run used 5.3.41
    v = cite.versions_used(ws, "M", ["spheno", "micromegas"])
    assert v == {"micromegas": {"program": "micrOMEGAs", "version": "5.3.41", "source": "runs"}}
    keys = cite.select(["spheno", "micromegas"], v)
    assert "micromegas5" in keys and "micromegas6" not in keys
    assert "5.3.41" in cite.version_notes(v)[0]
    ws = _ws_with_runs(tmp_path / "b", ["5.3.41", "6.0.1"])
    v = cite.versions_used(ws, "M", ["micromegas"])
    assert v["micromegas"]["version"] == "6.0.1" and cite.select(["micromegas"], v) == ["micromegas5", "micromegas6"]
    # no version recorded: the one installed in the work folder (doctor's)
    ws = _ws_with_runs(tmp_path / "c", [None])
    v = cite.versions_used(ws, "M", ["micromegas"])
    assert v["micromegas"] == {"program": "micrOMEGAs", "version": "6.1.0", "source": "installed"}
    # not known at all: the whole list and a note
    monkeypatch.setattr(runinfo, "program_versions", lambda ws, key, cache=None: {})
    v = cite.versions_used(ws, "M", ["micromegas"])
    assert v["micromegas"]["version"] is None and v["micromegas"]["source"] is None
    assert cite.select(["micromegas"], v) == ["micromegas5", "micromegas6"]
    assert "not known" in cite.version_notes(v)[0]
    assert cite.versions_used(ws, "M", ["spheno"]) == {}                 # a step without ranges needs no version


def test_cite_command_reports_the_version(tmp_path, monkeypatch, capsys):
    import shutil
    import hepmate.__main__ as hm
    from hepmate import i18n, runinfo
    monkeypatch.setenv("HEPMATE_LANG", "en")
    i18n.set_language("en")
    monkeypatch.setattr(runinfo, "program_versions", lambda ws, key, cache=None: {})
    ws = _ws_with_runs(tmp_path, ["5.3.41"])
    spec = tmp_path / "m.yaml"
    shutil.copy(REPO / "examples" / "scotogenic.yaml", spec)
    from hepmate import load_model
    from hepmate.sarah_gen import model_name
    name = model_name(load_model(str(spec)))
    (ws.results_dir / "M").rename(ws.results_dir / name)
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    assert hm.main(["cite", str(spec), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["steps"] == ["micromegas"] and list(out["references"]) == ["micromegas5"]
    assert out["versions"]["micromegas"]["version"] == "5.3.41" and "5.3.41" in out["notes"][0]
    assert hm.main(["cite", str(spec)]) == 0
    cap = capsys.readouterr()
    assert "micrOMEGAs 6.0" not in cap.out and "5.3.41" in cap.err
