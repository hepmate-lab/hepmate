"""DsixTools step: input files, SLHA parsing and a run with a fake wolframscript."""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from hepmate.steps import dsixtools as dx
from fakeexe import fake_program

REPO = Path(__file__).resolve().parent.parent
SCOTO = REPO / "examples" / "scotogenic.yaml"


def _summary():
    return {"scale_GeV": 5000.0, "coefficients": {
        "cllHH[1, 1]": [1e-12, 0.0], "cllHH[1, 2]": [2e-13, 1e-13],
        "cHl1[1, 2]": [1e-9, 2e-10], "cll[1, 2, 1, 1]": [3e-9, 1e-9],
        "cH[]": [4e-8, 0.0], "cHBox[]": [5e-9, 0.0], "cHD[]": [6e-9, 0.0],
        "cHWB[]": [7e-9, 0.0], "lambda1[]": [0.01, 0.0]}}


def test_parse_and_complete():
    c = dx.parse_coefficients(_summary())
    assert ("lambda1", ()) not in c and ("cH", ()) in c
    full = dx.complete(c)
    assert full[("cHl1", (2, 1))] == pytest.approx(1e-9 - 2e-10j)
    assert full[("cllHH", (2, 1))] == c[("cllHH", (1, 2))]
    assert full[("cll", (2, 1, 1, 1))] == pytest.approx(3e-9 - 1e-9j)


def test_wcs_text():
    text, n = dx.wcs_text(dx.parse_coefficients(_summary()))
    lines = text.splitlines()
    assert "Block WCLLHH" in lines and "Block IMWCLLHH" in lines
    assert "Block WC2" in lines and "Block WC3" in lines and "Block WC4" in lines
    i = lines.index("Block WC3")
    assert lines[i + 1].startswith("1 ") and lines[i + 2].startswith("2 ")      # cHBox=1, cHD=2
    assert lines[lines.index("Block WC4") + 1].startswith("7 ")                # cHWB=7
    assert "Block WCHL1" in lines and "Block IMWCHL1" in lines
    assert n > 8


def test_options_and_script():
    o = dx.options_text(5000.0)
    assert "1 5000" in o and "2 91.1876" in o and "5 1" in o
    assert "1 1  # RGE method" in o                       # NDSolve: the evolution matrix failed (9 Dec 2026)
    s = dx.script_text("/x/DsixTools", "/r/dsix")
    assert "NonHermitianErrorsTemp" in s and dx.INPUT_FIXED in s and '"Cee"' in s and '"Cle"' not in s
    assert f'Get["{Path("/x/DsixTools").resolve().as_posix()}/DsixTools.m"]' in s and "RunDsixTools" in s
    assert "LEFTrunnerExport[]" in s


def test_parse_slha_and_br(tmp_path):
    f = tmp_path / "o.dat"
    f.write_text("Block WCEGAMMA\n1 2 1.0e-12 # x\n2 1 0.0\nBlock IMWCEGAMMA\n1 2 1.0e-12\n", encoding="utf-8")
    b = dx.parse_slha(f)
    M = dx.matrix(b, "WCEGAMMA")
    assert M[0, 1] == pytest.approx(1e-12 + 1e-12j)
    br = dx.br_mu_to_e_gamma(M)
    assert 0 < br < 1


FAKE = """#!/usr/bin/env python3
import sys, re
from pathlib import Path
txt = Path(sys.argv[2]).read_text()
d = re.search(r'SetDirectory\\["(.*?)"\\]', txt).group(1)
print("HEPMATE_DSIX_BEGIN"); print("HEPMATE_DSIX_READ"); print("HEPMATE_DSIX_RUN")
Path(d, "Output_SMEFTrunner.dat").write_text("Block WCLLHH\\n1 1 1.0e-12\\n1 2 2.0e-13\\nBlock IMWCLLHH\\n1 2 1.0e-13\\n")
Path(d, "Output_EWmatcher.dat").write_text("Block WCEGAMMA\\n1 2 1.0e-12\\n")
Path(d, "Output_LEFTrunner.dat").write_text("Block WCEGAMMA\\n1 2 2.0e-12\\n2 1 0.0\\n")
print("HEPMATE_DSIX_FINISHED")
"""


