"""Columns of decay widths and branching ratios (hepmate.decays) in scans, fits, the likelihood, derived: and plots."""
import json
import stat
from pathlib import Path

import pytest

from hepmate import decays as dc
from hepmate import likelihood as lk
from hepmate import load_model
from hepmate import plot as pl
from hepmate import scan as sc
from hepmate import slha
from hepmate.workspace import Workspace

ROOT = Path(__file__).resolve().parent.parent
SCOTO = ROOT / "examples" / "scotogenic.yaml"


@pytest.fixture(autouse=True)
def _english_ui(_spanish_ui, monkeypatch):
    """The tests match English words (also of the command line, which reads HEPMATE_LANG)."""
    from hepmate import i18n
    monkeypatch.setenv("HEPMATE_LANG", "en")
    i18n.set_language("en")
    yield


SPC = """Block MASS  # Mass spectrum
   25     1.25000000E+02  # hh
   24     8.03500000E+01  # VWp
   23     9.11876000E+01  # VZ
 1001     5.00000000E+02  # etR
 1012     3.00000000E+02  # N_1
Block FlavorKitLFV #
   701    1.00000000E-13  # BR(mu->e gamma)
  1001    2.00000000E-20  # BR(Z->e mu)
DECAY        25     4.10000000E-03   # hh
#    BR                NDA      ID1      ID2
     5.00000000E-01    2            5         -5   # BR(hh -> Fd_3 Fd_3^* )
     2.00000000E-01    2          -24         24   # BR(hh -> VWp^* VWp )
     2.00000000E-03    2           22         22   # BR(hh -> VP VP )
     1.00000000E-03    2           22         22   # the same final state listed again
DECAY1L      25     9.90000000E-03   # hh
     9.00000000E-01    2           22         23   # one-loop decays: never read
DECAY      1001     2.50000000E+00   # etR
     1.00000000E+00    2         1012         12   # BR(etR -> N_1 Fv_1 )
DECAY        24     2.08500000E+00   # VWp
     3.30000000E-01    2           -1          2
"""


# ------------------------------------------------------------------ syntax
def test_parse_and_canonical():
    assert dc.parse("width(hh)") == ("width", "hh", ())
    assert dc.parse("BR(25->22,22)") == ("br", "25", ("22", "22"))
    assert dc.parse("BR(hh->VWp,VWp^*)") == ("br", "hh", ("VWp", "VWp^*"))
    assert dc.canonical("BR( 25 -> 22 , 22 )") == "BR(25->22,22)" and dc.canonical(" width( hh ) ") == "width(hh)"
    # the FlavorKit columns have no comma: they are not decay columns, and stay as they are
    for flavorkit in ("BR(mu->egamma)", "BR(mu->3e)", "BR(Z->emu)", "BR(tau-->e-mu+mu-)", "CR(mu-e,Al)", "m(etR)",
                      "flavio:BR(mu->eee)", "lambda5"):
        assert dc.parse(flavorkit) is None and dc.canonical(flavorkit) == flavorkit
    for bad in ("BR(25->,22)", "BR(25->22,)", "BR(25->2 2,22)", "width(0)", "BR(-24->1,2)", "BR(VWp^*->1,2)",
                "width(-25)", "BR(h h->1,2)"):
        with pytest.raises(ValueError):
            dc.parse(bad)
    assert dc.find("BR(25 -> 22,22) / width(hh) + m(etR) + BR(mu->egamma)") == ["BR(25->22,22)", "width(hh)"]
    assert dc.normalize_text("2*BR( 25->22, 22 )") == "2*BR(25->22,22)"


