"""flavio_run helpers that need no flavio installation."""
import sys

import pytest


def test_sm_values_and_ratios(monkeypatch):
    """14 Dec 2026: flavio's SM prediction and the ratio for each observable, so that an agent needs no point with the
    couplings at zero to compare with the SM (LFV observables: SM 0, no ratio)."""
    import types
    from hepmate.steps import flavio_run as fr
    fake = types.SimpleNamespace(sm_prediction=lambda o: {"BR(B+->Knunu)": 4.7e-6, "BR(mu->egamma)": 0.0}[o])
    monkeypatch.setitem(sys.modules, "flavio", fake)
    monkeypatch.setattr(fr, "_SM", {})
    out = {"values": {"BR(B+->Knunu)": 5.11e-6, "BR(mu->egamma)": 1e-14}}
    fr.add_sm(out, ["BR(B+->Knunu)", "BR(mu->egamma)", "BR(Bs->mumu)"])
    assert out["sm_values"] == {"BR(B+->Knunu)": 4.7e-6, "BR(mu->egamma)": 0.0}
    assert out["ratios"] == {"BR(B+->Knunu)": pytest.approx(5.11 / 4.7)}