def test_dsix_command(tmp_path):
    from hepmate.workspace import init_workspace
    for n in ("SARAH", "SPheno"):
        (tmp_path / "src" / n).mkdir(parents=True)
    ds = tmp_path / "src" / "DsixTools"
    (ds / "Package").mkdir(parents=True)
    (ds / "IO").mkdir()
    (ds / "DsixTools.m").write_text("(* fake *)", encoding="utf-8")
    (ds / "IO" / "SMInput.dat").write_text("Block GAUGE\n1 0.63\n", encoding="utf-8")
    fake = fake_program(tmp_path / "wolframscript", FAKE)
    ws = tmp_path / "ws"
    init_workspace(ws, tmp_path / "src" / "SARAH", tmp_path / "src" / "SPheno", str(fake), False)
    env = dict(os.environ, PYTHONPATH=str(REPO))
    def run(*args):
        return subprocess.run([sys.executable, "-m", "hepmate", *args], cwd=ws, env=env,
                              capture_output=True, text=True, encoding="utf-8")
    r = run("init", str(ws), "--dsixtools-src", str(ds))
    assert r.returncode == 0, r.stderr
    assert (ws / "tools" / "DsixTools" / "DsixTools.m").is_file()
    from hepmate.spec import load_model
    from hepmate.sarah_gen import model_name
    name = model_name(load_model(SCOTO))
    r = run("dsix", str(SCOTO))
    assert r.returncode == 2 and "matchete" in r.stderr
    eft = ws / "results" / name / "matchete"
    eft.mkdir(parents=True)
    (eft / "summary.json").write_text(json.dumps(_summary()), encoding="utf-8")
    r = run("dsix", str(SCOTO))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "BR(μ→eγ)" in r.stdout and "m_ν" in r.stdout
    out = ws / "results" / name / "dsixtools"
    assert (out / "WCsInput-SMEFT.dat").is_file() and (out / "summary.json").is_file()
    res = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert res["br_mu_e_gamma"] > 0


def test_spheno_eft_point():
    from hepmate.spec import load_model
    from hepmate.steps import spheno as sp
    m = load_model(SCOTO)
    base = {(b, k): v for b, k, v in sp.yaml_assignments(m)}
    eft = {(b, k): v for b, k, v in sp.yaml_assignments(m, True)}
    assert base[("MNIN", (1, 1))] == 300 and eft[("MNIN", (1, 1))] == 1000
    assert eft[("MINPAR", (6,))] == 2.5e7 and eft[("MINPAR", (5,))] == 1e-9
    assert eft[("YNIN", (2, 1))] == base[("YNIN", (2, 1))]
    assert eft[("MNIN", (1, 2))] == 0                      # off-diagonal entries kept


def test_paper_report_and_components():
    from hepmate.spec import load_model
    from hepmate import run_all, render_markdown
    from hepmate.report_tex import render_paper_tex, render_tex, components_tex
    m = load_model(SCOTO)
    res = run_all(m, 4)
    comp = components_tex(m)
    assert any("{\\eta}^{+}" in r and "{\\eta}^{0}" in r for r in comp)
    assert any(r.startswith("L &=") and "\\nu \\\\ e" in r for r in comp)
    assert not any("T_3" in r for r in comp)
    paper = render_paper_tex(m, res)
    assert "$Q$" not in paper.split("\\begin{tabular}")[1].split("\\midrule")[0]      # no Q column
    assert "-\\mathcal{L}_Y" in paper and "\\mathcal{V} =" in paper
    yuk, pot = paper.split("\\mathcal{V} =")
    yuk = "-\\mathcal{L}_Y" + yuk.split("-\\mathcal{L}_Y")[1]
    assert "Y_N" in yuk and "\\lambda_{5}" in pot
    assert yuk.count("\\hc") == 1 and "\\\\" not in yuk   # a single h.c., no line breaks
    assert "\\left(\\tfrac{1}{2}\\,\\lambda_{5}" in pot and pot.count("\\hc") == 1 and "\\hc\\right)" in pot
    assert "N_{R}" in yuk and "n_{R}" not in yuk
    assert any(r.startswith("Q &=") and "\\begin{pmatrix} u \\\\ d" in r for r in comp)
    assert "Components of the $SU(2)_L$ multiplets" in render_tex(m, res)
    assert "SU(2)_L components" in render_markdown(m, res)


def test_flavio_runner_mapping():
    from hepmate.steps import flavio_run as fr
    basis = {"ll_1221", "phil1_12", "eB_12", "eB_21", "phi", "ephi_22"}
    vals, unm, dropped = fr.build_wcxf(
        {"cll[1, 2, 2, 1]": [1.0, 0.0], "cll[2, 1, 1, 2]": [1.0, 0.0], "cHl1[1, 2]": [1e-9, 2e-10],
         "cHl1[2, 1]": [1e-9, -2e-10], "ceB[1, 2]": [1e-16, 1e-17], "cH[]": [1e-8, 0.0],
         "ceH[2, 2]": [1e-12, 0.0], "Ye[1, 1]": [3e-6, 0.0], "cllHH[1, 1]": [1e-17, 0.0]},
        5000.0, basis)
    assert vals["ll_1221"] == 2.0 and vals["phil1_12"] == 1e-9 + 2e-10j and vals["phi"] == 1e-8
    assert vals["eB_12"] == 1e-16 + 1e-17j and vals["ephi_22"] == 1e-12
    assert sorted(dropped) == ["cHl1[2, 1]", "cll[2, 1, 1, 2]"]          # dependent entries
    assert sorted(unm) == ["Ye[1, 1]", "cllHH[1, 1]"]


