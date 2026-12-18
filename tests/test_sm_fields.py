"""The roles of the SM fields come from SU(3)_c x SU(2)_L x U(1)_Y alone (16 Dec 2026): in gauged B-L the SM
fermions carry B-L, and the checks recognised only H, so the agent of example 3 had to mark them with sm: true."""
from pathlib import Path

from hepmate import load_model
from hepmate.analysis import sm_fields

EX = Path(__file__).resolve().parents[1] / "examples"
ROLES = {"Q": "Q", "uc": "uc", "dc": "dc", "L": "L", "ec": "ec", "H": "H"}


def test_gauged_b_minus_l_without_sm_true():
    text = (EX / "bl_zprime.yaml").read_text(encoding="utf-8")
    assert "sm: true" not in text
    assert sm_fields(load_model(EX / "bl_zprime.yaml")) == ROLES


def test_neutral_fields_first_and_ambiguity(tmp_path):
    """Of two fields with the quantum numbers of a role, the one neutral under the extra U(1) is the SM one; two
    charged ones and no neutral one leave the role open, unless one of them is marked sm: true."""
    base = (EX / "bl_zprime.yaml").read_text(encoding="utf-8")
    m = load_model(EX / "bl_zprime.yaml")
    L = m.fields["L"]
    assert L.charges and any(v != 0 for u, v in L.charges.items() if u != m.electric["Y_of"])
    line = next(ln for ln in base.splitlines() if ln.strip().startswith("- {name: L,"))
    copy = ('  - {{name: {0}, spin: 1/2, gen: 3, rep: {{SU2L: "2"}}, charge: {{U1Y: -1/2{1}}}, '
            'sarah: {{name: {2}, components: "{{v{2}, e{2}}}"}}}}')
    spec = tmp_path / "two.yaml"
    # a second copy of L, neutral under B-L: it becomes the SM doublet
    spec.write_text(base.replace(line, line + "\n" + copy.format("L2", "", "lb")), encoding="utf-8")
    assert sm_fields(load_model(spec))["L"] == "L2"
    # two copies charged under B-L: no L, unless one is marked
    twin = copy.format("L3", ", U1BL: -1", "lc")
    spec.write_text(base.replace(line, line + "\n" + twin), encoding="utf-8")
    assert "L" not in sm_fields(load_model(spec))
    spec.write_text(base.replace(line, line.replace("{name: L, ", "{name: L, sm: true, ") + "\n" + twin),
                    encoding="utf-8")
    assert sm_fields(load_model(spec))["L"] == "L"