def test_values_of_a_spectrum():
    s = slha.parse(SPC)
    lab = dc.labels(SPC)
    req = ["BR(25->22,22)", "BR(hh->VWp,VWp^*)", "BR(hh->VWp^*,VWp)", "BR(25->24,24)", "width(25)",
           "BR(etR->N_1,12)", "BR(N_1->etR,VWp)", "BR(hh->Nope,22)", "BR(25->22,23)"]
    v = dc.values(s, lab, req)
    assert v["width(hh)"] == pytest.approx(4.1e-3)                     # every DECAY block, by label
    assert v["width(etR)"] == 2.5 and v["width(VWp)"] == pytest.approx(2.085)
    assert v["width(25)"] == pytest.approx(4.1e-3)                     # by PDG code, when asked
    assert v["BR(25->22,22)"] == pytest.approx(3e-3)                   # the same final state twice: summed
    assert v["BR(hh->VWp,VWp^*)"] == v["BR(hh->VWp^*,VWp)"] == pytest.approx(0.2)   # order of the products
    assert v["BR(25->24,24)"] == 0.0                                   # not listed: 0 (signs matter)
    assert v["BR(etR->N_1,12)"] == 1.0
    assert "BR(N_1->etR,VWp)" not in v                                  # N_1 has no DECAY block: no column
    assert "BR(hh->Nope,22)" not in v                                  # no such particle: no column
    assert v["BR(25->22,23)"] == 0.0                                   # only in DECAY1L: not read
    assert "width(N_1)" not in v and "width(VZ)" not in v


def test_unknown_particles():
    assert dc.unknown_particles(SPC, ["BR(hh->VWp,VWp^*)", "width(N_1)", "BR(25->5,-5)"]) == [
        ("BR(25->5,-5)", "5"), ("BR(25->5,-5)", "-5")]                 # 5 is not in this (short) spectrum
    assert dc.unknown_particles(SPC, ["BR(hh->Nope,VZ)"]) == [("BR(hh->Nope,VZ)", "Nope")]


def test_requested_from_options_data_and_derived():
    data = lk.parse_data([{"observable": "BR(25 -> 22, 22)", "upper": 0.01}, {"observable": "BR(mu->egamma)", "upper": 1e-13}])
    assert data[0].observable == "BR(25->22,22)"                       # the name of the column
    der = lk.read_derived({"r": "BR(hh -> VWp, VWp^*) / width(hh)", "q": "BR(mu->3e) / BR(mu->egamma)"})
    assert der["r"] == "BR(hh->VWp,VWp^*) / width(hh)"
    req = dc.requested(["BR(25->22,22)", "width(VWp)"], data, der)
    assert req == ["BR(25->22,22)", "width(VWp)", "BR(hh->VWp,VWp^*)", "width(hh)"]
    with pytest.raises(ValueError, match="Bad decay column"):
        dc.requested(["BR(mu->egamma)"])                               # not a decay column: --decay refuses it


def test_expressions_and_conditions():
    row = {"BR(25->22,22)": 3e-3, "width(hh)": 4e-3, "BR(mu->egamma)": 1e-13, "m(etR)": 500.0}
    assert lk.evaluate("BR(25 -> 22, 22) * width(hh) / 2", row) == pytest.approx(6e-6)
    lk.check_expression("BR(25->22,22) / width(hh) + sqrt(m(etR))")
    with pytest.raises(KeyError):
        lk.evaluate("width(VWp) * 2", row)                             # missing column: the derived one is left out
    w = pl.parse_where(["BR(mu->egamma)<1e-13", "BR(25 -> 22,22) >= 1e-3", "width(hh)<=5e-3", "m(etR)!=-2"])
    assert [c for c, _, _ in w] == ["BR(mu->egamma)", "BR(25->22,22)", "width(hh)", "m(etR)"]
    assert pl.select([dict(row, status="ok")], w[1:]) and not pl.select([dict(row, status="ok")], w[:1])
    assert pl.label_for("width(hh)") == r"$\Gamma_{\mathrm{hh}}\ [\mathrm{GeV}]$"
    assert pl.label_for("BR(25->22,22)") == r"$\mathrm{BR}(25\to 22\,22)$"