def test_flavio_runner_symmetry_factors():
    """Matchete sums over all flavour indices; WCxf lists each operator once (its coefficient is the
    sum of the equivalent entries). Checked against wilson.util.smeftutil (factors 1/2, 1/4)."""
    from hepmate.steps import flavio_run as fr
    assert fr.symmetry_factor("ll", "2223") == 2 and fr.symmetry_factor("ll", "1212") == 1
    assert fr.symmetry_factor("ll", "1122") == 2 and fr.symmetry_factor("ll", "3333") == 1
    assert fr.symmetry_factor("ee", "1122") == 4 and fr.symmetry_factor("ee", "1112") == 2
    assert fr.symmetry_factor("ee", "1111") == 1 and fr.symmetry_factor("qque", "1213") == 2
    assert fr.symmetry_factor("le", "2322") == 1 and fr.symmetry_factor("phil1", "12") == 1
    assert fr.symmetry_factor("qqql", "1112") is None
    basis = {"ll_2223", "le_2322", "ee_1122", "qqql_1112"}
    warn = []
    vals, _, dropped = fr.build_wcxf(
        {"cll[2, 2, 2, 3]": [-8.0, -0.2], "cll[2, 3, 2, 2]": [-8.0, -0.2], "cle[2, 3, 2, 2]": [0.7, 0.1],
         "cee[1, 1, 2, 2]": [1.0, 0.0], "cee[1, 2, 2, 1]": [1.0, 0.0], "cqqq[1, 1, 1, 2]": [1.0, 0.0]},
        5000.0, basis, warn)
    assert vals["ll_2223"] == -16.0 - 0.4j and vals["le_2322"] == 0.7 + 0.1j and vals["ee_1122"] == 4.0
    assert dropped == ["cll[2, 3, 2, 2]", "cee[1, 2, 2, 1]"] and warn == []
    assert vals["qqql_1112"] == 1.0                     # C[1,1,1,2] alone: an entry that wilson's unscale_8 leaves


def test_qqql_to_wcxf_against_wilson():
    """Class 8 (qqql): random WCxf values -> wilson's symmetrized arrays (as Matchete gives them) -> back to WCxf,
    and the conversion is wilson's own unscale_8."""
    pytest = __import__("pytest")
    pytest.importorskip("wilson")
    import itertools
    import numpy as np
    from wilson import wcxf
    from wilson.util import smeftutil
    from hepmate.steps import flavio_run as fr
    rng = np.random.default_rng(3)
    names = sorted(n for n in wcxf.Basis["SMEFT", "Warsaw"].all_wcs if n.startswith("qqql_"))
    vals = {n: complex(rng.normal(), rng.normal()) * 1e-12 for n in names}
    arr = np.asarray(smeftutil.wcxf2arrays_symmetrized(vals)["qqql"])
    coeffs = {f"cqqq[{p + 1}, {r + 1}, {s + 1}, {t + 1}]": [arr[p, r, s, t].real, arr[p, r, s, t].imag]
              for p, r, s, t in itertools.product(range(3), repeat=4) if arr[p, r, s, t] != 0}
    out, _, _ = fr.build_wcxf(coeffs, 5000.0, set(names))
    assert set(out) == set(names)
    assert max(abs(out[n] - vals[n]) for n in names) < 1e-12 * 1e-9
    wc, info = fr.make_wc({"scale": 5000.0, "coefficients": coeffs})
    assert not [w for w in info["warnings"] if "qqql" in w]               # the round trip of make_wc agrees
    b = rng.normal(size=(3, 3, 3, 3)) + 1j * rng.normal(size=(3, 3, 3, 3))
    assert np.allclose(np.array(fr.unscale_qqql(b.tolist())), smeftutil.unscale_8(b))


