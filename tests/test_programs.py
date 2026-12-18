"""Downloading the physics programs (step D3, ``hepmate get``) against a fake server that imitates the six sites:
hepforge's archive folders (SARAH, SPheno), launchpad's API (MadGraph), Zenodo's API (micrOMEGAs), gitlab's API
(Matchete), GitHub's API (DsixTools) and PyPI (flavio). No real program and no network: the archives are tiny fake
installations with the files HEPmate looks for, and ``HEPMATE_GET_BASE`` sends every request to the fake server."""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
import yaml

from hepmate import programs, runinfo
from hepmate.workspace import create_workspace, load_workspace

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_micromegas import NEWPROJECT, PROJECT_MAKEFILE, TOP_MAKEFILE       # noqa: E402  (a fake micrOMEGAs)


@pytest.fixture(autouse=True)
def english():
    from hepmate import i18n
    i18n.set_language("en")


def targz(files, modes=None):
    """A .tar.gz with ``files`` {path: text or bytes}; ``modes`` {path: mode}."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in files.items():
            b = data.encode() if isinstance(data, str) else data
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(b), (modes or {}).get(name, 0o644)
            tf.addfile(info, io.BytesIO(b))
    return buf.getvalue()


def zipped(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def archives():
    sarah = lambda v: targz({f"SARAH-{v}/SARAH.m": f'SA`Version = "{v}";\n', f"SARAH-{v}/Models/README": "x\n"})
    mo = "micromegas_6.0.1/"
    return {
        "SARAH-4.15.1.tar.gz": sarah("4.15.1"), "SARAH-4.15.2.tar.gz": sarah("4.15.2"),
        "SPheno-4.0.5.tar.gz": targz({"SPheno-4.0.5/src/Control.F90": ' character(len=8) :: version="v4.0.5"\n',
                                      "SPheno-4.0.5/Makefile": "all:\n"}),
        "micromegas_6.0.1.tgz": targz({mo + "newProject": NEWPROJECT, mo + "Makefile": TOP_MAKEFILE,
                                       mo + "Makefile.project": PROJECT_MAKEFILE, mo + "include/README": "x\n",
                                       mo + "CalcHEP_src/README": "x\n", mo + "history": "Version 6.0.1\n"},
                                      {mo + "newProject": 0o755}),
        "MG5_aMC_v3.4.2.tar.gz": targz({"MG5_aMC_v3_4_2/bin/mg5_aMC": "#!/usr/bin/env python3\n",
                                        "MG5_aMC_v3_4_2/VERSION": "version = 3.4.2\n"},
                                       {"MG5_aMC_v3_4_2/bin/mg5_aMC": 0o755}),
        "matchete-v0.6.1.tar.gz": targz({"matchete-v0.6.1-abc/Kernel/init.m": "(* *)\n",
                                         "matchete-v0.6.1-abc/Models/SMEFT_Warsaw.m": "(* *)\n",
                                         "matchete-v0.6.1-abc/version": "0.6.1\n"}),
        "DsixTools-v2.0.tar.gz": targz({"DsixTools-2.0/README.md": "x\n",
                                        "DsixTools-2.0/DsixTools/DsixTools.m": "(* *)\n",
                                        "DsixTools-2.0/DsixTools/PacletInfo.m": 'Paclet[Version -> "2.0"]\n',
                                        "DsixTools-2.0/DsixTools/Package/evolutionSMEFT.m.zip":
                                            zipped({"evolutionSMEFT.m": "(* matrix *)\n"}),
                                        "DsixTools-2.0/DsixTools/Package/tools.m": "(* *)\n"}),
        "DsixTools-v2.1.tar.gz": targz({"DsixTools-2.1/DsixTools/DsixTools.m": "(* *)\n",
                                        "DsixTools-2.1/DsixTools/PacletInfo.m": 'Paclet[Version -> "2.0"]\n',
                                        "DsixTools-2.1/DsixTools/Package/evolutionSMEFT.m.zip":
                                            zipped({"evolutionSMEFT.m": "(* matrix *)\n"}),
                                        "DsixTools-2.1/DsixTools/Package/tools.m": "(* *)\n"}),
    }


def site(arch):
    """{path on the fake server: (content type, bytes)} for the six sites."""
    js = lambda o: ("application/json", json.dumps(o).encode())
    gz = lambda name: ("application/gzip", arch[name])
    r = {}
    hf = "/www.hepforge.org/archive/"
    # SARAH: the project's own download page, with ?f= links (the old archive folder answers 404, as on 29 Nov)
    r["/sarah.hepforge.org/downloads/"] = ("text/html", b'<html><a href="../">..</a>'
                                         b'<a href="?f=SARAH-4.15.1.tar.gz">x</a><a href="?f=SARAH-4.15.2.tar.gz">x</a>'
                                         b'<a href="?f=SARAH-4.15.1.tar.gz.md5">x</a></html>')
    r["/sarah.hepforge.org/downloads"] = r["/sarah.hepforge.org/downloads/"]     # the query is dropped below
    r[hf + "sarah/SARAH-4.15.1.tar.gz"], r[hf + "sarah/SARAH-4.15.2.tar.gz"] = gz("SARAH-4.15.1.tar.gz"), \
        gz("SARAH-4.15.2.tar.gz")
    # SPheno: only the old archive folder (the fallback)
    r[hf + "spheno/"] = ("text/html", b'<a href="SPheno-4.0.5.tar.gz">SPheno-4.0.5.tar.gz</a>')
    r[hf + "spheno/SPheno-4.0.5.tar.gz"] = gz("SPheno-4.0.5.tar.gz")
    lp = "https://api.launchpad.net/devel/mg5amcnlo/"
    r["/api.launchpad.net/devel/mg5amcnlo/releases"] = js({"entries": [
        {"version": "3.6.x", "files_collection_link": lp + "3.0/3.6.x/files"},
        {"version": "2.9.x", "files_collection_link": lp + "2.0/2.9.x/files"},
        {"version": "lts.3.5.x", "files_collection_link": lp + "lts/lts.3.5.x/files"}]})
    r["/api.launchpad.net/devel/mg5amcnlo/3.0/3.6.x/files"] = js({"entries": [
        {"self_link": lp + "3.0/3.6.x/+file/MG5_aMC_v3.4.2.tar.gz", "filename": "MG5_aMC_v3.4.2.tar.gz",
         "description": "MG5aMC_3.4.2", "date_uploaded": "2022-05-06T10:00:00"},
        {"self_link": lp + "3.0/3.6.x/+file/MG5_aMC_v3.7.0.tar.gz", "filename": "MG5_aMC_v3.7.0.tar.gz",
         "description": "MG5aMC_3.7.0", "date_uploaded": "2026-01-05T21:23:35"}]})
    r["/api.launchpad.net/devel/mg5amcnlo/lts/lts.3.5.x/files"] = js({"entries": [
        {"self_link": lp + "lts/lts.3.5.x/+file/MG5_aMC_v3.5.13.tar.gz", "filename": "MG5_aMC_v3.5.13.tar.gz",
         "description": "MG5aMC_LTS_3.5.13"}]})
    r["/api.launchpad.net/devel/mg5amcnlo/2.0/2.9.x/files"] = js({"entries": [
        {"self_link": lp + "2.0/2.9.x/+file/MG5_aMC_v2.9.27.tar.gz", "filename": "MG5_aMC_v2.9.27.tar.gz"}]})
    r["/launchpad.net/mg5amcnlo/3.0/3.6.x/+download/MG5_aMC_v3.4.2.tar.gz"] = gz("MG5_aMC_v3.4.2.tar.gz")
    mo = arch["micromegas_6.0.1.tgz"]
    r["/zenodo.org/api/records/20267206/versions"] = (400, b'{"status": 400, "message": "Invalid query"}')
    r["/zenodo.org/api/records/20267206"] = js({"id": 20267206, "conceptrecid": "999"})
    r["/zenodo.org/api/records"] = js({"hits": {"hits": [
        {"id": 111, "metadata": {"version": "v7", "publication_date": "2024-08-26"},
         "files": [{"key": "micromegas_6.0.1.tgz", "size": len(mo), "checksum": "md5:" + hashlib.md5(mo).hexdigest(),
                    "links": {"self": "https://zenodo.org/api/records/111/files/micromegas_6.0.1.tgz/content"}}]},
        {"id": 222, "metadata": {"version": "v11", "publication_date": "2026-05-18"},
         "files": [{"key": "micromegas_7.1.tgz", "size": 23000000, "checksum": "md5:00",
                    "links": {"self": "https://zenodo.org/api/records/222/files/micromegas_7.1.tgz/content"}},
                   {"key": "manual.pdf", "size": 10}]}]}})
    r["/zenodo.org/api/records/111/files/micromegas_6.0.1.tgz/content"] = ("application/octet-stream", mo)
    r["/gitlab.com/api/v4/projects/matchete%2Fmatchete/repository/tags"] = js(
        [{"name": "v0.6.1", "commit": {"committed_date": "2025-10-01T10:00:00"}}, {"name": "v0.4.2"},
         {"name": "CDE"}, {"name": "Old_gauge_couplings"}])
    r["/gitlab.com/api/v4/projects/matchete%2Fmatchete"] = js({"default_branch": "master"})
    r["/gitlab.com/matchete/matchete/-/archive/v0.6.1/matchete-v0.6.1.tar.gz"] = gz("matchete-v0.6.1.tar.gz")
    r["/api.github.com/repos/DsixTools/DsixTools/releases"] = js([
        {"tag_name": "v2.1", "published_at": "2022-07-30T09:17:59Z"},
        {"tag_name": "v2.0", "published_at": "2020-10-29T20:13:43Z"}, {"tag_name": "v3.0b", "draft": True}])
    r["/github.com/DsixTools/DsixTools/archive/refs/tags/v2.0.tar.gz"] = gz("DsixTools-v2.0.tar.gz")
    r["/github.com/DsixTools/DsixTools/archive/refs/tags/v2.1.tar.gz"] = gz("DsixTools-v2.1.tar.gz")
    r["/pypi.org/pypi/flavio/json"] = js({"releases": {
        "2.7.1": [{"upload_time": "2025-06-01T00:00:00"}], "2.6.0": [{"upload_time": "2024-01-01", "yanked": True}],
        "2.8.0rc1": [{"upload_time": "2026-01-01"}], "2.5.4": [{"upload_time": "2023-05-01T00:00:00"}]}})
    return r


@pytest.fixture
def server(monkeypatch, tmp_path):
    routes = site(archives())
    seen = []

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, body):
            path, _, query = self.path.partition("?")
            seen.append((self.command, self.path, self.headers.get("User-Agent")))
            if query.startswith("f=") and path.endswith("/downloads/"):          # hepforge: ?f=FILE
                path = "/www.hepforge.org/archive/" + path.split(".")[0].lstrip("/") + "/" + query[2:]
            if path not in routes:
                self.send_response(404)
                self.end_headers()
                return
            ctype, data = routes[path]
            if isinstance(ctype, int):
                self.send_response(ctype)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                if body:
                    self.wfile.write(data)
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if body:
                self.wfile.write(data)

        def do_GET(self):
            self._send(True)

        def do_HEAD(self):
            self._send(False)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    monkeypatch.setenv("HEPMATE_GET_BASE", base)
    monkeypatch.setenv("HEPMATE_PROGRAMS_DIR", str(tmp_path / "programs"))
    yield {"base": base, "routes": routes, "seen": seen, "programs": tmp_path / "programs"}
    srv.shutdown()


@pytest.fixture
def work(tmp_path):
    w = tmp_path / "work"
    create_workspace(w)
    return w


def _env(server):
    return {**os.environ, "PYTHONPATH": str(REPO), "HEPMATE_LANG": "en", "HEPMATE_GET_BASE": server["base"],
            "HEPMATE_PROGRAMS_DIR": str(server["programs"])}


def cli(args, server, cwd):
    return subprocess.run([sys.executable, "-m", "hepmate", "get"] + args, capture_output=True, text=True, encoding="utf-8", cwd=cwd,
                          env=_env(server), stdin=subprocess.DEVNULL)


# ----------------------------------------------------------------------------- versions
@pytest.mark.posix_shell
def test_versions_of_each_site(server):
    vs = programs.list_versions("sarah")
    assert [v["version"] for v in vs] == ["4.15.2", "4.15.1"] and vs[1]["tested"] and not vs[0]["tested"]
    assert vs[1]["url"] == "https://sarah.hepforge.org/downloads/?f=SARAH-4.15.1.tar.gz"
    assert programs.list_versions("spheno")[0]["url"] == "https://www.hepforge.org/archive/spheno/SPheno-4.0.5.tar.gz"
    assert programs.default_version(vs) == "4.15.1"                      # the validated one is proposed
    mg = programs.list_versions("madgraph")
    assert [v["version"] for v in mg] == ["3.7.0", "3.5.13", "3.4.2"]     # 2.x left out, newest first
    assert next(v for v in mg if v["version"] == "3.5.13")["note"] == "LTS"
    assert next(v for v in mg if v["version"] == "3.4.2")["url"] == \
        "https://launchpad.net/mg5amcnlo/3.0/3.6.x/+download/MG5_aMC_v3.4.2.tar.gz"
    mo = programs.list_versions("micromegas")
    assert [v["version"] for v in mo] == ["7.1", "6.0.1"] and mo[1]["md5"] and mo[0]["size"] == 23000000
    assert programs.default_version(mo) == "7.1" and not any(v["tested"] for v in mo)
    text = programs.versions_text("micromegas", mo)
    assert "5.3.41, is not offered here" in text and "23.0 MB" in text
    mt = programs.list_versions("matchete")
    assert [v["version"] for v in mt] == ["0.6.1", "0.4.2", "master"] and mt[-1]["branch"] and mt[0]["tested"]
    # Zenodo's /versions answered 400 here: the search by concept was used, and the server's message is kept
    assert any(p.startswith("/zenodo.org/api/records?q=conceptrecid:999") for _, p, _ in server["seen"])
    # never more than 25 per page: Zenodo answers 400 to a larger page without an account (seen on 29 Nov 2026)
    assert all("size=25" in p for _, p, _ in server["seen"] if p.startswith("/zenodo.org/api/records") and "size" in p)
    try:
        programs._json("https://zenodo.org/api/records/20267206/versions?size=100")
    except programs.GetError as e:
        assert "HTTP 400" in str(e) and "Invalid query" in str(e)
    d6 = programs.list_versions("dsixtools")
    assert [v["version"] for v in d6] == ["2.1", "2.0"] and d6[0]["tested"]          # the draft is left out
    fl = programs.list_versions("flavio")
    assert [v["version"] for v in fl] == ["2.7.1", "2.5.4"]                          # no rc, no yanked
    assert "validated with HEPmate" in programs.versions_text("sarah", vs)
    many = [{"version": f"1.{i}"} for i in range(30, 0, -1)] + [{"version": "0.9", "tested": True}]
    text = programs.versions_text("flavio", many, 15)
    assert "1.16" in text and "1.15 " not in text and "0.9" in text and "and 15 older ones" in text
    lines = text.splitlines()
    assert "older ones" in lines[15] and "0.9" in lines[16]       # the note sits where the hidden ones would be
    # HEPmate's own User-Agent, never a browser's (until 6 Dec 2026 hepforge's anti-bot page only stopped browsers)
    agents = {ua for _, _, ua in server["seen"]}
    assert all(ua.startswith("hepmate/") and "Mozilla" not in ua for ua in agents)


def test_names_and_aliases():
    assert programs.resolve_key("MadGraph5_aMC@NLO") == programs.resolve_key("mg5") == "madgraph"
    assert programs.resolve_key("SPheno") == "spheno" and programs.resolve_key("smelli") == "flavio"
    assert programs.resolve_key("wolframscript") == "mathematica"
    with pytest.raises(programs.GetError, match="Unknown program"):
        programs.resolve_key("feynrules")


@pytest.mark.posix_shell
def test_blocked_site_and_web_page_instead_of_archive(server, tmp_path):
    server["routes"]["/sarah.hepforge.org/downloads/"] = ("text/html", b"<html>Making sure you're not a bot!</html>")
    with pytest.raises(programs.GetError, match="blocking automated requests") as e:
        programs.list_versions("sarah")
    assert "no archive of the program in the page" in str(e.value) and "HTTP 404" in str(e.value)
    server["routes"]["/x/SARAH-4.15.1.tar.gz"] = ("text/html", b"<html>login</html>")
    with pytest.raises(programs.GetError, match="web page instead of the archive"):
        programs.download("https://x/SARAH-4.15.1.tar.gz", tmp_path / "a.tgz")
    assert not (tmp_path / "a.tgz").exists() and not (tmp_path / "a.tgz.part").exists()
    with pytest.raises(programs.GetError, match="HTTP 404"):
        programs.download("https://x/nothing.tgz", tmp_path / "b.tgz")


def test_unpack_refuses_paths_and_links_outside(tmp_path):
    bad = tmp_path / "bad.tgz"
    bad.write_bytes(targz({"../evil": "x"}))
    with pytest.raises(programs.GetError, match="outside its folder"):
        programs.unpack(bad, tmp_path / "u1")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        info = tarfile.TarInfo("SARAH/link")
        info.type, info.linkname = tarfile.SYMTYPE, "/etc/passwd"
        tf.addfile(info)
    bad.write_bytes(buf.getvalue())
    with pytest.raises(programs.GetError, match="link outside"):
        programs.unpack(bad, tmp_path / "u2")
    z = tmp_path / "bad.zip"
    z.write_bytes(zipped({"../../x": "y"}))
    with pytest.raises(programs.GetError, match="outside its folder"):
        programs.unpack(z, tmp_path / "u3")
    assert not (tmp_path / "evil").exists() and not (tmp_path / "x").exists()


# ----------------------------------------------------------------------------- hepmate get
@pytest.mark.posix_shell
def test_get_sarah_end_to_end(server, work, tmp_path):
    # without a terminal and without a version: the versions are listed and nothing is done
    p = cli(["sarah"], server, work)
    assert p.returncode == 2 and "Choose a version with --version" in p.stderr and "4.15.1" in p.stderr
    p = cli(["sarah", "--list", "--json"], server, tmp_path)               # --list needs no work folder
    assert p.returncode == 0 and json.loads(p.stdout)["validated"] == "4.15.5"
    # --json without --yes: the plan, nothing downloaded (what the assistant shows before asking)
    p = cli(["sarah", "--version", "4.15.1", "--json"], server, work)
    out = json.loads(p.stdout)
    assert p.returncode == 2 and out["plan"]["tested"] and out["plan"]["size"] and out["plan"]["target"] == "tools/SARAH"
    assert not server["programs"].exists() or not any(server["programs"].glob("SARAH-*"))
    p = cli(["sarah", "--version", "4.15.1", "--yes"], server, work)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "validated with HEPmate" in p.stderr and "SARAH → tools/SARAH (copy)" in p.stdout
    assert (work / "tools" / "SARAH" / "SARAH.m").is_file()
    cfg = yaml.safe_load((work / "workspace.yaml").read_text(encoding="utf-8"))
    pristine = server["programs"] / "SARAH-4.15.1"
    assert cfg["sarah"] == "tools/SARAH" and Path(cfg["copied_from"]["sarah"]) == pristine.resolve()
    man = json.loads((server["programs"] / "programs.json").read_text(encoding="utf-8"))
    arch = server["routes"]["/www.hepforge.org/archive/sarah/SARAH-4.15.1.tar.gz"][1]
    assert man["sarah"]["4.15.1"]["sha256"] == hashlib.sha256(arch).hexdigest()
    assert (server["programs"] / "downloads" / "SARAH-4.15.1.tar.gz").read_bytes() == arch
    # already set up: needs --force, which renames the old copy; the archive is not downloaded again
    p = cli(["sarah", "--version", "4.15.1", "--yes"], server, work)
    assert p.returncode == 3 and "use --force" in p.stderr
    n = sum(1 for m, path, _ in server["seen"] if m == "GET" and path.endswith("SARAH-4.15.2.tar.gz"))
    p = cli(["sarah", "--version", "4.15.2", "--yes", "--force"], server, work)
    assert p.returncode == 0, p.stderr
    assert "4.15.2" in (work / "tools" / "SARAH" / "SARAH.m").read_text(encoding="utf-8")
    assert any(d.name.startswith("SARAH.old-") for d in (work / "tools").iterdir())
    p = cli(["sarah", "--version", "4.15.2", "--yes", "--force"], server, work)
    assert p.returncode == 0 and "Already downloaded" in p.stderr, p.stdout + p.stderr
    assert sum(1 for m, path, _ in server["seen"] if m == "GET" and path.endswith("SARAH-4.15.2.tar.gz")) == n + 1
    # doctor sees it, with its version
    from hepmate import doctor
    sarah = next(r for r in doctor.collect(load_workspace(work), deep=False) if r["name"] == "SARAH")
    assert sarah["status"] == "ok" and sarah["version"] == "4.15.2"
    assert cli(["sarah", "--version", "9.9"], server, work).returncode == 1
    assert cli(["feynrules"], server, work).returncode == 2


@pytest.mark.posix_shell
def test_get_asks_the_version_and_confirmation(server, work, monkeypatch, capsys):
    monkeypatch.chdir(work)
    monkeypatch.setattr(programs, "stdin_is_terminal", lambda: True)
    answers = iter(["", "n"])                      # Enter = the validated version; then "no"
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert programs.main(["spheno"]) == 1
    out = capsys.readouterr().out
    assert "4.0.5" in out and "Enter = 4.0.5" not in out          # the prompt goes through input()
    assert "SPheno 4.0.5  ✓ validated with HEPmate" in out and not (work / "tools" / "SPheno").exists()
    answers = iter(["1", "y"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    assert programs.main(["spheno"]) == 0
    assert (work / "tools" / "SPheno" / "src" / "Control.F90").is_file()


@pytest.mark.posix_shell
def test_get_matchete_dsixtools_madgraph(server, work):
    for prog, version, target, marker in (("matchete", "0.6.1", "Matchete", "Kernel/init.m"),
                                          ("dsixtools", "2.0", "DsixTools", "DsixTools.m"),
                                          ("madgraph", "3.4.2", "MG5", "bin/mg5_aMC")):
        p = cli([prog, "--version", version, "--yes"], server, work)
        assert p.returncode == 0, prog + p.stdout + p.stderr
        assert (work / "tools" / target / marker).exists()
    # DsixTools: the evolution matrices are unzipped, as its own install.m does
    assert (work / "tools" / "DsixTools" / "Package" / "evolutionSMEFT.m").read_text(encoding="utf-8") == "(* matrix *)\n"
    assert os.access(work / "tools" / "MG5" / "bin" / "mg5_aMC", os.X_OK)
    from hepmate import doctor
    rows = {r["name"]: r for r in doctor.collect(load_workspace(work), deep=False)}
    assert rows["Matchete"]["version"] == "0.6.1" and rows["DsixTools"]["version"] == "2.0"
    assert rows["MadGraph5_aMC@NLO"]["version"] == "3.4.2"


@pytest.mark.posix_shell
def test_get_micromegas_compiles_the_copy_and_checks_compilers(server, work, monkeypatch, capsys):
    monkeypatch.chdir(work)
    real = programs.prerequisites
    monkeypatch.setattr(programs, "prerequisites", lambda key, ws=None: [
        dict(x, ok=False) if x["what"] == "C compiler" else x for x in real(key, ws)])
    assert programs.main(["micromegas", "--version", "6.0.1", "--yes"]) == 4      # stopped before downloading
    err = capsys.readouterr().err
    assert "needs C compiler" in err and not (server["programs"] / "downloads").exists()
    monkeypatch.setattr(programs, "prerequisites", real)
    assert programs.main(["micromegas", "--version", "6.0.1", "--yes"]) == 0
    out = capsys.readouterr()
    assert "md5" not in out.err and "micrOMEGAs → tools/micromegas" in out.out
    copy = work / "tools" / "micromegas"
    assert str(copy) in (copy / "include" / "microPath.h").read_text(encoding="utf-8")               # compiled in the copy
    assert not (server["programs"] / "micrOMEGAs-6.0.1" / "include" / "microPath.h").exists()   # original untouched
    # a checksum that does not match is refused
    server["routes"]["/zenodo.org/api/records/111/files/micromegas_6.0.1.tgz/content"] = \
        ("application/octet-stream", b"corrupted")
    p = programs.plan("micromegas", "6.0.1", None, None)
    with pytest.raises(programs.GetError, match="checksum"):
        programs.download(p["url"], server["programs"] / "x.tgz", md5=p["md5"])


@pytest.mark.posix_shell
def test_get_flavio_makes_its_own_environment(server, work, monkeypatch, capsys):
    calls = []

    def fake_run(cmd, say, cwd=None, env=None):
        calls.append([str(c) for c in cmd])
        if "venv" in cmd:
            py = programs._venv_python(Path(cmd[-1]))
            py.parent.mkdir(parents=True)
            py.write_text("#!/bin/sh\n", encoding="utf-8")
            py.chmod(0o755)
        return 0, []
    monkeypatch.setattr(programs, "_run", fake_run)
    monkeypatch.setattr(programs, "_can_make_venv", lambda: True)
    monkeypatch.setattr(programs, "venv_version", lambda py: "2.7.1" if any("flavio==2.7.1" in c for c in calls) else None)
    # a Python left by an earlier `python -m venv` that failed (no ensurepip): not taken as ready, made again
    half = programs._venv_python(server["programs"] / "python-flavio-2.7.1")
    half.parent.mkdir(parents=True)
    half.write_text("#!/bin/sh\n", encoding="utf-8")
    monkeypatch.chdir(work)
    assert programs.main(["flavio", "--version", "2.7.1", "--yes"]) == 0, capsys.readouterr()
    assert any("venv" in c for c in calls)
    pip = calls[-1]
    assert "flavio==2.7.1" in pip and "smelli" in pip and "wilson" in pip and "particle<0.25" in pip
    py = programs._venv_python(server["programs"] / "python-flavio-2.7.1")
    assert yaml.safe_load((work / "workspace.yaml").read_text(encoding="utf-8"))["flavio_python"] == str(py)
    assert "Into a virtual environment of its own" in capsys.readouterr().err


def test_flavio_particle_pin_only_below_2_8():
    # flavio 2.7.1 needs particle<0.25 (particle2022.csv); flavio 2.8.0 requires particle>=1.0.0, so the same pin
    # made its installation unsolvable (13 Dec 2026)
    assert programs.python_packages("flavio", "2.7.1") == ["wilson", "smelli", "particle<0.25"]
    for v in ("2.8.0", "2.8", "2.10.1", "3.0"):
        assert programs.python_packages("flavio", v) == ["wilson", "smelli"]
    assert programs.plan("flavio", "2.8.0", None, None)["python_packages"] == ["flavio==2.8.0", "wilson", "smelli"]


@pytest.mark.posix_shell
def test_get_flavio_checks_the_new_environment(server, work, monkeypatch, capsys):
    def fake_run(cmd, say, cwd=None, env=None):
        if "venv" in cmd:
            py = programs._venv_python(Path(cmd[-1]))
            py.parent.mkdir(parents=True)
            py.write_text("#!/bin/sh\n", encoding="utf-8")
        return 0, []
    monkeypatch.setattr(programs, "_run", fake_run)
    monkeypatch.setattr(programs, "_can_make_venv", lambda: True)
    monkeypatch.setattr(programs, "venv_version", lambda py: None)
    monkeypatch.chdir(work)
    assert programs.main(["flavio", "--version", "2.7.1", "--yes"]) == 1
    assert "does not import flavio 2.7.1" in capsys.readouterr().err
    assert "flavio_python" not in (yaml.safe_load((work / "workspace.yaml").read_text(encoding="utf-8")) or {})


@pytest.mark.posix_shell
def test_get_flavio_stops_without_uv_or_ensurepip(server, work, monkeypatch, capsys):
    """Debian/Ubuntu without python3.X-venv and without uv: stop before anything is created, with the command
    (seen on 29 Nov 2026 on the user's Ubuntu 22.04)."""
    monkeypatch.setattr(programs, "find_uv", lambda: None)
    monkeypatch.setattr(programs, "_can_make_venv", lambda: False)
    monkeypatch.setattr(programs, "_linux_family", lambda: "debian")
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(programs, "_run", lambda *a, **k: pytest.fail("nothing must run"))
    monkeypatch.chdir(work)
    assert programs.main(["flavio", "--version", "2.7.1", "--yes"]) == 4
    err = capsys.readouterr().err
    ver = f"{sys.version_info[0]}.{sys.version_info[1]}"
    assert f"sudo apt install python{ver}-venv" in err
    assert not (server["programs"] / "python-flavio-2.7.1").exists()


@pytest.mark.posix_shell
def test_find_uv_outside_the_path(monkeypatch, tmp_path):
    monkeypatch.setattr(programs.shutil, "which", lambda name: None)
    monkeypatch.setattr(programs.Path, "home", classmethod(lambda cls: tmp_path))
    assert programs.find_uv() is None
    uv = tmp_path / ".local" / "bin" / "uv"
    uv.parent.mkdir(parents=True)
    uv.write_text("#!/bin/sh\n", encoding="utf-8")
    uv.chmod(0o755)
    assert programs.find_uv() == str(uv)


@pytest.mark.posix_shell
def test_mathematica_is_only_explained(server, work):
    p = cli(["mathematica"], server, work)
    assert p.returncode == 0 and "licence" in p.stdout and "--wolframscript" in p.stdout


def test_install_command_per_system(monkeypatch, tmp_path):
    monkeypatch.setattr(programs, "_linux_family", lambda: "debian")
    monkeypatch.setattr(sys, "platform", "linux")
    assert programs.install_command(["gfortran", "X11 headers"]) == "sudo apt install gfortran libx11-dev"
    monkeypatch.setattr(programs, "_linux_family", lambda: "fedora")
    assert programs.install_command(["gfortran"]) == "sudo dnf install gcc-gfortran"
    monkeypatch.setattr(sys, "platform", "darwin")
    assert programs.install_command(["make", "gfortran"]) == "xcode-select --install ; brew install gcc make"


# ----------------------------------------------------------------------------- versions in the chain
@pytest.mark.posix_shell
def test_versions_of_the_programs_of_a_stage(server, work):
    assert cli(["spheno", "--version", "4.0.5", "--yes"], server, work).returncode == 0
    ws = load_workspace(work)
    assert runinfo.program_versions(ws, "spheno:build") == runinfo.program_versions(ws, "spheno_tev") == \
        {"SPheno": "4.0.5"}
    assert runinfo.program_versions(ws, "sarah:ufo") == {} and runinfo.program_versions(ws, "report") == {}
    from hepmate import doctor
    assert doctor.program_versions(ws, ["SARAH", "flavio"]) == {}            # not set up: left out


# ----------------------------------------------------------------------------- the assistant and the guide
@pytest.mark.posix_shell
def test_the_assistant_lists_asks_the_version_and_confirms(server, work):
    from hepmate.agent.tools import Context, Toolbox
    tb = Toolbox(work, max_chars=20000)
    asked = []
    no = Context(confirm=lambda reason, details=None: asked.append((reason, details)) or False)
    r = tb.call("hepmate", {"command": "get", "args": ["sarah", "--list"]}, no)        # no question
    assert not asked and r["returncode"] == 0 and r["result"]["validated"] == "4.15.5"
    assert [v["version"] for v in r["result"]["versions"]] == ["4.15.2", "4.15.1"]
    r = tb.call("hepmate", {"command": "get", "args": ["sarah"]}, no)
    assert "ask which one" in r["error"] and not asked
    r = tb.call("hepmate", {"command": "get", "args": ["sarah", "--version", "4.15.1", "--yes"]}, no)
    assert "did not confirm" in r["error"] and len(asked) == 1     # a --yes from the model changes nothing
    reason, details = asked[0]
    assert reason == "Download and add SARAH 4.15.1?"
    assert "From: https://sarah.hepforge.org/downloads/?f=SARAH-4.15.1.tar.gz" in details
    assert "validated with HEPmate" in details and "tools/SARAH" in details and "Licence: GNU LGPL" in details
    assert not (work / "tools" / "SARAH").exists()
    r = tb.call("hepmate", {"command": "get", "args": ["sarah", "--version", "4.15.1"], "wait": 60},
                Context(confirm=lambda reason, details=None: True))
    assert r["returncode"] == 0 and r["result"]["added"], r
    assert (work / "tools" / "SARAH" / "SARAH.m").is_file()
    r = tb.call("hepmate", {"command": "get", "args": ["sarah", "--version", "4.15.2"]}, no)
    assert "--force" in r["error"]                                 # already set up: said before asking
    r = tb.call("hepmate", {"command": "get", "args": ["mathematica"]}, no)
    assert r["returncode"] == 0 and "licence" in r["result"]["guide"]


@pytest.mark.posix_shell
def test_the_guide_downloads_a_program(server, work, tmp_path, monkeypatch):
    gr = pytest.importorskip("gradio")
    import time
    monkeypatch.setenv("HEPMATE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setitem(sys.modules, "keyring", None)
    from hepmate.agent.session import Session
    from hepmate.agent.ui import App
    s = Session(work)
    app = App(s, gr)
    app.build()
    upd, msg, done, box = app.guide_versions("dsixtools")
    assert upd["value"] == "2.1" and ("2.1 ✓ validated with HEPmate", "2.1") in upd["choices"]
    assert msg == "2 versions of DsixTools found." and not done["visible"] and not box["visible"]
    assert "licence" in app.guide_versions("mathematica")[1]
    box, text, msg = app.guide_get_ask("dsixtools", "2.1")
    assert box["visible"] and "Download and add DsixTools 2.1?" in text and "tools/DsixTools" in text
    box, msg = app.guide_get_run("dsixtools", "2.1")
    assert not box["visible"] and msg.startswith("⋯ Started: hepmate get dsixtools --version 2.1 --yes")
    job = next(j for j in s.toolbox.jobs.jobs.values() if j.label.startswith("hepmate get"))
    end = time.time() + 60
    while job.status == "running" and time.time() < end:
        time.sleep(0.1)
    assert job.returncode == 0, list(job.tail)
    assert app.guide_tick("", "dsixtools", "")[-1] == "✓ Done: hepmate get dsixtools --version 2.1 --yes"
    assert (work / "tools" / "DsixTools" / "Package" / "evolutionSMEFT.m").is_file()
    # with it set up, the plan says it replaces the copy, and the job gets --force
    box, text, msg = app.guide_get_ask("dsixtools", "2.1")
    assert "It replaces" in text


@pytest.mark.posix_shell
def test_doctor_names_the_downloaded_release(server, work):
    """DsixTools 2.1 still says 2.0 in its PacletInfo.m (seen on 29 Nov 2026): the release chosen in hepmate get
    is the version that doctor, status and all report."""
    arch = targz({"DsixTools-2.1/DsixTools/DsixTools.m": "(* *)\n",
                  "DsixTools-2.1/DsixTools/PacletInfo.m": 'Paclet[Version -> "2.0"]\n',
                  "DsixTools-2.1/DsixTools/Package/tools.m": "(* *)\n"})
    server["routes"]["/github.com/DsixTools/DsixTools/archive/refs/tags/v2.1.tar.gz"] = ("application/gzip", arch)
    assert cli(["dsixtools", "--version", "2.1", "--yes"], server, work).returncode == 0
    from hepmate import doctor
    ws = load_workspace(work)
    row = next(r for r in doctor.collect(ws, deep=False) if r["name"] == "DsixTools")
    assert row["version"] == "2.1" and runinfo.program_versions(ws, "dsixtools") == {"DsixTools": "2.1"}


@pytest.mark.posix_shell
def test_zenodo_pages(server, monkeypatch):
    """Zenodo gives at most 25 records per page without an account: the next pages are followed."""
    def rec(i):
        return {"id": 500 + i, "metadata": {"version": f"6.{i}", "publication_date": "2025-01-01"},
                "files": [{"key": f"micromegas_6.{i}.tgz", "size": 10}]}
    r = server["routes"]
    r["/zenodo.org/api/records/20267206/versions"] = ("application/json", json.dumps(
        {"hits": {"hits": [rec(i) for i in range(25)]},
         "links": {"next": "https://zenodo.org/api/records/20267206/versions?size=25&page=2"}}).encode())
    # the fake server drops the query, so page 2 is told apart by a route of its own
    monkeypatch.setattr(programs, "_json", (lambda orig: lambda url: (
        {"hits": {"hits": [rec(i) for i in range(25, 30)]}} if "page=2" in url else orig(url)))(programs._json))
    vs = programs.list_versions("micromegas")
    assert {v["version"] for v in vs} >= {"6.0", "6.24", "6.29"}


# ----------------------------------------------------------------------------- HiggsTools (step H2)
def higgstools_site(server):
    """The three gitlab repositories of HiggsTools on the fake server: code v1.3 and v1.4, hbdataset v1.7 and v1.8,
    hsdataset v1.1. Tags as on gitlab (v-prefixed)."""
    js = lambda o: ("application/json", json.dumps(o).encode())
    gz = lambda files: ("application/gzip", targz(files))
    r = server["routes"]
    api = "/gitlab.com/api/v4/projects/higgsbounds%2F"
    r[api + "higgstools/repository/tags"] = js([{"name": "v1.4"}, {"name": "v1.3",
                                                 "commit": {"committed_date": "2025-03-01T10:00:00"}}])
    r[api + "higgstools"] = js({"default_branch": "develop"})
    r[api + "hbdataset/repository/tags"] = js([{"name": "v1.8"}, {"name": "v1.7"}])
    r[api + "hsdataset/repository/tags"] = js([{"name": "v1.1"}])
    for name, tag, files in (("higgstools", "v1.3", {"CMakeLists.txt": "project(HiggsTools)\n", "pyproject.toml": "x\n",
                                                      "src/x.cpp": "//\n"}),
                             ("higgstools", "v1.4", {"CMakeLists.txt": "project(HiggsTools)\n"}),
                             ("hbdataset", "v1.7", {"LHC13/limit.json": "{}\n"}),
                             ("hbdataset", "v1.8", {"LHC13/limit.json": "{}\n"}),
                             ("hsdataset", "v1.1", {"LHC13/obs.json": "{}\n"})):
        r[f"/gitlab.com/higgsbounds/{name}/-/archive/{tag}/{name}-{tag}.tar.gz"] = gz(
            {f"{name}-{tag}-0123abcd/{k}": v for k, v in files.items()})


def fake_build(monkeypatch, calls):
    """``_run`` that makes the virtual environment and, at the pip step, a HiggsTools that imports (the fake
    package of test_higgstools) instead of compiling anything."""
    from higgstools_fakes import make_higgstools

    def fake_run(cmd, say, cwd=None, env=None):
        cmd = [str(c) for c in cmd]
        calls.append((cmd, dict(env or {})))
        if "venv" in cmd:
            py = programs._venv_python(Path(cmd[-1]))
            py.parent.mkdir(parents=True, exist_ok=True)
            py.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
            py.chmod(0o755)
        elif "install" in cmd:
            make_higgstools(Path(cmd[-1]).parent)               # <dest>/higgstools → <dest>
        return 0, []
    monkeypatch.setattr(programs, "_run", fake_run)
    monkeypatch.setattr(programs, "_can_make_venv", lambda: True)
    monkeypatch.setattr(programs, "find_uv", lambda: None)


def higgstools_ok(monkeypatch):
    monkeypatch.setattr(programs, "_cmake_version", lambda: (3, 22))
    monkeypatch.setattr(programs, "_have_python_headers", lambda: True)
    monkeypatch.setattr(programs.shutil, "which", lambda n: "/usr/bin/" + n)


@pytest.mark.posix_shell
def test_higgstools_versions_and_datasets(server, monkeypatch):
    higgstools_site(server)
    vs = programs.list_versions("higgstools")
    assert [v["version"] for v in vs] == ["1.4", "1.3", "develop"] and vs[1]["tested"] and vs[2]["branch"]
    assert programs.default_version(vs) == "1.3"
    higgstools_ok(monkeypatch)
    p = programs.plan("higgstools", "1.3", versions=vs)
    # the validated code takes the validated datasets, not the newest hbdataset (v1.8)
    assert [(x["name"], x["tag"]) for x in p["parts"]] == [("higgstools", "v1.3"), ("hbdataset", "v1.7"),
                                                             ("hsdataset", "v1.1")]
    assert p["tested"] and not p["notes"] and p["size"] and Path(p["dest"]).name == "HiggsTools-1.3"
    assert p["python_packages"] == ["pandas", str(Path(p["dest"]) / "higgstools")]
    text = programs.plan_text(p)
    assert text.count("From: ") == 3 and "virtual environment of its own" in text
    # another code version: the newest datasets, and a warning that the combination is not tested
    p = programs.plan("higgstools", "1.4", versions=vs)
    assert [x["tag"] for x in p["parts"]] == ["v1.4", "v1.8", "v1.1"] and not p["tested"]
    assert "this combination is not tested" in programs.plan_text(p)
    with pytest.raises(programs.GetError, match="three archives"):
        programs.plan("higgstools", "1.3", url="file:///tmp/higgstools.tar.gz")


@pytest.mark.posix_shell
def test_get_higgstools_end_to_end(server, work, monkeypatch, capsys):
    higgstools_site(server)
    higgstools_ok(monkeypatch)
    calls = []
    fake_build(monkeypatch, calls)
    monkeypatch.chdir(work)
    assert programs.main(["higgstools", "--version", "1.3", "--yes"]) == 0, capsys.readouterr()
    dest = server["programs"] / "HiggsTools-1.3"
    assert (dest / "higgstools" / "CMakeLists.txt").is_file() and (dest / "hbdataset" / "LHC13").is_dir()
    assert (dest / "VERSIONS").read_text(encoding="utf-8") == "higgstools v1.3\nhbdataset v1.7\nhsdataset v1.1\n"
    pip, env = calls[-1]
    assert pip[-2:] == ["pandas", str(dest / "higgstools")] and int(env["CMAKE_BUILD_PARALLEL_LEVEL"]) >= 1
    # scikit-build 1.0 leaves Higgs._Higgs out of the wheel (beta test, 7 Dec 2026): kept below 1.0
    assert Path(env["PIP_CONSTRAINT"]).read_text(encoding="utf-8") == "scikit-build<1\n"
    # added to the work folder with hepmate init --higgstools-src: datasets copied, the venv's Python recorded
    cfg = yaml.safe_load((work / "workspace.yaml").read_text(encoding="utf-8"))
    assert cfg["higgstools"] == "tools/HiggsTools" and cfg["higgstools_python"] == str(dest / "venv" / "bin" / "python")
    assert (work / "tools" / "HiggsTools" / "VERSIONS").read_text(encoding="utf-8") == "hbdataset v1.7\nhsdataset v1.1\n"
    man = json.loads((server["programs"] / "programs.json").read_text(encoding="utf-8"))["higgstools"]["1.3"]
    assert set(man["sha256"]) == {"higgstools", "hbdataset", "hsdataset"} and len(man["parts"]) == 3
    from hepmate import doctor
    row = next(r for r in doctor.collect(load_workspace(work), deep=False) if r["name"] == "HiggsTools")
    assert row["status"] == "ok" and row["version"] == "1.3.0 (HB v1.7, HS v1.1)", row
    # a second time: already downloaded and compiled, nothing is built again
    n = len(calls)
    assert programs.main(["higgstools", "--version", "1.3", "--yes", "--force"]) == 0
    assert len(calls) == n and "Already downloaded and compiled" in capsys.readouterr().err


@pytest.mark.posix_shell
def test_get_higgstools_checks_the_compilers_first(server, work, monkeypatch, capsys):
    higgstools_site(server)
    monkeypatch.setattr(programs, "_cmake_version", lambda: (3, 16))
    monkeypatch.setattr(programs, "_have_python_headers", lambda: False)
    monkeypatch.setattr(programs, "_linux_family", lambda: "debian")
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(programs.shutil, "which", lambda n, *a, **k: f"/usr/bin/{n}" if n in ("g++", "c++") else None)
    monkeypatch.setattr(programs, "_run", lambda *a, **k: pytest.fail("nothing must run"))
    monkeypatch.chdir(work)
    assert programs.main(["higgstools", "--version", "1.3", "--yes"]) == 4
    err = capsys.readouterr().err
    assert "needs cmake, Python headers" in err and "found: 3.16" in err
    assert "sudo apt install cmake python3." in err and "-dev" in err
    assert not any(p.endswith(".tar.gz") for m, p, _ in server["seen"] if m == "GET")


def test_doctor_proposes_hepmate_get_higgstools(work):
    from hepmate import doctor
    ws = load_workspace(work)
    rows = doctor.add_fixes(doctor.collect(ws, deep=False), ws)
    assert next(r for r in rows if r["name"] == "HiggsTools")["fix"].endswith("get higgstools")


# ----------------------------------------------------------------------------- Z'-explorer (step Z2)
def zprime_site(server, tmp_path):
    """GitHub as Z'-explorer has it (2 Dec 2026): no releases, the default branch main, and its archive with the
    program in "Z'-explorer 2.0/" (the fake of tests/zprime_fakes.py, whose makefile 'compiles' by copying)."""
    from zprime_fakes import make_zprime
    src = make_zprime(tmp_path / "zsrc" / "Z--explorer-2.0-main").parent
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        tf.add(src, arcname="Z--explorer-2.0-main")
    js = lambda o: ("application/json", json.dumps(o).encode())
    r = server["routes"]
    r["/api.github.com/repos/ro-sanda/Z--explorer-2.0/releases"] = js([])
    r["/api.github.com/repos/ro-sanda/Z--explorer-2.0"] = js({"default_branch": "main"})
    r["/api.github.com/repos/ro-sanda/Z--explorer-2.0/commits/main"] = js(
        {"sha": "20918157c14c494a6eecea1fc22d3f2a2651e4a0", "commit": {"committer": {"date": "2024-07-22T14:44:16Z"}}})
    r["/github.com/ro-sanda/Z--explorer-2.0/archive/refs/heads/main.tar.gz"] = ("application/gzip", buf.getvalue())


@pytest.mark.posix_shell
def test_get_zprime_end_to_end(server, work, tmp_path, monkeypatch, capsys):
    zprime_site(server, tmp_path)
    assert programs.resolve_key("Z'-explorer") == "zprime" and programs.resolve_key("zprime") == "zprime"
    vs = programs.list_versions("zprime")
    assert [v["version"] for v in vs] == ["main"] and vs[0]["commit"] == "2091815" and vs[0]["branch"]
    assert vs[0]["tested"] and "validated with HEPmate" in programs.versions_text("zprime", vs)
    monkeypatch.chdir(work)
    real = programs.prerequisites
    monkeypatch.setattr(programs, "prerequisites", lambda key, ws=None: [
        dict(x, ok=False) if x["what"] == "C++ compiler" else x for x in real(key, ws)])
    assert programs.main(["zprime", "--version", "main", "--yes"]) == 4            # stopped before downloading
    assert "needs C++ compiler" in capsys.readouterr().err and not (server["programs"] / "downloads").exists()
    monkeypatch.setattr(programs, "prerequisites", real)
    p = programs.plan("zprime", "main", None, load_workspace(work), vs)
    assert p["tested"] and "validated with HEPmate" in programs.plan_text(p)
    assert p["dest"].endswith("Zprime-explorer-main") and p["target"] == "tools/Zprime"
    assert programs.main(["zprime", "--version", "main", "--yes"]) == 0
    out = capsys.readouterr().out
    assert "Z'-explorer 2.0 (main 2091815) → tools/Zprime" in out
    assert "not the one HEPmate was validated with (sha256 b1fdf352ff51)" in out     # the fake archive differs
    copy = server["programs"] / "Zprime-explorer-main"
    assert (copy / "lib" / "program.cpp").is_file() and (copy / "VERSION").read_text(encoding="utf-8").strip() == "2.0 (main 2091815)"
    assert (work / "tools" / "Zprime" / "program.out").is_file()                   # compiled in the copy
    assert not (copy / "program.out").exists()
    ws = load_workspace(work)
    assert runinfo.program_versions(ws, "zprime")["Z'-explorer"] == "2.0 (main 2091815)"


def test_doctor_proposes_hepmate_get_zprime(work):
    from hepmate import doctor
    rows = {r["name"]: r for r in doctor.collect(load_workspace(work), deep=False)}
    assert rows["Z'-explorer"]["status"] == "unconfigured" and "get zprime" in rows["Z'-explorer"]["fix"]


@pytest.mark.posix_shell
def test_zprime_branch_that_moved_on_is_not_validated(server, tmp_path):
    zprime_site(server, tmp_path)
    server["routes"]["/api.github.com/repos/ro-sanda/Z--explorer-2.0/commits/main"] = (
        "application/json", json.dumps({"sha": "abcdef0123456789", "commit": {"committer": {"date": "2027-01-01"}}}).encode())
    vs = programs.list_versions("zprime")
    assert not vs[0]["tested"] and "not the validated commit 2091815" in vs[0]["note"]
    p = programs.plan("zprime", "main", None, None, vs)
    assert not p["tested"] and "validated with main (2091815)" in programs.plan_text(p)


# ----------------------------------------------------------------------------- Sym2Int (step S2)
def _zip_with_modes(entries):
    """A zip from [(name, data or None for a folder, mode)], as the real ones of GroupMath (read-only folders)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data, mode in entries:
            info = zipfile.ZipInfo(name)
            info.external_attr = (mode | (0o40000 if data is None else 0o100000)) << 16
            z.writestr(info, b"" if data is None else data)
    return buf.getvalue()


def sym2int_site(server):
    """renatofonseca.net as it was on 5 Dec 2026: two download pages with links ProgramVersions/<name>.zip; a
    Sym2Int zip holds Sym2Int.m and README with no folder (2.4 here with the name sym2Int.m, to check the
    renaming); a GroupMath zip holds the folder GroupMath/ with read-only folders, and the PacletInfo.m of 1.1.3
    still says 1.1.2 (as in the real one)."""
    page = lambda files: ("text/html", ('<html><a href="/index.php">home</a>' + "".join(
        f'<a href="ProgramVersions/{f}"><img src="../images/Link_Normal.jpg"></a>' for f in files) +
        "</html>").encode())
    r = server["routes"]
    r["/renatofonseca.net/sym2int/downloads.php"] = page(["Sym2Int-2.4.zip", "Sym2Int-2.3.zip", "Sym2Int-2.2.zip"])
    r["/renatofonseca.net/groupmath/downloads.php"] = page(["GroupMath-1.1.3.zip", "GroupMath-1.1.2.zip"])
    for v, name in (("2.3", "Sym2Int.m"), ("2.4", "sym2Int.m"), ("2.2", "Sym2Int.m")):
        r[f"/renatofonseca.net/sym2int/ProgramVersions/Sym2Int-{v}.zip"] = ("application/zip", zipped({
            "README": f"Program version: \tSym2Int {v}\nDate:\t\t\t\t05 March 2024\n",
            name: f'AppendTo[result,Row[{{"Version: {v}"}}]];\n'}))
    for v in ("1.1.2", "1.1.3"):
        r[f"/renatofonseca.net/groupmath/ProgramVersions/GroupMath-{v}.zip"] = ("application/zip", _zip_with_modes([
            ("GroupMath/", None, 0o555), ("GroupMath/Kernel/", None, 0o555),
            ("GroupMath/Kernel/init.m", b"(* fake *)\n", 0o644), ("GroupMath/GroupMath.m", b"(* fake *)\n", 0o644),
            ("GroupMath/PacletInfo.m", b'Paclet[Name -> "GroupMath", Version -> "1.1.2"]\n', 0o644),
            ("GroupMath/README.md", f"Program version: \tGroupMath {v}\n".encode(), 0o644),
            ("GroupMath/Documentation/", None, 0o555), ("GroupMath/Documentation/x.nb", b"x", 0o644)]))


@pytest.mark.posix_shell
def test_sym2int_versions_and_plan(server):
    sym2int_site(server)
    assert programs.resolve_key("Sym2Int") == "sym2int" and programs.resolve_key("GroupMath") == "sym2int"
    vs = programs.list_versions("sym2int")
    assert [v["version"] for v in vs] == ["2.4", "2.3", "2.2"] and [v["tested"] for v in vs] == [True, True, False]
    assert vs[1]["url"] == "https://renatofonseca.net/sym2int/ProgramVersions/Sym2Int-2.3.zip"
    assert programs.default_version(vs) == "2.4"                             # the newest validated pair
    for v, g in (("2.4", "1.1.3"), ("2.3", "1.1.2")):                        # the two validated pairs
        p = programs.plan("sym2int", v, None, None, vs)
        assert [(x["label"], x["version"], x["tested"]) for x in p["parts"]] == [("Sym2Int", v, True),
                                                                                 ("GroupMath", g, True)]
        assert p["dest"].endswith("Sym2Int-" + v) and not p["notes"] and p["size"]
        text = programs.plan_text(p)
        assert "validated with HEPmate" in text and f"(GroupMath {g})" in text and "GroupMath: GNU GPL 3.0" in text
        assert "compiled" not in text
    p = programs.plan("sym2int", "2.2", None, None, vs)                      # the newest GroupMath, with a note
    assert p["parts"][1]["version"] == "1.1.3" and not p["parts"][0]["tested"] and not p["parts"][1]["tested"]
    assert "validated with Sym2Int 2.4 and GroupMath 1.1.3; this combination is not tested" in programs.plan_text(p)


@pytest.mark.posix_shell
def test_get_sym2int_end_to_end(server, work, monkeypatch, capsys):
    sym2int_site(server)
    monkeypatch.chdir(work)
    assert programs.main(["sym2int", "--version", "2.3", "--yes"]) == 0
    out = capsys.readouterr().out
    assert "(Sym2Int 2.3)" in out and "(GroupMath 1.1.2)" in out
    assert "not the one HEPmate was validated with (sha256 c195d99818dd)" in out     # the fake zips differ
    copy = server["programs"] / "Sym2Int-2.3"
    assert (copy / "Sym2Int" / "Sym2Int.m").is_file() and (copy / "Sym2Int" / "README").is_file()
    assert (copy / "GroupMath" / "Kernel" / "init.m").is_file()
    assert (copy / "VERSIONS").read_text(encoding="utf-8") == "Sym2Int 2.3\nGroupMath 1.1.2\n"
    assert os.access(copy / "GroupMath" / "Kernel", os.W_OK)                     # read-only folders made writable
    tool = work / "tools" / "Sym2Int"
    assert (tool / "Sym2Int" / "Sym2Int.m").is_file() and (tool / "GroupMath" / "GroupMath.m").is_file()
    from hepmate import doctor
    rows = {r["name"]: r for r in doctor.collect(load_workspace(work), deep=False)}
    assert rows["Sym2Int"]["status"] == "ok" and rows["Sym2Int"]["version"] == "2.3 (GroupMath 1.1.2)"
    man = json.loads((server["programs"] / "programs.json").read_text(encoding="utf-8"))["sym2int"]["2.3"]
    assert [x["version"] for x in man["parts"]] == ["2.3", "1.1.2"] and set(man["sha256"]) == {"sym2int", "groupmath"}
    # another version, replacing the copy of the work folder: sym2Int.m renamed, GroupMath's version from README.md
    assert programs.main(["sym2int", "--version", "2.4", "--yes", "--force"]) == 0
    assert "not the one HEPmate was validated with (sha256 e8de8fb70f47)" in capsys.readouterr().out
    copy = server["programs"] / "Sym2Int-2.4"
    names = os.listdir(copy / "Sym2Int")              # by name: macOS folders do not tell the case apart
    assert "Sym2Int.m" in names and "sym2Int.m" not in names
    rows = {r["name"]: r for r in doctor.collect(load_workspace(work), deep=False)}
    assert rows["Sym2Int"]["version"] == "2.4 (GroupMath 1.1.3)"
    assert runinfo.program_versions(load_workspace(work), "sym2int")["Sym2Int"] == "2.4 (GroupMath 1.1.3)"
    shutil.rmtree(server["programs"] / "Sym2Int-2.3")                             # removable


def test_doctor_proposes_hepmate_get_sym2int(work):
    from hepmate import doctor
    rows = {r["name"]: r for r in doctor.collect(load_workspace(work), deep=False)}
    assert rows["Sym2Int"]["status"] == "unconfigured" and rows["Sym2Int"]["fix"].endswith("get sym2int")


# ----------------------------------------------------------------------------- sites that only let browsers through
# hepforge since 6 Dec 2026: Anubis answers HTTP 200 with a proof-of-work page, to HEPmate's User-Agent and to curl's
ANUBIS = (b'<!doctype html><html><head><link rel="stylesheet" href="/.within.website/x/xess/xess.min.css?cachebuster='
          b'v1.28.2"></head><body><h1>Making sure you&#39;re not a bot!</h1><a href="/.within.website/x/cmd/anubis/api/'
          b'honeypot/9cbd55e9/init">x</a><a href="https://en.wikipedia.org/wiki/Proof_of_work">x</a>'
          b'<a href="https://github.com/TecharoHQ/anubis">Anubis</a><a href="https://techaro.lol">Techaro</a></body>'
          b'</html>')


def _sarah(version):
    return archives()["SARAH-4.15.2.tar.gz"] if version == "4.15.2" else archives()["SARAH-4.15.1.tar.gz"]


@pytest.mark.posix_shell
def test_anubis_on_the_listing_switches_to_the_users_download(server, work, tmp_path, monkeypatch):
    dl = tmp_path / "Descargas"
    dl.mkdir()
    monkeypatch.setenv("HEPMATE_DOWNLOADS_DIR", str(dl))
    server["routes"]["/sarah.hepforge.org/downloads/"] = ("text/html", ANUBIS)
    with pytest.raises(programs.BrowserNeeded) as e:
        programs.list_versions("sarah")
    msg = str(e.value)
    assert "https://sarah.hepforge.org/downloads/" in msg and "SARAH-4.15.5.tar.gz" in msg and str(dl) in msg
    # the whole site is behind it: the other addresses are not tried
    assert not any("www.hepforge.org" in path for _, path, _ in server["seen"])
    assert programs._fetch.__name__ and programs.antibot(ANUBIS) and not programs.antibot(b"<html>login</html>")
    # nothing downloaded yet: what to do, and stop
    p = cli(["sarah", "--version", "4.15.2", "--yes"], server, work)
    assert p.returncode == 1 and "SARAH-4.15.2.tar.gz" in p.stderr and "only lets web browsers through" in p.stderr
    p = cli(["sarah", "--list", "--json"], server, work)
    out = json.loads(p.stdout)
    assert p.returncode == 1 and out["browser_needed"]["page"] == "https://sarah.hepforge.org/downloads/"
    assert out["browser_needed"]["archive"] == "SARAH-4.15.5.tar.gz" and out["browser_needed"]["found"] == []
    # the user saves two archives (and other files) in the Downloads folder: only matching names are taken
    (dl / "SARAH-4.15.2.tar.gz").write_bytes(_sarah("4.15.2"))
    (dl / "SARAH-4.15.1.tar.gz").write_bytes(ANUBIS)          # a browser that saved the anti-bot page
    (dl / "SARAH-4.15.2 (1).tar.gz").write_bytes(b"x")
    (dl / "notes.txt").write_text("x", encoding="utf-8")
    assert [v["version"] for v in programs.browser_versions("sarah")] == ["4.15.2", "4.15.1"]
    p = cli(["sarah", "--list"], server, work)
    assert p.returncode == 0 and "in your Downloads folder" in p.stdout and "4.15.2" in p.stdout, p.stderr
    p = cli(["sarah", "--version", "4.15.2", "--json"], server, work)
    plan = json.loads(p.stdout)["plan"]
    assert plan["browser"] and plan["url"] == (dl / "SARAH-4.15.2.tar.gz").resolve().as_uri()
    p = cli(["sarah", "--version", "4.15.2", "--yes"], server, work)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "your download from https://sarah.hepforge.org/downloads/" in p.stderr
    assert "4.15.2" in (work / "tools" / "SARAH" / "SARAH.m").read_text(encoding="utf-8")
    man = json.loads((server["programs"] / "programs.json").read_text(encoding="utf-8"))
    assert man["sarah"]["4.15.2"]["from_browser"] and \
        man["sarah"]["4.15.2"]["sha256"] == hashlib.sha256((dl / "SARAH-4.15.2.tar.gz").read_bytes()).hexdigest()
    # the saved web page is refused before it is unpacked
    p = cli(["sarah", "--version", "4.15.1", "--yes", "--force"], server, work)
    assert p.returncode == 1 and "is a web page, not the archive" in p.stderr
    # an archive saved elsewhere, with --url
    other = tmp_path / "other" / "SARAH-4.15.1.tar.gz"
    other.parent.mkdir()
    other.write_bytes(_sarah("4.15.1"))
    p = cli(["sarah", "--url", other.as_uri(), "--yes", "--force"], server, work)
    assert p.returncode == 0, p.stderr


@pytest.mark.posix_shell
def test_anubis_on_the_download_after_a_listing(server, work, tmp_path, monkeypatch):
    """The listing works and the download meets the page: first the download, then the user's archive."""
    dl = tmp_path / "Downloads"
    dl.mkdir()
    monkeypatch.setenv("HEPMATE_DOWNLOADS_DIR", str(dl))
    server["routes"]["/www.hepforge.org/archive/sarah/SARAH-4.15.1.tar.gz"] = ("text/html", ANUBIS)
    p = programs.plan("sarah", "4.15.1")
    assert not p["browser"] and p["browser_file"] is None
    with pytest.raises(programs.BrowserNeeded, match="download SARAH-4.15.1.tar.gz into"):
        programs.fetch(p, say=lambda s: None)
    assert any(path.endswith("f=SARAH-4.15.1.tar.gz") for m, path, _ in server["seen"] if m == "GET")
    (dl / "SARAH-4.15.1.tar.gz").write_bytes(_sarah("4.15.1"))
    p = programs.plan("sarah", "4.15.1")
    assert "If sarah.hepforge.org asks for a browser: your download" in programs.plan_text(p)
    said = []
    res = programs.fetch(p, say=said.append)
    assert res["from_browser"] and (Path(res["dir"]) / "SARAH.m").is_file()
    assert any("only lets web browsers through: using your download" in s for s in said)
    # an anti-bot page that answers with an HTTP error is recognised too
    server["routes"]["/sarah.hepforge.org/downloads/"] = (403, ANUBIS)
    with pytest.raises(programs.BrowserNeeded):
        programs.list_versions("sarah")


@pytest.mark.posix_shell
def test_pinned_archive_of_a_browser_download(server, work, tmp_path, monkeypatch):
    dl = tmp_path / "dl"
    dl.mkdir()
    monkeypatch.setenv("HEPMATE_DOWNLOADS_DIR", str(dl))
    server["routes"]["/sarah.hepforge.org/downloads/"] = ("text/html", ANUBIS)
    (dl / "SARAH-4.15.1.tar.gz").write_bytes(_sarah("4.15.1"))
    good = hashlib.sha256((dl / "SARAH-4.15.1.tar.gz").read_bytes()).hexdigest()
    monkeypatch.setitem(programs.RECIPES["sarah"], "sha256", {"4.15.1": "0" * 64})
    said = []
    res = programs.fetch(programs.plan("sarah", "4.15.1"), say=said.append)
    assert res["sha256"] == good and any("not the one HEPmate was validated with" in s for s in said)
    monkeypatch.setitem(programs.RECIPES["sarah"], "sha256", {"4.15.1": good})
    said = []
    programs.fetch(programs.plan("sarah", "4.15.1"), say=said.append, force=True)
    assert not any("not the one HEPmate was validated with" in s for s in said)


def test_downloads_folder_of_the_desktop(monkeypatch, tmp_path):
    monkeypatch.delenv("HEPMATE_DOWNLOADS_DIR", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))              # the home folder on Windows
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    (tmp_path / ".config").mkdir()
    (tmp_path / ".config" / "user-dirs.dirs").write_text('XDG_DESKTOP_DIR="$HOME/Escritorio"\n'
                                                         'XDG_DOWNLOAD_DIR="$HOME/Descargas"\n', encoding="utf-8")
    assert programs.downloads_dirs() == []                   # neither exists yet
    (tmp_path / "Descargas").mkdir()
    (tmp_path / "Downloads").mkdir()
    assert programs.downloads_dirs() == [tmp_path / "Descargas", tmp_path / "Downloads"]


@pytest.mark.posix_shell
def test_the_assistant_and_the_guide_when_the_site_wants_a_browser(server, work, tmp_path, monkeypatch):
    from hepmate.agent.tools import Context, Toolbox
    dl = tmp_path / "dl"
    dl.mkdir()
    monkeypatch.setenv("HEPMATE_DOWNLOADS_DIR", str(dl))
    server["routes"]["/sarah.hepforge.org/downloads/"] = ("text/html", ANUBIS)
    tb = Toolbox(work, max_chars=20000)
    asked = []
    no = Context(confirm=lambda reason, details=None: asked.append((reason, details)) or False)
    r = tb.call("hepmate", {"command": "get", "args": ["sarah", "--list"]}, no)
    assert r["returncode"] == 1 and r["result"]["browser_needed"]["archive"] == "SARAH-4.15.5.tar.gz"
    r = tb.call("hepmate", {"command": "get", "args": ["sarah", "--version", "4.15.2"]}, no)
    assert "only lets web browsers through" in r["error"] and "Do not look for the file yourself" in r["error"]
    assert not asked
    (dl / "SARAH-4.15.2.tar.gz").write_bytes(_sarah("4.15.2"))
    r = tb.call("hepmate", {"command": "get", "args": ["sarah", "--version", "4.15.2"]}, no)
    assert "did not confirm" in r["error"] and "your download from https://sarah.hepforge.org/downloads/" in asked[0][1]
    # the guide
    gr = pytest.importorskip("gradio")
    monkeypatch.setenv("HEPMATE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setitem(sys.modules, "keyring", None)
    from hepmate.agent.session import Session
    from hepmate.agent.ui import App
    (dl / "SARAH-4.15.2.tar.gz").unlink()
    app = App(Session(work), gr)
    app.build()
    upd, msg, done, box = app.guide_versions("sarah")
    assert upd["choices"] == [] and done["visible"] and box["visible"]
    assert "[Open the download page](https://sarah.hepforge.org/downloads/)" in msg and "I have downloaded it" in msg
    (dl / "SARAH-4.15.2.tar.gz").write_bytes(_sarah("4.15.2"))
    upd, msg, done, box = app.guide_versions("sarah")                     # «I have downloaded it»
    assert upd["value"] == "4.15.2" and "Archives of SARAH in your Downloads folder: 4.15.2" in msg
    box_, text, _ = app.guide_get_ask("sarah", "4.15.2")
    assert box_["visible"] and "your download from" in text
    other = tmp_path / "elsewhere" / "SARAH-4.15.1.tar.gz"
    other.parent.mkdir()
    other.write_bytes(_sarah("4.15.1"))
    box_, text, _ = app.guide_get_ask("sarah", "4.15.2", str(other))     # the box wins over the list
    assert box_["visible"] and "SARAH 4.15.1" in text
    box_, msg = app.guide_get_run("sarah", "4.15.2", str(other))
    assert msg.startswith("⋯ Started: hepmate get sarah --version 4.15.1 --url file://")
    assert "✗" in app.guide_get_ask("sarah", None, str(tmp_path / "missing.tar.gz"))[2]


def test_versions_validated_for_1_0():
    """Task 1 of the road to 1.0 (6 Dec 2026): the newest SARAH, SPheno and MadGraph are proposed, the ones validated
    before stay validated, and the archives of the new ones are pinned."""
    for key, new, old in (("sarah", "4.15.5", "4.15.1"), ("spheno", "4.0.8", "4.0.5"), ("madgraph", "3.8.1", "3.4.2"),
                          ("dsixtools", "2.1.1", "2.1")):
        r = programs.RECIPES[key]
        assert r["tested"] == new and (old is None or old in r["also_tested"])
        assert key == "dsixtools" or len(r["sha256"][new]) == 64
    vs = [{"version": "4.15.5", "tested": True}, {"version": "4.15.1", "tested": True}]
    assert programs.default_version(vs) == "4.15.5"


@pytest.mark.posix_shell
def test_higgstools_without_its_extension_is_refused(server, work, monkeypatch, capsys):
    higgstools_site(server)
    higgstools_ok(monkeypatch)
    calls = []
    fake_build(monkeypatch, calls)
    from hepmate import doctor
    monkeypatch.setattr(doctor, "higgstools_import_problem",
                        lambda py, timeout=120: "ModuleNotFoundError: No module named 'Higgs._Higgs'")
    monkeypatch.chdir(work)
    assert programs.main(["higgstools", "--version", "1.3", "--yes"]) != 0
    assert "Higgs._Higgs" in capsys.readouterr().err
    assert "higgstools" not in (yaml.safe_load((work / "workspace.yaml").read_text(encoding="utf-8")) or {})