# ------------------------------------------------------------------ scan, fit and plot with a fake SPheno
FAKE_BIN = r"""#!/bin/sh
export LC_ALL=C
v=$(awk '/^Block MINPAR/{f=1;next} /^Block/{f=0} f&&$1==1{print $2}' "$1")
w=$(awk "BEGIN{print $v*10}")
b=$(awk "BEGIN{print $v/10}")
printf 'Block MASS\n 25 1.25E+02 # hh\n 24 8.03E+01 # VWp\n 22 0.0 # VP\n 1001 %s # etR\n 1012 3.0E+02 # N_1\n' "$(awk "BEGIN{print $v*1000}")" > "$2"
printf 'Block FlavorKitLFV\n 701 %s # BR(mu->e gamma)\n' "$(awk "BEGIN{print $v*1e-13}")" >> "$2"
printf 'DECAY 25 4.0E-03 # hh\n %s 2 22 22\n 0.5 2 24 -24\n' "$b" >> "$2"
printf 'DECAY1L 25 9.0E-03 # hh\n 0.9 2 22 22\n' >> "$2"
printf 'DECAY 1001 %s # etR\n 1.0 2 1012 12\n' "$w" >> "$2"
printf 'DECAY 24 2.085 # VWp\n 0.33 2 -1 2\n' >> "$2"
"""
TEMPLATE = "Block MODSEL\n 1 1\nBlock MINPAR\n 1 2.6E-01 # lambda1Input\nBlock SPhenoInput\n 50 1 # phases\n"


@pytest.fixture
def ws(tmp_path):
    spheno = tmp_path / "SPheno"
    (spheno / "ScotogenicHM" / "Input_Files").mkdir(parents=True)
    (spheno / "ScotogenicHM" / "Input_Files" / "LesHouches.in.ScotogenicHM").write_text(TEMPLATE, encoding="utf-8")
    (spheno / "bin").mkdir()
    b = spheno / "bin" / "SPhenoScotogenicHM"
    b.write_text(FAKE_BIN, encoding="utf-8")
    b.chmod(b.stat().st_mode | stat.S_IEXEC)
    return Workspace(tmp_path, tmp_path / "SARAH", spheno, "wolframscript")


@pytest.mark.posix_shell
def test_evaluator_columns(ws, tmp_path):
    model = load_model(str(SCOTO))
    ev = sc.Evaluator(str(SCOTO), model, ws, ("spheno",), [], tmp_path / "w", decays=["BR(25->22,22)", "BR(hh->VWp,VWp^*)"])
    status, obs, _ = ev({"MINPAR.1": 0.5}, 0)
    assert status == "ok"
    assert obs["width(hh)"] == pytest.approx(4e-3) and obs["width(etR)"] == pytest.approx(5.0)
    assert obs["BR(25->22,22)"] == pytest.approx(0.05)                 # DECAY, not DECAY1L
    assert obs["BR(hh->VWp,VWp^*)"] == 0.5
    assert ev.clone(tmp_path / "w2", None).decays == ("BR(25->22,22)", "BR(hh->VWp,VWp^*)")
    plain = sc.Evaluator(str(SCOTO), model, ws, ("spheno",), [], tmp_path / "w3")
    obs = plain({"MINPAR.1": 0.5}, 0)[1]
    assert "width(hh)" in obs and not any(k.startswith("BR(25") for k in obs)    # widths always, BR on request


