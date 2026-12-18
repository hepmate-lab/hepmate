"""The CKM warning (hepmate.ckm) for spectra whose quarks mix with vector-like ones. The DarkBS point is a real SPheno
4.0.5 spectrum (tests/data/ckm, from the user's machine, 5 Dec 2026); the other spectra, and the SPheno of the
command-line tests, are fakes."""
import json
import math
import stat
from pathlib import Path

import pytest

from hepmate import ckm, slha
from hepmate.spec import load_model
from hepmate.workspace import Workspace

ROOT = Path(__file__).resolve().parents[1]
DARKBS = ROOT / "examples" / "darkbs.yaml"
SCOTO = ROOT / "examples" / "scotogenic.yaml"
BAD = ROOT / "tests" / "data" / "ckm" / "SPheno.spc.DarkBSHM_ckm"
TEMPLATE = ROOT / "tests" / "data" / "reference" / "darkbs" / "LesHouches.in.DarkBS"
NAME = "DarkBSHM"


def _matrix_block(name, M):
    lines = [f"Block {name} Q=  1.60000000E+02  # ()"]
    for i, row in enumerate(M, 1):
        for j, v in enumerate(row, 1):
            lines.append(f"  {i}  {j}    {v: .8E}   # {name}({i},{j})")
    return "\n".join(lines) + "\n"


def sm_like(vckmin=None, perturb=None):
    """A 4x4 spectrum whose light 3x3 block is the CKM matrix of SPheno (real, delta = 0) and the fourth up and down
    states decoupled: Z_UL = diag(V, 1), Z_DL = 1. ``perturb`` (row, col, value) changes one element of Z_UL."""
    lam, A, rho, eta = vckmin or ckm.SPHENO_WOLFENSTEIN
    V = [[x.real for x in row] for row in ckm.wolfenstein(lam, A, rho, 0.0)]       # real orthogonal
    zu = [list(r) + [0.0] for r in V] + [[0.0, 0.0, 0.0, 1.0]]
    if perturb:
        zu[perturb[0]][perturb[1]] = perturb[2]
    zd = [[1.0 if i == j else 0.0 for j in range(4)] for i in range(4)]
    text = BAD.read_text(encoding="utf-8").split("Block UDLMIX")[0]          # block MASS of the real point
    text += _matrix_block("UDLMIX", zd) + _matrix_block("UULMIX", zu)
    if vckmin:
        text += "Block VCKMIN\n" + "".join(f" {k} {v:.6E}\n" for k, v in enumerate(vckmin, 1))
    return text


@pytest.fixture(autouse=True)
def english():
    from hepmate import i18n
    old = i18n.get_language()
    i18n.set_language("en")
    yield
    i18n.set_language(old)


@pytest.fixture(scope="module")
def pairs():
    return ckm.doublet_pairs(load_model(str(DARKBS)))


# ------------------------------------------------------------------ the pieces
def test_doublet_columns_of_darkbs(pairs):
    # Fu: {uL (3 generations), u4}, Fd: {dL (3), d4}: four doublet pairs, in SARAH's order
    assert pairs == {"up": 4, "down": 4, "pairs": [(0, 0), (1, 1), (2, 2), (3, 3)]}


def test_reference_is_spheno_default_or_vckmin():
    V, src = ckm.reference(None)
    assert src == "spheno_default"
    assert abs(V[0][1]) == pytest.approx(0.2253, abs=2e-4) and abs(V[1][2]) == pytest.approx(0.0412, abs=2e-4)
    for row in V:                                            # unitary
        assert sum(abs(x) ** 2 for x in row) == pytest.approx(1.0, abs=1e-12)
    V2, src2 = ckm.reference(slha.parse("Block VCKMIN\n 1 0.2265\n 2 0.807\n 3 0.141\n 4 0.343\n"))
    assert src2 == "VCKMIN" and abs(V2[0][1]) == pytest.approx(0.2265, abs=1e-5)


