"""hepmate fit: the best point as a named point of points:, and the round trip (paste it, get the same point)."""
import json
import stat
from pathlib import Path

import numpy as np
import pytest
import yaml

from hepmate import fit as ft
from hepmate import load_model
from hepmate import params as pm
from hepmate import scan as sc
from hepmate import slha
from hepmate.steps import spheno as sp
from hepmate.workspace import Workspace

ROOT = Path(__file__).resolve().parent.parent
SCOTO = ROOT / "examples" / "scotogenic.yaml"
SCOTO_SLHA = ROOT / "tests" / "data" / "scotogenic_slha.yaml"


@pytest.fixture(autouse=True)
def _english_ui(_spanish_ui, monkeypatch):
    from hepmate import i18n
    monkeypatch.setenv("HEPMATE_LANG", "en")
    i18n.set_language("en")
    yield


@pytest.fixture(scope="module")
def model():
    return load_model(str(SCOTO))


def pasted(tmp_path, base, text, name="m.yaml"):
    """A copy of the YAML ``base`` with the block ``text`` pasted at the end (as a user would), loaded."""
    p = tmp_path / name
    p.write_text(Path(base).read_text(encoding="utf-8").replace("\npoints:\n", "\npoints:\n" + text.split("points:\n", 1)[1], 1),
                 encoding="utf-8")
    return load_model(str(p))


def same_point(a, b):
    assert set(a) == set(b)
    for k in a:
        assert np.array_equal(np.asarray(a[k], dtype=complex), np.asarray(b[k], dtype=complex)), k


def spheno_input(model, point, values=(), sets=()):
    """The SPheno entries of a fit's evaluation (as scan.Evaluator builds them), later entries winning."""
    out = {(b, tuple(k)): v for b, k, v in sp.yaml_assignments(model, point=point)}
    out.update({(b, tuple(k)): v for b, k, v in sets})
    for n, v in dict(values).items():
        for e in (pm.entries(model, n) if pm.is_lagrangian_name(n) else [sc.entry_key(n)]):
            out[e] = v
    return out


# ------------------------------------------------------------------ the reverse map
def test_entry_name_is_the_inverse_of_entries(model):
    names = 0
    for b, k, _ in pm.to_slha(model, {**pm.read(model), "y_N": np.asarray(pm.read(model)["y_N"]) * (1 + 1j)}):
        n = pm.entry_name(model, b, k)
        assert n is not None and pm.entries(model, n) == [(b, tuple(k))]
        names += 1
    assert names > 20
    assert pm.entry_name(model, "MINPAR", (5,)) == "lambda5" and pm.entry_name(model, "MNIN", (2, 2)) == "M_N[2]"
    assert pm.entry_name(model, "SPHENOINPUT", (12,)) is None and pm.entry_name(model, "MINPAR", (99,)) is None


# ------------------------------------------------------------------ the block and its round trip
def test_round_trip_from_a_named_point_with_set(model, tmp_path):
    fitted = {"mu_eta2": 94612345.67891234, "M_N[1]": 2067.3333333333335, "Im(y_N[1,2])": -1.234567890123e-3}
    sets = [("MINPAR", (1,), 0.176), ("SPHENOINPUT", (12,), 1e-5)]
    bp = ft.best_point(model, fitted, "tev", sets, ft.point_name("f/1 x"))
    assert bp["name"] == "fit_f_1_x" and bp["same"] and not bp["warnings"]
    assert bp["not_in_block"] == ["SPHENOINPUT.12=1e-05"]
    assert bp["values"]["lambda1"] == 0.176 and bp["values"]["mu_eta2"] == 94612345.67891234   # every digit
    assert bp["values"]["lambda5"] == 1e-9                                 # from 'tev': the point is complete
    assert '"M_N[1]": 2067.3333333333335' in bp["text"] and '"Im(y_N[1,2])"' in bp["text"]
    m2 = pasted(tmp_path, SCOTO, bp["text"])
    full = pm.read(model, point="tev")
    full = pm.set_value(model, full, "lambda1", 0.176)
    for n, v in fitted.items():
        full = pm.set_value(model, full, n, v)
    same_point(pm.read(m2, point=bp["name"]), full)                        # the point of the Lagrangian
    want = spheno_input(model, "tev", fitted, sets)
    want.pop(("SPHENOINPUT", (12,)))                                       # not part of a point (said in not_in_block)
    assert spheno_input(m2, bp["name"]) == pytest.approx(want)             # the SPheno input