def test_flavio_runner_roundtrip_with_wilson():
    """With wilson installed: the WCxf values rebuilt into symmetric arrays give back the Matchete entries."""
    pytest = __import__("pytest")
    pytest.importorskip("wilson")
    import itertools
    from hepmate.steps import flavio_run as fr
    rng = __import__("random").Random(1)
    full = {}
    for p, r, s, t in itertools.product(range(1, 4), repeat=4):    # symmetric, hermitian C_ll
        key = tuple(sorted([(p, r, s, t), (s, t, p, r)]))[0]
        conj = tuple(sorted([(r, p, t, s), (t, s, r, p)]))[0]
        if conj in full:
            full[key] = full[conj].conjugate() if key != conj else full[conj]
        elif key not in full:
            full[key] = complex(rng.uniform(-1, 1), 0.0 if key == conj else rng.uniform(-1, 1))
    coeffs = {}
    for p, r, s, t in itertools.product(range(1, 4), repeat=4):
        v = full[tuple(sorted([(p, r, s, t), (s, t, p, r)]))[0]]
        coeffs[f"cll[{p}, {r}, {s}, {t}]"] = [v.real * 1e-12, v.imag * 1e-12]
    wc, info = fr.make_wc({"scale": 5000.0, "coefficients": coeffs})
    assert not [w for w in info["warnings"] if "differs" in w]
    bad = dict(coeffs)
    bad["cll[2, 2, 2, 3]"] = [5e-12, 0.0]                               # inconsistent input is reported
    bad["cll[2, 3, 2, 2]"] = [5e-12, 0.0]
    bad["cll[2, 2, 3, 2]"] = [7e-12, 0.0]
    bad["cll[3, 2, 2, 2]"] = [7e-12, 0.0]
    wc, info = fr.make_wc({"scale": 5000.0, "coefficients": bad})
    assert any("ll: WCxf -> symmetric arrays differs" in w for w in info["warnings"])


def test_spheno_lfv(tmp_path):
    from hepmate.steps import flavio_step as fs
    f = tmp_path / "spc"
    f.write_text("Block FlavorKitLFV # lfv\n     701    1.5E-09  # BR(mu->e gamma)\n"
                 "     702    8.9E-09  # BR(tau->e gamma)\nBlock Other\n 1 2.0 # x\n", encoding="utf-8")
    assert fs.spheno_lfv(f) == {"BR(mu->egamma)": 1.5e-9, "BR(tau->egamma)": 8.9e-9}


def test_flavio_command(tmp_path):
    from hepmate.workspace import init_workspace
    for n in ("SARAH", "SPheno"):
        (tmp_path / "src" / n).mkdir(parents=True)
    fake = fake_program(tmp_path / "fakepython",
                        "#!/usr/bin/env python3\nimport sys, json\nc = json.load(open(sys.argv[2]))\n"
                        "json.dump({'values': {'BR(mu->egamma)': 1.27e-13}, 'errors': {}, 'warnings': [], "
                        "'unmapped': [], 'dropped': [], 'n_wcxf': 3, "
                        "'versions': {'flavio': '2.7.0', 'wilson': '2.5.2'}}, open(sys.argv[3], 'w'))\n")
    ws = tmp_path / "ws"
    init_workspace(ws, tmp_path / "src" / "SARAH", tmp_path / "src" / "SPheno", "wolframscript", False)
    env = dict(os.environ, PYTHONPATH=str(REPO))
    run = lambda *a: subprocess.run([sys.executable, "-m", "hepmate", *a], cwd=ws, env=env,
                                    capture_output=True, text=True, encoding="utf-8")
    r = run("init", str(ws), "--flavio-python", str(fake))
    assert r.returncode == 0 and "flavio" in r.stdout
    from hepmate.spec import load_model
    from hepmate.sarah_gen import model_name
    name = model_name(load_model(SCOTO))
    assert run("flavio", str(SCOTO)).returncode == 2                     # no 'eft' results yet
    eft = ws / "results" / name / "matchete"
    eft.mkdir(parents=True)
    (eft / "summary.json").write_text(json.dumps(_summary()), encoding="utf-8")
    spheno = ws / "results" / name / "spheno_matchete"
    spheno.mkdir()
    (spheno / f"SPheno.spc.{name}").write_text("Block FlavorKitLFV\n 701 1.25E-13 # BR(mu->e gamma)\n", encoding="utf-8")
    r = run("flavio", str(SCOTO))                        # the runner is DsixTools by default, and there is none
    assert r.returncode == 3 and "--runner wilson" in r.stdout + r.stderr
    r = run("flavio", str(SCOTO), "--runner", "wilson")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "BR(mu->egamma)" in r.stdout and "SPheno" in r.stdout and "cociente flavio/SPheno" in r.stdout