def test_the_real_darkbs_point_is_flagged(pairs):
    res = ckm.check(slha.read(BAD), pairs)
    assert res["status"] == "off" and res["source"] == "spheno_default"
    V = res["V"]                                             # the numbers of claude/darkbs_ckm_point.md
    assert V[0][0] == pytest.approx(0.446, abs=1e-3) and V[0][1] == pytest.approx(0.895, abs=1e-3)
    assert V[1][0] == pytest.approx(0.895, abs=1e-3) and V[1][1] == pytest.approx(0.446, abs=1e-3)
    assert V[2][2] == pytest.approx(1.000, abs=1e-3)
    assert {n for n, _, _ in res["worst"][:2]} == {"V_us", "V_cd"}
    msg = ckm.warning(res)
    assert msg.startswith("⚠ CKM matrix from UULMIX and UDLMIX") and "|V_us| = 0.895 (SM 0.225)" in msg


def test_sm_like_spectrum_is_not_flagged(pairs):
    res = ckm.check(slha.parse(sm_like()), pairs)
    assert res["status"] == "ok" and res["max_deviation"] < 0.05 and ckm.warning(res) is None
    # V_cb removed: below the 20 % tolerance of a 0.041 element, so flagged
    res = ckm.check(slha.parse(sm_like(perturb=(1, 2, 0.0))), pairs)
    assert res["status"] == "off" and res["worst"][0][0] in ("V_cb", "V_ts")
    # VCKMIN in the spectrum (or the input) is the reference
    other = (0.30, 0.8, 0.13, 0.35)
    res = ckm.check(slha.parse(sm_like(vckmin=other)), pairs)
    assert res["source"] == "VCKMIN" and res["status"] == "ok"
    res = ckm.check(slha.parse(sm_like(vckmin=other)), pairs, slha.parse(sm_like(vckmin=ckm.SPHENO_WOLFENSTEIN)))
    assert res["source"] == "VCKMIN" and res["status"] == "ok"          # the spectrum's own block comes first
    res = ckm.check(slha.parse(sm_like()), pairs, slha.parse("Block VCKMIN\n 1 0.30\n 2 0.8\n 3 0.13\n 4 0.35\n"))
    assert res["source"] == "VCKMIN" and res["status"] == "off"


def test_nothing_to_check_or_another_basis(pairs):
    three = "Block UULMIX\n 1 1 1.0\n 2 2 1.0\n 3 3 1.0\nBlock UDLMIX\n 1 1 1.0\n 2 2 1.0\n 3 3 1.0\n"
    assert ckm.check(slha.parse(three), pairs) is None               # three up and three down quarks
    assert ckm.check(slha.parse("Block MASS\n 2 2.5E-03 # Fu_1\n"), pairs) is None
    sm = ckm.doublet_pairs(load_model(str(SCOTO)))
    assert sm["up"] == sm["down"] == 3
    res = ckm.check(slha.read(BAD), sm)                              # 4 x 4 matrices, 3 columns in the YAML
    assert res == {"status": "not_checked", "reason": "basis", "columns": [3, 3], "matrices": [4, 4]}