def test_slha_names_and_whole_matrices(model, tmp_path):
    fitted = {"MINPAR.5": 3e-10, "y_N[1,1]": 0.5, "y_N[2,2]": 0.4, "y_N[3,3]": 0.3, "Im(y_N[1,3])": 0.01}
    bp = ft.best_point(model, fitted, None, [], "fit_x")
    assert bp["same"] and "lambda5" in bp["values"] and "MINPAR.5" not in bp["text"]
    assert isinstance(bp["values"]["y_N"], list)                           # 4 numbers changed: the whole matrix
    m2 = pasted(tmp_path, SCOTO, bp["text"])
    assert spheno_input(m2, "fit_x") == pytest.approx(spheno_input(model, None, fitted))
    nothing = ft.best_point(model, {}, None, [], "fit_y")
    assert nothing["values"] == {} and nothing["same"] and "fit_y: {}" in nothing["text"]
    same_point(pm.read(pasted(tmp_path, SCOTO, nothing["text"], "n.yaml"), point="fit_y"), pm.read(model))


def test_an_override_of_sarah_spheno_input_is_reported(tmp_path):
    d = yaml.safe_load(SCOTO.read_text(encoding="utf-8"))
    d["sarah"]["spheno"].setdefault("input", {}).setdefault("MINPAR", {})[5] = 2e-10   # wins over any point
    p = tmp_path / "o.yaml"
    p.write_text(yaml.safe_dump(d, sort_keys=False), encoding="utf-8")
    m = load_model(str(p))
    bp = ft.best_point(m, {"lambda5": 7e-10}, None, [], "fit_o")
    assert not bp["same"] and bp["warnings"] == ["MINPAR.5"]


def test_no_parameters_block_no_points_block():
    assert ft.best_point(load_model(str(SCOTO_SLHA)), {"MINPAR.5": 3e-10}, None, [], "fit_z") is None


# ------------------------------------------------------------------ the command, and the SPheno input file
FAKE = ("#!/bin/sh\nexport LC_ALL=C\n"
        "cp \"$1\" \"$(dirname \"$2\")/sent.in\"\n"
        "v=$(awk '/^Block MINPAR/{f=1;next} /^Block/{f=0} f&&$1==5{print $2}' \"$1\")\n"
        "printf 'Block MASS\\n 25 1.25E+02 # hh_1\\n 1001 %s # etR\\n' \"$(awk \"BEGIN{print $v*1e12}\")\" > \"$2\"\n")