# ---------------------------------------------------------------- DsixTools as the runner of the EFT chain (9 Dec 2026)
class FakeDsixSession:
    """Stands for the DsixTools kernel: for each request it writes the LEFT files of the folder, the SM part (the
    same for every run, with a little noise) plus, unless the input is the SM-only file, the new physics C * input."""
    SM = {"VeeLL_1111": -2.2347041234567e-6, "VnueLL_1111": -2.4e-5}

    def __init__(self, noise=1e-9):
        self.requests, self.noise, self.total, self.log, self.header = [], noise, 0, "dsixtools.log", "DsixTools 2.1"

    def start(self):
        return self

    def close(self, kill=False):
        pass

    def _request(self, text, timeout=None):
        import re as _re
        self.requests.append(text)
        folder = Path(_re.search(r'"dir" -> "([^"]+)"', text).group(1))
        names = _re.findall(r'"(left_[^"]+)"', text)
        scales = [float(x) for x in _re.search(r'"scales" -> \{([^}]*)\}', text).group(1).split(",")]
        sm_only = "Block WC1" in (folder / "WCsInput-SMEFT.dat").read_text() and \
            "WCEE" not in (folder / "WCsInput-SMEFT.dat").read_text()
        for n, sc in zip(names, scales):
            vals = {k: [v * (1 + (0 if sm_only else self.noise)), 0.0] for k, v in self.SM.items()}
            if not sm_only:
                vals["VeeRR_2223"] = [7.5e-11 * sc, -4.1e-10]
                vals["VeeLL_1111"][0] += 3e-12               # a genuine new-physics shift of an SM entry
            (folder / f"{n}.json").write_text(json.dumps({"eft": "WET", "basis": "JMS", "scale": sc,
                                                          "values": vals}), encoding="utf-8")
        return "HEPMATE_DSIX_FINISHED\n", 0.5, f"p{len(self.requests):06d}"


def test_dsixtools_runner_subtracts_the_sm(tmp_path):
    from hepmate.steps import dsixtools as dx
    ddir = tmp_path / "DsixTools"
    (ddir / "IO").mkdir(parents=True)
    (ddir / "IO" / "SMInput.dat").write_text("Block SM\n", encoding="utf-8")
    sess = FakeDsixSession()
    r = dx.Runner(ddir, "wolframscript", tmp_path / "work", session=sess).start()
    assert r.version == "2.1"
    coeffs = {"cee[2, 2, 2, 3]": [3.9e-11, -2.1e-10], "cee[2, 3, 2, 2]": [3.9e-11, -2.1e-10]}
    wet, info = r.wet(coeffs, 5000.0, {1.0, 1.8})
    assert sorted(wet) == [1.0, 1.8] and len(sess.requests) == 2           # the point and the SM run
    assert wet[1.8]["VeeRR_2223"] == pytest.approx(complex(7.5e-11 * 1.8, -4.1e-10))
    assert "VnueLL_1111" not in wet[1.0] and info["below_precision"] >= 2   # SM part only: noise, dropped
    assert wet[1.0]["VeeLL_1111"] == pytest.approx(3e-12, rel=0.01)           # a genuine shift is kept
    opts = (tmp_path / "work" / "point" / "Options.dat").read_text()
    assert "1 5000" in opts and "3 0.99  # low scale" in opts                 # LEFT down to just below 1 GeV
    lines = []
    r.log = lines.append
    r.wet(coeffs, 5000.0, {1.0, 1.8})
    assert len(sess.requests) == 3                                           # the SM run is reused at the same scale
    _, info = r.wet(coeffs, 7000.0, {1.0, 1.8})
    assert len(sess.requests) == 5 and info["sm_shared"] is True             # checked at a second scale: the same
    assert len(lines) == 1 and "5000" in lines[0] and "7000" in lines[0]
    r.wet(coeffs, 9000.0, {1.0, 1.8})
    assert len(sess.requests) == 6 and r.sm_runs == 2                        # from now on one run per point
    with pytest.raises(dx.RunnerError):
        r.wet(coeffs, 50.0, {1.0})                                           # below the electroweak scale


def test_dsixtools_runner_sm_part_that_depends_on_the_scale(tmp_path):
    """If the SM run changed with the matching scale, every point would get its own."""
    from hepmate.steps import dsixtools as dx
    ddir = tmp_path / "DsixTools"
    (ddir / "IO").mkdir(parents=True)
    (ddir / "IO" / "SMInput.dat").write_text("Block SM\n", encoding="utf-8")

    class Drifting(FakeDsixSession):
        def _request(self, text, timeout=None):
            out = super()._request(text, timeout)
            import re as _re
            folder = Path(_re.search(r'"dir" -> "([^"]+)"', text).group(1))
            uv = float(_re.search(r"^1 (\S+)", (folder / "Options.dat").read_text(), _re.M).group(1))
            for f in folder.glob("left_*.json"):
                d = json.loads(f.read_text())
                d["values"]["VnueLL_1111"][0] *= 1 + uv * 1e-8            # a drift of 5e-5 between 5 and 7 TeV
                f.write_text(json.dumps(d))
            return out

    sess = Drifting()
    r = dx.Runner(ddir, "wolframscript", tmp_path / "work", session=sess).start()
    coeffs = {"cee[2, 2, 2, 3]": [3.9e-11, -2.1e-10]}
    r.wet(coeffs, 5000.0, {1.8})
    _, info = r.wet(coeffs, 7000.0, {1.8})
    assert info["sm_shared"] is False
    r.wet(coeffs, 9000.0, {1.8})
    assert r.sm_runs == 3 and len(sess.requests) == 6                        # two runs per point


