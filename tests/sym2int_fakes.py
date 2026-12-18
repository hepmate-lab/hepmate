"""A fake Sym2Int for the tests: an installation layout (Sym2Int/ and GroupMath/ as in Mathematica's Applications
folder) and a fake wolframscript that answers the script of hepmate/steps/sym2int.py with the real output of Sym2Int
2.3 recorded on 5 Dec 2026 (tests/data/sym2int/probe_results.json). The fake checks the input it gets: the fields
of the script must be those of the recorded run, in the same order and with the same Dynkin labels."""
import json
import os
import sys
import textwrap
from pathlib import Path
from fakeexe import fake_program

DATA = Path(__file__).resolve().parent / "data" / "sym2int" / "probe_results.json"

# the input of the recorded runs (as the probe wrote it), by model: name -> (gauge group line, field rows)
EXPECTED_ROWS = {
    "scotogenic": ['{"Q", {{1, 0}, {1}, 1/6}, "L", "C", 3}', '{"uc", {{0, 1}, {0}, -2/3}, "L", "C", 3}',
                   '{"dc", {{0, 1}, {0}, 1/3}, "L", "C", 3}', '{"L", {{0, 0}, {1}, -1/2}, "L", "C", 3}',
                   '{"ec", {{0, 0}, {0}, 1}, "L", "C", 3}', '{"H", {{0, 0}, {1}, 1/2}, "S", "C", 1}',
                   '{"N", {{0, 0}, {0}, 0}, "L", "C", 3}', '{"eta", {{0, 0}, {1}, 1/2}, "S", "C", 1}'],
    "dm7": ['{"phi", {{0, 0}, {6}, 0}, "S", "R", 1}'],
}


def make_install(root, version="2.3", gm_version="1.1.2", groupmath=True):
    """An 'Applications' folder with Sym2Int/ (Sym2Int.m, README) and GroupMath/ (GroupMath.m, Kernel/init.m,
    PacletInfo.m, Documentation/). Returns the Sym2Int folder."""
    apps = Path(root)
    s2i = apps / "Sym2Int"
    s2i.mkdir(parents=True)
    (s2i / "Sym2Int.m").write_text(f'(* fake *)\nAppendTo[result,Row[{{"Version: {version} (06/October/2023)"}}]];\n',
                                   encoding="utf-8")
    (s2i / "README").write_text(f"Program version: \tSym2Int {version}\nDate:\t\t\t\t06 October 2023\n",
                                encoding="utf-8")
    if groupmath:
        gm = apps / "GroupMath"
        (gm / "Kernel").mkdir(parents=True)
        (gm / "Documentation" / "English").mkdir(parents=True)
        (gm / "Documentation" / "English" / "big.nb").write_text("x" * 1000, encoding="utf-8")
        (gm / "GroupMath.m").write_text("BeginPackage[\"GroupMath`\"];\n", encoding="utf-8")
        (gm / "Kernel" / "init.m").write_text("(* fake *)\n", encoding="utf-8")
        (gm / "PacletInfo.m").write_text(f'Paclet[Name -> "GroupMath", Version -> "{gm_version}"]\n', encoding="utf-8")
    return s2i


FAKE = r'''
import json, re, sys, time, os
DATA = {data!r}
MODE = {mode!r}
script = open(sys.argv[sys.argv.index("-file") + 1], encoding="utf-8").read()
print("HEPMATE_S2I_BEGIN")
if MODE == "noload":
    print("Get::noopen: Cannot open Sym2Int.m."); sys.exit(1)
assert re.search(r'Get\["[^"]*/Sym2Int/Sym2Int\.m"\]', script), "Sym2Int.m is not loaded from the copy"
assert re.search(r'PrependTo\[\$Path, "[^"]*Sym2Int"\]', script), "the copy is not first in $Path"
print("HEPMATE_S2I_LOADED")
if MODE == "hang":
    time.sleep(30)
rows = [ln.strip() for ln in script.splitlines() if ln.startswith('  {{"')]
rows = [r[:-2] if r.endswith("}};") else r.rstrip(",") for r in rows]
names = [re.match(r'\{{"([^"]+)"', r).group(1) for r in rows]
order = int(re.search(r"MaxOrder -> (\d+)", script).group(1))
out = re.search(r'Export\["([^"]+)"', script).group(1)
data = json.load(open(DATA))
hit = None
for key, run in data["runs"].items():
    if run["fields"] == names and key.endswith("_d%d" % order):
        hit = key
if MODE == "notalist":
    res = {{"ok": False, "seconds_load": 1.4, "seconds": 0.01, "groupmath": "x", "result": "GenerateListOfCouplings"}}
elif hit is None:
    print("no recorded run for", names, order); sys.exit(3)
else:
    model = hit.rsplit("_d", 1)[0]
    expect = {expected!r}.get(model, [])
    for e in expect:
        assert e in rows, ("input differs from the recorded run", e, rows)
    res = {{"ok": True, "seconds_load": data["seconds_load"], "seconds": data["runs"][hit]["seconds"],
           "groupmath": os.path.dirname(out), "result": data["runs"][hit]["result"]}}
if MODE == "garbled":
    res["result"] = res["result"].replace("True", "Sqrt[2]", 1)
open(out, "w").write(json.dumps(res))
print("HEPMATE_S2I_FINISHED")
'''


def make_wolframscript(folder, mode="ok"):
    """An executable fake wolframscript in ``folder``. ``mode``: ok, noload (Sym2Int does not load), hang (sleeps),
    notalist (Sym2Int returns something else), garbled (a result that cannot be read)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    return fake_program(folder / "wolframscript",
                        f"#!{sys.executable}\n" + textwrap.dedent(FAKE.format(data=str(DATA), mode=mode,
                                                                                expected=EXPECTED_ROWS)))


def recorded(key):
    """The recorded raw result of a run (e.g. 'scotogenic_d4')."""
    return json.loads(DATA.read_text(encoding="utf-8"))["runs"][key]["result"]
