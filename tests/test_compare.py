"""hepmate compare: two SARAH models of the same physics whose YAMLs name the couplings differently (the agent's S1
against the battery's LQS1HM, 15 Dec 2026) pair their terms by structure and report the renaming as such."""
import shutil
from pathlib import Path

import pytest

from hepmate import i18n, load_model
from hepmate.compare import compare_models, coupling_renames, rename_couplings
from hepmate.sarah_gen import model_name, write_model

HERE = Path(__file__).resolve().parent
LQ = HERE.parent / "examples" / "leptoquark_s1.yaml"


@pytest.fixture(autouse=True)
def english(monkeypatch):
    monkeypatch.setenv("HEPMATE_LANG", "en")
    i18n.set_language("en")


def generate(tmp, text):
    d = tmp
    shutil.copytree(HERE / "data" / "sarah_sm", d / "Models" / "SM")
    spec = d / "m.yaml"
    spec.write_text(text, encoding="utf-8")
    m = load_model(spec)
    write_model(m, sarah_dir=str(d))
    return d / "Models" / model_name(m)


def test_renamed_couplings_are_the_same_terms(tmp_path):
    text = LQ.read_text(encoding="utf-8")
    renamed = text
    for old, new in (("lambda_L", "yLQL"), ("lambda_R", "yLQR"), ("m_S12", "MS1sq"), ("lambda_HS1", "lamHS")):
        assert old in renamed
        renamed = renamed.replace(old, new)
    a = generate(tmp_path / "a", text)
    b = generate(tmp_path / "b", renamed)
    S, I = compare_models(b, a)
    assert S == [], S
    ren = [x for x in I if "the same term, renamed" in x]
    assert len(ren) == 4, I
    # a term that is really missing is still a structural difference, next to the renamed ones
    shorter = "\n".join(ln for ln in renamed.splitlines() if "yLQR" not in ln) + "\n"
    c = generate(tmp_path / "c", shorter)
    S, I = compare_models(c, a)
    assert any("Lagrangian: missing in hepmate" in x and "lambdaR" in x.replace("_", "") for x in S), S
    assert sum("the same term, renamed" in x for x in I) == 3


def test_renames_need_a_unique_partner_and_keep_swaps():
    gen = "LagNoHC = -(a1 X.Y + b1 X.Z + c1 W.W);"
    ref = "LagNoHC = -(a0 X.Y + b0 X.Z + c1 W.W);"
    assert coupling_renames(gen, ref) == {"a0": "a1", "b0": "b1"}
    twice = "LagNoHC = -(p X.Y + q X.Y);"
    assert coupling_renames(twice, "LagNoHC = -(r X.Y + s X.Y);") == {}      # ambiguous: left as differences
    assert rename_couplings("A B AInput BIN AB", {"A": "B", "B": "A"}) == "B A BInput AIN AB"