def test_dsixtools_server_script_and_scales(tmp_path):
    from hepmate.steps import dsixtools as dx
    text = dx.server_script_text(tmp_path / "D6", tmp_path / "session")
    assert 'Begin["DsixTools`Private`"]' in text and '"RawJSON"' in text and "RunDsixTools" in text
    assert "WCXFStringLEFT" in text and "ToIndependentSingle" in text and "HEPMATE_READY" in text
    assert dx.observable_scale("BR(tau->mumumu)") == 1.8 and dx.observable_scale("CR(mu->e, Au)") == 1.0
    assert dx.observable_scale("BR(B->Kmumu)") == 2.0 and dx.observable_scale("BR(mu->egamma)") == 1.0
    assert set(dx.scales_for(["BR(mu->eee)", "BR(tau->eee)"], 2.5).values()) == {2.5}
    assert dx.scale_key(1.8) == "left_1p8"
    f = tmp_path / "l.json"
    f.write_text('{"scale": 1.8, "values": {"a": [1, 2], "b": 3.0, "c": {"Re": 1e-10, "Im": -2e-10}}}')
    assert dx.read_left_json(f) == (1.8, {"a": 1 + 2j, "b": 3 + 0j, "c": complex(1e-10, -2e-10)})
    # each run reads its own input, and DsixTools' "fix" of the input stops the run
    assert "DsixTools`Private`InitializeSMEFTrunnerInput" in text and dx.INPUT_FIXED in text
    # entries that hermiticity makes real lose a rounding-size imaginary part
    t, _ = dx.wcs_text({("cll", (2, 2, 3, 3)): complex(1e-9, 1e-29), ("cll", (2, 2, 2, 3)): complex(1e-9, 2e-10)})
    assert "IMWCLL" in t and "2 2 3 3 1.0000000000e-09" in t
    assert not any(ln.startswith("2 2 3 3") for ln in t.split("Block IMWCLL")[1].splitlines())
    # also C[p,r,r,p] of cll and cee, which DsixTools reported on Zee-Babu points (9 Dec 2026), but not of cle
    assert dx.self_conjugate("cll", (1, 2, 2, 1)) and dx.self_conjugate("cee", (1, 3, 3, 1))
    assert not dx.self_conjugate("cle", (1, 2, 2, 1)) and not dx.self_conjugate("cll", (1, 2, 2, 2))


def test_hermitian_input_for_dsixtools():
    """DsixTools 2.1 rescales an operator whose input is not exactly Hermitian (dsixtools.input_fix): the input is
    written with every entry, each one the mean of those the symmetries make equal to it."""
    import random
    c = complex(3.9469533733e-11, -2.1594875771e-10)
    # bp2's C_ee[2,2,2,3] (one entry only) and C_ee[2,2,3,3] with a rounding-size imaginary part
    h = dx.hermitian({("cee", (2, 2, 2, 3)): c, ("cee", (2, 2, 3, 3)): complex(2.66e-11, -4.1e-28)})
    assert h[("cee", (2, 3, 2, 2))] == c and h[("cee", (2, 2, 3, 2))] == c.conjugate() == h[("cee", (3, 2, 2, 2))]
    assert all(h[("cee", k)] == complex(2.66e-11, 0) for k in [(2, 2, 3, 3), (2, 3, 3, 2), (3, 2, 2, 3), (3, 3, 2, 2)])
    # entries that disagree by rounding get their mean
    h = dx.hermitian({("cll", (1, 1, 2, 3)): 1.0 + 1e-12 + 2j, ("cll", (2, 3, 1, 1)): 1.0 + 2j})
    assert h[("cll", (1, 1, 2, 3))] == h[("cll", (2, 3, 1, 1))] == pytest.approx(1 + 5e-13 + 2j, abs=1e-15)
    assert h[("cll", (1, 1, 3, 2))] == h[("cll", (1, 1, 2, 3))].conjugate()
    # bosonic coefficients are real; non-Hermitian operators are left alone
    h = dx.hermitian({("cH", ()): complex(4e-8, 1e-30), ("ceH", (1, 2)): 1 + 1j, ("clequ1", (1, 2, 3, 3)): 1 + 1j})
    assert h == {("cH", ()): complex(4e-8, 0), ("ceH", (1, 2)): 1 + 1j, ("clequ1", (1, 2, 3, 3)): 1 + 1j}
    # on random input: every relation DsixTools checks holds exactly
    rnd = random.Random(1)
    idx = [(p, r, s_, t) for p in (1, 2, 3) for r in (1, 2, 3) for s_ in (1, 2, 3) for t in (1, 2, 3)]
    coeffs = {(n, k): complex(rnd.gauss(0, 1), rnd.gauss(0, 1)) for n in ("cll", "cee", "cle", "cqq1") for k in idx}
    coeffs.update({("cHl1", (p, r)): complex(rnd.gauss(0, 1), rnd.gauss(0, 1)) for p in (1, 2, 3) for r in (1, 2, 3)})
    h = dx.hermitian(coeffs)
    assert set(h) == set(coeffs)
    for (n, k), v in h.items():
        same, conj = dx._partners(n, k)
        assert all(h[(n, x)] == v for x in same) and all(h[(n, x)] == v.conjugate() for x in conj)