@pytest.mark.posix_shell
def test_scan_fit_and_plot_with_decay_columns(ws, tmp_path, monkeypatch, capsys):
    pytest.importorskip("matplotlib")
    import hepmate.__main__ as hm
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    spec = tmp_path / "m.yaml"
    spec.write_text(SCOTO.read_text(encoding="utf-8") + "\nscan:\n  decays: ['BR(hh -> VWp, VWp^*)']\n"
                    "likelihood:\n  mode: user\n  data:\n    - {observable: 'BR(25 -> 22, 22)', value: 0.05, sigma: 0.005}\n"
                    "derived:\n  R: 'BR(25->22,22) / width(etR)'\n", encoding="utf-8")
    rc = hm.main(["scan", str(spec), "--param", "MINPAR.1=0.1:0.9", "--points", "5", "--method", "grid",
                  "--decay", "width(VWp)", "--label", "s1", "--json"])
    cap = capsys.readouterr()
    assert rc == 0, cap.err
    out = json.loads(cap.out)
    assert out["ok"] == 5 and "decays_missing" not in out
    folder = ws.root / "results" / "ScotogenicHM" / "scan" / "s1"
    cfg = json.loads((folder / "scan.json").read_text(encoding="utf-8"))
    assert cfg["decays"] == ["width(VWp)", "BR(hh->VWp,VWp^*)", "BR(25->22,22)", "width(etR)"]
    head = (folder / "points.csv").read_text(encoding="utf-8").splitlines()[0].split(",")
    assert {"width(hh)", "width(etR)", "R", "chi2"} <= set(head)
    rows = sc.read_rows(folder / "points.jsonl")
    r = rows[2]
    assert r["obs"]["BR(25->22,22)"] == pytest.approx(r["params"]["MINPAR.1"] / 10)
    assert r["obs"]["R"] == pytest.approx(r["obs"]["BR(25->22,22)"] / r["obs"]["width(etR)"])
    assert r["chi2"] == pytest.approx(((r["params"]["MINPAR.1"] / 10 - 0.05) / 0.005) ** 2)
    # plots and conditions on the new columns (with spaces, as a user may write them)
    assert hm.main(["plot", str(spec), "s1", "--x", "width(etR)", "--y", "BR(25 -> 22, 22)",
                    "--where", "BR(hh->VWp,VWp^*)>=0.5", "--where", "BR(mu->egamma)<1e-12", "--json"]) == 0
    res = json.loads(capsys.readouterr().out)
    assert res["points_plotted"] == 5
    # a branching ratio that was not asked for: the error says how to get it
    assert hm.main(["plot", str(spec), "s1", "--x", "MINPAR.1", "--y", "BR(25->24,-24)"]) == 2
    assert "--decay" in capsys.readouterr().err
    # a fit on the datum: best at MINPAR.1 = 0.5
    rc = hm.main(["fit", str(spec), "--param", "MINPAR.1=0.1:0.9", "--max-evals", "40", "--label", "f1", "--json"])
    cap = capsys.readouterr().out
    res = json.loads(cap[cap.index('{\n "method"'):])
    assert rc == 0 and res["best"]["params"]["MINPAR.1"] == pytest.approx(0.5, abs=0.03)


@pytest.mark.posix_shell
def test_unknown_particle_is_refused_when_the_spectrum_is_there(ws, tmp_path, monkeypatch, capsys):
    import hepmate.__main__ as hm
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    d = ws.results("ScotogenicHM", "spheno")
    d.mkdir(parents=True)
    (d / "SPheno.spc.ScotogenicHM").write_text(SPC, encoding="utf-8")
    rc = hm.main(["scan", str(SCOTO), "--param", "MINPAR.1=0.1:0.9", "--points", "2", "--decay", "BR(hh->VWp,Wrong)",
                  "--label", "s2"])
    err = capsys.readouterr().err
    assert rc == 2 and "Wrong" in err and "VWp" in err
    rc = hm.main(["scan", str(SCOTO), "--param", "MINPAR.1=0.1:0.9", "--points", "2", "--decay", "BR(hh->22,)",
                  "--label", "s3"])
    assert rc == 2 and "Bad decay column" in capsys.readouterr().err
    # a parent without a DECAY block at the points: the column is missing, and the summary says so
    rc = hm.main(["scan", str(SCOTO), "--param", "MINPAR.1=0.1:0.9", "--points", "2", "--decay", "BR(N_1->etR,VWp)",
                  "--label", "s4", "--json"])
    cap = capsys.readouterr()
    assert rc == 0 and json.loads(cap.out)["decays_missing"] == {"BR(N_1->etR,VWp)": 2}
    assert "BR(N_1->etR,VWp)" in cap.err