@pytest.mark.posix_shell
def test_fit_prints_saves_and_the_pasted_point_gives_the_same_input(tmp_path, monkeypatch, capsys):
    import hepmate.__main__ as hm
    spheno = tmp_path / "SPheno"
    (spheno / "ScotogenicHM" / "Input_Files").mkdir(parents=True)
    (spheno / "ScotogenicHM" / "Input_Files" / "LesHouches.in.ScotogenicHM").write_text(
        "Block MODSEL\n 1 1\nBlock MINPAR\n 5 8.0E-11 # lambda5Input\nBlock SPhenoInput\n 12 1.0E-04\n", encoding="utf-8")
    (spheno / "bin").mkdir()
    b = spheno / "bin" / "SPhenoScotogenicHM"
    b.write_text(FAKE, encoding="utf-8")
    b.chmod(b.stat().st_mode | stat.S_IEXEC)
    ws = Workspace(tmp_path, tmp_path / "SARAH", spheno, "wolframscript")
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    spec = tmp_path / "m.yaml"
    spec.write_text(SCOTO.read_text(encoding="utf-8") + "\nlikelihood:\n  - {observable: m(etR), value: 345.678, sigma: 1}\n", encoding="utf-8")
    rc = hm.main(["fit", str(spec), "--point", "tev", "--param", "lambda5=1e-10:1e-9", "--param", "M_N[2]=1000:3000",
                  "--set", "MINPAR.1=0.2", "--set", "SPHENOINPUT.12=1e-5", "--max-evals", "30", "--label", "f1", "--likelihood", "user"])
    cap = capsys.readouterr()
    out = cap.out
    assert rc == 0, cap.err
    folder = ws.root / "results" / "ScotogenicHM" / "fit" / "f1"
    text = (folder / "best_point.yaml").read_text(encoding="utf-8")
    assert text.startswith("points:\n  # hepmate fit f1: chi2 = ") and "from the point tev" in text
    assert "    fit_f1:" in out and "--point fit_f1" in out and "SPHENOINPUT.12=1e-05" in out
    best = json.loads((folder / "best.json").read_text(encoding="utf-8"))
    blk = best["point_block"]
    assert blk["name"] == "fit_f1" and blk["same"] and blk["text"] == text and blk["file"] == str(folder / "best_point.yaml")
    params = best["best"]["params"]
    assert blk["values"]["lambda5"] == params["lambda5"] and blk["values"]["lambda1"] == 0.2
    # the YAML of the user is untouched; pasted into a copy, SPheno gets the input of the best evaluation
    assert "fit_f1" not in spec.read_text(encoding="utf-8")
    spec2 = tmp_path / "pasted.yaml"
    spec2.write_text(spec.read_text(encoding="utf-8").replace("\npoints:\n", "\npoints:\n" + text.split("points:\n", 1)[1], 1), encoding="utf-8")
    m1, m2 = load_model(str(spec)), load_model(str(spec2))
    ev1 = sc.Evaluator(str(spec), m1, ws, ("spheno",), [sp.parse_assignment(x) for x in ("MINPAR.1=0.2", "SPHENOINPUT.12=1e-5")],
                       tmp_path / "w1", point="tev")
    ev2 = sc.Evaluator(str(spec2), m2, ws, ("spheno",), [sp.parse_assignment("SPHENOINPUT.12=1e-5")], tmp_path / "w2",
                       point="fit_f1")
    assert ev1(params, 0)[0] == ev2({}, 0)[0] == "ok"
    a = slha.parse((tmp_path / "w1" / "sent.in").read_text(encoding="utf-8")).blocks
    c = slha.parse((tmp_path / "w2" / "sent.in").read_text(encoding="utf-8")).blocks
    assert a == c
    # the EFT chain did not see --set during the fit; the point gives lambda1 to both chains (a warning says so)
    same_point(pm.set_value(m1, ev1.lagrangian_values(params), "lambda1", 0.2), ev2.lagrangian_values({}))
    assert (tmp_path / "w1" / "sent.in").read_text(encoding="utf-8") == (tmp_path / "w2" / "sent.in").read_text(encoding="utf-8")


def test_round_trip_with_an_antisymmetric_matrix(tmp_path):
    """Zee-Babu: f_ZB[2,1] fitted and FZBIN.3.2 given with --set; the point keeps f = -f^T and the SPheno input."""
    zb_path = ROOT / "tests" / "data" / "zeebabu.yaml"
    zb = load_model(str(zb_path))
    fitted = {"f_ZB[2,1]": 0.3, "Im(g_ZB[3,2])": 0.02}
    sets = [("FZBIN", (3, 2), 0.1)]
    bp = ft.best_point(zb, fitted, None, sets, "fit_zb")
    assert bp["same"] and not bp["warnings"] and not bp["not_in_block"]
    assert bp["values"] == {"f_ZB[1,2]": -0.3, "f_ZB[2,3]": -0.1, "Im(g_ZB[2,3])": 0.02}
    m2 = pasted(tmp_path, zb_path, bp["text"])
    f = pm.read(m2, point="fit_zb")["f_ZB"]
    assert f[1, 0].real == 0.3 and f[2, 1].real == 0.1 and np.allclose(f, -f.T)
    mirror = lambda a: {(b, tuple(k)): v for b, k, v in pm.mirror_entries(zb, a)}
    want = list(sp.yaml_assignments(zb)) + sets + [(b, k, s * v) for n, v in fitted.items()
                                                    for b, k, s in pm.signed_entries(zb, n)]
    assert mirror(sp.yaml_assignments(m2, point="fit_zb")) == pytest.approx(mirror(want))