def test_no_sm_run_for_observables_without_sm_part(tmp_path):
    """For observables with no SM part (lepton-flavour, baryon- or lepton-number violation), DsixTools runs once per
    point: no SM run, and only the coefficients of those sectors are passed on."""
    ddir = tmp_path / "DsixTools"
    (ddir / "IO").mkdir(parents=True)
    (ddir / "IO" / "SMInput.dat").write_text("Block SM\n", encoding="utf-8")
    fake = FakeDsixSession()
    r = dx.Runner(ddir, "wolframscript", tmp_path / "work", session=fake).start()
    for uv in (5000.0, 3000.0):
        out, info = r.wet({"cee[2, 2, 2, 3]": [1e-10, 0.0]}, uv, [1.0, 1.8], no_sm=frozenset({"lfv"}))
        assert set(out[1.8]) == {"VeeRR_2223"} and out[1.8]["VeeRR_2223"] == pytest.approx(7.5e-11 * 1.8 - 4.1e-10j)
        assert info["no_sm_sectors"] == ["lfv"] and info["sm_shared"] is None and info["below_precision"] == 0
    assert r.sm_runs == 0 and len(fake.requests) == 2
    out, _ = r.wet({"cee[2, 2, 2, 3]": [1e-10, 0.0]}, 5000.0, [1.0], no_sm=frozenset({"bnv"}))
    assert out[1.0] == {}                                                 # no coefficient of that sector here


def test_sectors_without_sm_part():
    assert dx.lfv_coefficient("VeeLL_1112") and dx.lfv_coefficient("VeuLL_1211") and dx.lfv_coefficient("egamma_12")
    assert dx.lfv_coefficient("VnueduLL_2111") and dx.lfv_coefficient("VnueLL_1212")
    assert not dx.lfv_coefficient("VnueLL_1221")                        # the muon decay of the SM
    assert not any(dx.lfv_coefficient(n) for n in ("VeeLL_1122", "egamma_22", "VuuLL_1112", "dgamma_23",
                                                   "SduuLL_1111", "VnueduLL_1111", "G"))
    assert dx.bnv_coefficient("SduuLL_1111") and dx.bnv_coefficient("SuddLL_1213")
    assert not any(dx.bnv_coefficient(n) for n in ("VeeLL_1112", "VnueduLL_1111", "egamma_12", "VuuLL_1112"))
    lfv = ("BR(mu->egamma)", "BR(mu->eee)", "CR(mu->e, Au)", "BR(tau->mumumu)", "BR(tau->phimu)", "BR(KL->emu,mue)",
           "BR(B+->Kmutau)", "BR(Bs->emu)", "BR(J/psi->etau)", "BR(Upsilon(1S)->mutaugamma)", "BR(B0->K*taue)")
    assert all(dx.lfv_observable(o) for o in lfv)
    sm = ("BR(tau->mununu)", "BR(tau->pinu)", "BR(Z->emu)", "BR(B->Kmumu)", "BR(B+->Kmumu)", "BR(mu->enunu)",
          "BR(Bs->mumu)", "BR(K+->pienu)", "d_n", "Rmu(B+->Kee)", "BR(B->Xsgamma)")
    assert not any(dx.lfv_observable(o) for o in sm)
    assert dx.bnv_observable("Gamma(p->e+pi0)") and not dx.bnv_observable("BR(pi+->enu)")
    assert dx.lnv_observable("BR(K+->pi-e+e+)") and dx.lnv_observable("T(0nubb)")
    assert not dx.lnv_observable("BR(B+->Ke+e-)") and not dx.lnv_observable("BR(mu->eee)")
    assert dx.no_sm_sectors(lfv) == {"lfv"} and dx.no_sm_sectors(["BR(mu->eee)", "BR(K+->pi-e+e+)"]) == {"lfv", "lnv"}
    assert dx.no_sm_sectors(["BR(mu->eee)", "BR(tau->mununu)"]) is None and dx.no_sm_sectors([]) is None
    assert dx.no_sm_coefficient("SduuLL_1111", {"lnv"}) and not dx.no_sm_coefficient("SduuLL_1111", {"lfv"})