def test_a_singlet_vector_like_quark_has_no_partner(tmp_path):
    """An up-type vector-like singlet T (3, 1, 2/3) enters UULMIX but not the charged current of the doublets."""
    text = DARKBS.read_text(encoding="utf-8")
    text = text.replace('{name: QL, spin: 1/2, gen: 1, rep: {SU3c: "3",  SU2L: "2"}, charge: {U1Y: 1/6,  U1X: 2},  sarah: {name: qL, components: "{u4, d4}"}}',
                        '{name: TL, spin: 1/2, gen: 1, rep: {SU3c: "3",  SU2L: "1"}, charge: {U1Y: 2/3,  U1X: 2},  sarah: {name: tL, components: "u4"}}')
    text = text.replace('{name: QR, spin: 1/2, gen: 1, rep: {SU3c: "3b", SU2L: "2"}, charge: {U1Y: -1/6, U1X: -2}, sarah: {name: qR, components: "{d5, u5}"}}',
                        '{name: TR, spin: 1/2, gen: 1, rep: {SU3c: "3b", SU2L: "1"}, charge: {U1Y: -2/3, U1X: -2}, sarah: {name: tR, components: "conj[u5]"}}')
    text = text.replace('fields: ["QL", "QR"]', 'fields: ["TL", "TR"]').replace('fields: ["Phi", "QR", "Q"]', 'fields: ["Phi", "TR", "Q"]')
    spec = tmp_path / "t.yaml"
    spec.write_text(text, encoding="utf-8")
    p = ckm.doublet_pairs(load_model(str(spec)))
    assert p == {"up": 4, "down": 3, "pairs": [(0, 0), (1, 1), (2, 2)]}


def test_point_check_and_report(pairs, tmp_path):
    import hepmate.__main__ as hm
    pc = ckm.PointCheck(load_model(str(DARKBS)))
    assert pc(BAD) == pytest.approx(2.974, abs=1e-3)
    good = tmp_path / "good.spc"
    good.write_text(sm_like(), encoding="utf-8")
    assert pc(good) is None and pc(tmp_path / "missing.spc") is None
    import io
    out, res = io.StringIO(), {}
    rows = [{"status": "ok", "info": {"ckm_off": 2.97}}, {"status": "ok", "info": {}}, {"status": "spheno_failed"}]
    hm._report_ckm(rows, res, out)
    assert res["ckm_off"] == 1 and "⚠ 1 of 2 points with a CKM matrix far from the SM" in out.getvalue()
    out, res = io.StringIO(), {}
    hm._report_ckm([{"status": "ok", "ckm_off": 0.5}, {"status": "ok"}], res, out, what="nodes")   # profile nodes
    assert "1 of 2 nodes" in out.getvalue()
    out, res = io.StringIO(), {}
    hm._report_ckm([{"status": "ok", "info": {}}], res, out)
    assert out.getvalue() == "" and "ckm_off" not in res


# ------------------------------------------------------------------ the commands, with a fake SPheno
FAKE_BIN = r"""#!/bin/sh
gx=$(awk 'toupper($1)=="BLOCK"{b=toupper($2);next} b=="MINPAR"&&$1==20{print $2}' "$1")
if awk "BEGIN{exit !($gx < 0.1)}"; then cp "{bad}" "$2"; else cp "{good}" "$2"; fi
"""


@pytest.fixture
def cli(tmp_path, monkeypatch):
    import hepmate.__main__ as hm
    good = tmp_path / "good.spc"
    good.write_text(sm_like(), encoding="utf-8")
    spheno = tmp_path / "SPheno"
    (spheno / NAME / "Input_Files").mkdir(parents=True)
    (spheno / NAME / "Input_Files" / f"LesHouches.in.{NAME}").write_text(TEMPLATE.read_text(encoding="utf-8"), encoding="utf-8")
    (spheno / "bin").mkdir()
    b = spheno / "bin" / f"SPheno{NAME}"
    b.write_text(FAKE_BIN.replace("{bad}", str(BAD)).replace("{good}", str(good)), encoding="utf-8")
    b.chmod(b.stat().st_mode | stat.S_IEXEC)
    ws = Workspace(tmp_path, tmp_path / "SARAH", spheno, "wolframscript")
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    monkeypatch.setenv("HEPMATE_LANG", "en")
    return hm, ws.root / "results" / NAME