def test_lfv_observables_of_flavio():
    """Against flavio's own list: every observable counted as lepton-flavour violation names two charged leptons of
    different flavour (or is a decay or conversion of a muon or a tau without neutrinos), and none is a Z decay."""
    flavio = pytest.importorskip("flavio")
    import re
    names = list(flavio.classes.Observable.instances)
    hits = [n for n in names if dx.lfv_observable(n)]
    pair = re.compile(r"emu|mue|etau|taue|mutau|taumu")
    for n in hits:
        final = n.split("->", 1)[1]
        assert "nu" not in final and not n.startswith("BR(Z->")
        assert pair.search(final) or n.startswith(("BR(mu->", "CR(mu->", "BR(tau->"))
    assert len(hits) > 350 and not any(dx.bnv_observable(n) or dx.lnv_observable(n) for n in names)


def test_chl1_differs():
    assert dx.chl1_differs({("cHl1", (1, 2)): 1e-12 + 1e-12j, ("cHl3", (1, 2)): 2e-12 + 1e-12j})
    assert not dx.chl1_differs({("cHl1", (1, 2)): 1e-12 + 1e-12j, ("cHl3", (1, 2)): 1e-12 + 1e-12j})
    assert dx.chl1_differs({("cHl3", (2, 2)): 1e-12})
    assert not dx.chl1_differs({("cll", (1, 1, 1, 2)): 1.0})


def test_dsixtools_runner_marks_chl1_and_follows_the_installed_copy(tmp_path):
    ddir = tmp_path / "DsixTools"
    (ddir / "IO").mkdir(parents=True)
    (ddir / "IO" / "SMInput.dat").write_text("Block SM\n", encoding="utf-8")
    coeffs = {"cee[2, 2, 2, 3]": [1e-10, 0.0], "cHl1[1, 2]": [1e-13, 0.0], "cHl3[1, 2]": [7e-13, 0.0]}
    r = dx.Runner(ddir, "wolframscript", tmp_path / "w1", session=FakeDsixSession()).start()
    assert r.chl1_bug and r.input_fix_bug                                  # no Package/: cannot tell, so present
    _, info = r.wet(coeffs, 5000.0, [1.0])
    assert info["limitations"] == ["dsixtools.chl1_matching"]
    # a DsixTools without the two pieces of code: no mark, and a "fixed" input does not stop the run
    (ddir / "Package").mkdir()
    (ddir / "Package" / "tools.m").write_text("MCHl1New=ELh.MCHl1AtScale.EL;\n", encoding="utf-8")
    (ddir / "Package" / "input.m").write_text("checkAction[8]={...}/4\n", encoding="utf-8")
    r = dx.Runner(ddir, "wolframscript", tmp_path / "w2", session=FakeDsixSession()).start()
    assert not r.chl1_bug and not r.input_fix_bug
    _, info = r.wet(coeffs, 5000.0, [1.0])
    assert "limitations" not in info
    assert "Abort[]" not in dx.server_script_text(ddir, tmp_path / "s", abort_on_fix=False).split("RunDsixTools")[0]


def test_dsixtools_runner_refuses_a_fixed_input(tmp_path):
    ddir = tmp_path / "DsixTools"
    (ddir / "IO").mkdir(parents=True)
    (ddir / "IO" / "SMInput.dat").write_text("Block SM\n", encoding="utf-8")

    class Fixed(FakeDsixSession):
        def _request(self, text, timeout=None):
            return dx.INPUT_FIXED + "\n", 0.5, "p000001"
    r = dx.Runner(ddir, "wolframscript", tmp_path / "work", session=Fixed()).start()
    with pytest.raises(dx.RunnerError, match="input_fix"):
        r.wet({"cee[2, 2, 2, 3]": [1e-10, 0.0]}, 5000.0, [1.8])


def test_flavio_worker_with_the_left(tmp_path):
    """In a separate process: importing flavio and wilson changes PyYAML's safe loader for the whole process."""
    pytest.importorskip("flavio")
    cfg = {"wet": {"1.8": {"VeeRR_2223": [7.5e-11, -4.1e-10], "notabasisname_1": [1.0, 0.0]},
                   "1.0": {"VeeLL_1112": [1e-12, 0.0]}},
           "obs_scales": {"BR(tau->mumumu)": "1.8", "BR(mu->eee)": "1.0", "BR(tau->eee)": "9"},
           "observables": ["BR(tau->mumumu)", "BR(mu->eee)", "BR(tau->eee)"], "wcxf_dir": str(tmp_path)}
    (tmp_path / "in.json").write_text(json.dumps(cfg), encoding="utf-8")
    p = subprocess.run([sys.executable, str(REPO / "hepmate" / "steps" / "flavio_run.py"), str(tmp_path / "in.json"),
                        str(tmp_path / "out.json")], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    r = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert r["values"]["BR(tau->mumumu)"] > 1e-11 and r["values"]["BR(mu->eee)"] > 0
    assert "BR(tau->eee)" in r["errors"] and r["dropped"] == ["notabasisname_1"]
    assert (tmp_path / "wet_jms_1p8GeV.json").is_file()