@pytest.mark.posix_shell
def test_spheno_run_prints_the_warning(cli, capsys):
    hm, res = cli
    assert hm.main(["spheno", str(DARKBS), "--run", "--set", "MINPAR.20=0.05", "--set", "MINPAR.21=4000"]) == 0
    out = capsys.readouterr().out
    assert "⚠ CKM matrix from UULMIX and UDLMIX far from the SM" in out and "|V_us| = 0.895" in out
    s = json.loads((res / "spheno" / "summary.json").read_text(encoding="utf-8"))
    assert s["ckm"]["status"] == "off" and s["ckm"]["source"] == "spheno_default"
    from hepmate.agent.summaries import summarize           # what the own assistant reads
    w = summarize("spheno", {"step": "spheno", "summary": s})["ckm_warning"]
    assert w.startswith("CKM matrix from UULMIX and UDLMIX far from the SM") and "|V_us| = 0.895 (SM 0.225)" in w
    assert hm.main(["spheno", str(DARKBS), "--run"]) == 0                  # g_X = 1: the SM-like spectrum
    out = capsys.readouterr().out
    assert "CKM" not in out
    assert json.loads((res / "spheno" / "summary.json").read_text(encoding="utf-8"))["ckm"]["status"] == "ok"


@pytest.mark.posix_shell
def test_scan_counts_the_points(cli, capsys):
    hm, res = cli
    assert hm.main(["scan", str(DARKBS), "--param", "gX=0.05:0.5", "--points", "4", "--method", "grid",
                    "--label", "s1", "--json"]) == 0
    cap = capsys.readouterr()
    out = json.loads(cap.out)
    assert out["ok"] == 4 and out["ckm_off"] == 1
    assert "⚠ 1 of 4 points with a CKM matrix far from the SM" in cap.err + cap.out
    rows = [json.loads(x) for x in (res / "scan" / "s1" / "points.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["params"]["gX"] < 0.1 for r in rows] == [("ckm_off" in r["info"]) for r in rows]
    assert "ckm_off" not in (res / "scan" / "s1" / "points.csv").read_text(encoding="utf-8")      # no new column


@pytest.fixture
def spec_with_data(tmp_path):
    spec = tmp_path / "darkbs_data.yaml"
    spec.write_text(DARKBS.read_text(encoding="utf-8") + "\nlikelihood:\n  mode: user\n  data:\n"
                    "    - {observable: m(hh_1), value: 125.5, sigma: 1}\n", encoding="utf-8")
    return spec


@pytest.mark.posix_shell
def test_profile_counts_the_nodes(cli, spec_with_data, capsys):
    pytest.importorskip("matplotlib")
    hm, res = cli
    assert hm.main(["profile", str(spec_with_data), "--label", "p1", "--x", "gX=0.05:0.5", "--y", "MZp=2000:4000",
                    "--grid", "3", "--adapt", "0", "--no-plot", "--json"]) == 0
    cap = capsys.readouterr()
    out = json.loads(cap.out)
    nodes = [json.loads(x) for x in (res / "profile" / "p1" / "grid.jsonl").read_text(encoding="utf-8").splitlines() if '"node"' in x]
    flagged = [g for g in nodes if "ckm_off" in g]
    assert flagged and all(g["params"]["gX"] < 0.1 for g in flagged) and out["ckm_off"] == len(flagged) == 3
    assert f"⚠ 3 of {len(nodes)} nodes with a CKM matrix far from the SM" in cap.err + cap.out


@pytest.mark.posix_shell
def test_fit_counts_the_evaluations(cli, spec_with_data, capsys):
    hm, res = cli
    assert hm.main(["fit", str(spec_with_data), "--label", "f1", "--param", "gX=0.05:0.5", "--max-evals", "12", "--seed", "1",
                    "--json"]) == 0
    cap = capsys.readouterr()
    out = json.loads(cap.out)
    hist = [json.loads(x) for x in (res / "fit" / "f1" / "history.jsonl").read_text(encoding="utf-8").splitlines()]
    n = sum(1 for r in hist if "ckm_off" in (r.get("info") or {}))
    assert n == sum(1 for r in hist if r["status"] == "ok" and r["params"]["gX"] < 0.1)
    assert n > 0 and out["ckm_off"] == n and "points with a CKM matrix far from the SM" in cap.err + cap.out
