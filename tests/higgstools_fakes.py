"""A fake HiggsTools (the Python package ``Higgs``) for the tests, with the parts of the real API that HEPmate uses
(HiggsTools 1.3): ids must be strings, ``predictionsFromDict`` takes ``calcggH``/``calcHgamgam``, and
``readHB5Datafiles`` reads ``MH_GammaTot.dat`` and ``effC.dat``. Every call to ``predictionsFromDict`` is appended
to ``$HT_FAKE_LOG`` (JSON lines), so that a test can check what HEPmate passed."""
import os
import stat
import sys
import textwrap
from pathlib import Path

INPUT = '''
import json, os
from Higgs.predictions import Predictions

EFFC = ["ss_s", "ss_p", "cc_s", "cc_p", "bb_s", "bb_p", "tt_s", "tt_p", "mumu_s", "mumu_p", "tautau_s", "tautau_p",
        "WW", "ZZ", "Zgam", "gamgam", "gg", "ggZ"]


class _Row:
    def __init__(self, d):
        self.d = d

    def to_dict(self):
        return dict(self.d)


class _DF:
    def __init__(self, d):
        self.iloc = [_Row(d)]
        self.columns = list(d)


def readHB5Datafiles(prefix, neutralIds, chargedIds):
    mh = open(prefix + "MH_GammaTot.dat").read().split()
    n = len(neutralIds)
    if (len(mh) - 1) // 2 != n:
        raise ValueError("wrong number of neutral scalars")
    effc = open(prefix + "effC.dat").read().split()[1:]
    row = {}
    for k, i in enumerate(neutralIds):
        row["m_" + i], row["w_" + i], row["CP_" + i] = float(mh[1 + k]), float(mh[1 + n + k]), 1
        for j, name in enumerate(EFFC):
            row["effc_%s_%s" % (i, name)] = float(effc[k * len(EFFC) + j])
    return _DF(row)


def predictionsFromDict(data, neutralIds, singleChargedIds, doubleChargedIds, calcggH=True, calcHgamgam=True):
    for i in list(neutralIds) + list(singleChargedIds):
        if not isinstance(i, str):
            raise TypeError("BsmParticle(id: str, ...): invoked with %r" % (i,))
    log = os.environ.get("HT_FAKE_LOG")
    if log:
        with open(log, "a") as fh:
            fh.write(json.dumps({"data": data, "neutral": list(neutralIds), "calcggH": calcggH,
                                 "calcHgamgam": calcHgamgam}) + "\\n")
    p = Predictions()
    i = neutralIds[0]
    p.m, p.dm = data["m_" + i], data.get("dm_" + i, 0.0)
    p.gamgam = data["effc_%s_gamgam" % i] if not calcHgamgam else 1.0
    p.zgam = data.get("effc_%s_Zgam" % i, 0.0)
    return p
'''

PREDICTIONS = '''
class ECharge:
    neutral, single = "neutral", "single"


class CP:
    even, odd = "even", "odd"


class _Particle:
    def __init__(self, pid, charge, cp):
        if not isinstance(pid, str):
            raise TypeError("id must be str")
        self.pid = pid

    def setMass(self, m):
        self.m = m

    def setMassUnc(self, dm):
        self.dm = dm


class Predictions:
    m, dm, gamgam, zgam = 125.09, 0.0, 1.0, 1.0

    def addParticle(self, p):
        self.part = p
        return p


BsmParticle = _Particle
smLikeEffCouplings = "SM"


def effectiveCouplingInput(h, cpl):
    h.cpl = cpl
'''

SIGNALS = '''
SM_CHI2 = 152.553           # the chi2 of the rates of an SM-like scalar; the mass measurement adds _mass()
MASS, MASS_ERR = 125.25, 0.17    # the Higgs-mass measurement of HS dataset v1.1 (PDG combination)


def _m_dm(p):
    part = getattr(p, "part", None)
    if part is not None:                       # the SM reference of HEPmate (addParticle, setMass, setMassUnc)
        return part.m, getattr(part, "dm", 0.0)
    return p.m, p.dm


def _mass(p):
    m, dm = _m_dm(p)
    return (max(0.0, abs(m - MASS) - dm) / MASS_ERR) ** 2


def _rates(p):
    return SM_CHI2 + 200.0 * (p.gamgam - 1.0) ** 2 + 0.15 * (1.0 - p.zgam)


def _chi2(p):
    return _rates(p) + _mass(p)


class _Meas:
    def __init__(self, name, w, ident, cite=""):
        self.name, self.w, self.ident, self.cite = name, w, ident, cite

    def __call__(self, p):
        return _mass(p) if self.w is None else self.w * _rates(p)

    def reference(self):
        return self.name

    def citeKey(self):
        return self.cite

    def id(self):
        return self.ident


class Signals:
    def __init__(self, path):
        import os
        if not os.path.isdir(path):
            raise ValueError("no dataset at " + path)

    def observableCount(self):
        return 159

    def measurements(self):
        return [_Meas("2103.06956", 0.6, 210306956), _Meas("2207.00348", 0.4, 220700348),
                _Meas("", None, 1812251, "ParticleDataGroup:2020ssz")]

    def __call__(self, p):
        return _chi2(p)
'''

BOUNDS = '''
class _Limit:
    def reference(self):
        return "1409.6212"

    def processDesc(self):
        return "[HW,HZ]>[bb]"

    def collider(self):
        return "LHC8"


class _Applied:
    def __init__(self, r):
        self.r = r

    def obsRatio(self):
        return self.r

    def expRatio(self):
        return 1.34

    def limit(self):
        return _Limit()

    def contributingParticles(self):
        return ["25"]


class _Result:
    def __init__(self, m):
        self.allowed = m < 130.0
        r = 0.84 if self.allowed else 14.3
        self.selectedLimits = {"25": _Applied(r)}
        self.appliedLimits = [_Applied(r)]


class Bounds:
    def __init__(self, path):
        import os
        if not os.path.isdir(path):
            raise ValueError("no dataset at " + path)

    def limits(self):
        return list(range(310))

    def __call__(self, p):
        return _Result(p.m)
'''


def make_higgstools(folder, version="1.3.0"):
    """A HiggsTools folder like the probe's (hbdataset/, hsdataset/, venv/bin/python) with the fake package.
    Returns the path of its python."""
    folder = Path(folder)
    site = folder / "site"
    for sub, text in (("Higgs/__init__.py", ""), ("Higgs/predictions/__init__.py", PREDICTIONS),
                      ("Higgs/bounds/__init__.py", BOUNDS), ("Higgs/signals/__init__.py", SIGNALS),
                      ("Higgs/tools/__init__.py", ""), ("Higgs/tools/Input.py", INPUT)):
        f = site / sub
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    dist = site / f"Higgs-{version}.dist-info"
    dist.mkdir(parents=True, exist_ok=True)
    (dist / "METADATA").write_text(f"Metadata-Version: 2.1\nName: Higgs\nVersion: {version}\n", encoding="utf-8")
    for d in ("hbdataset", "hsdataset"):
        (folder / d).mkdir(parents=True, exist_ok=True)
        (folder / d / "data.json").write_text("{}", encoding="utf-8")
    (folder / "hsdataset" / "h125").mkdir(exist_ok=True)               # as in HS dataset v1.1: no arXiv reference
    (folder / "hsdataset" / "h125" / "mass_LHC13_LHCComb_36.json").write_text(
        '{"id": 1812251, "reference": "", "citeKey": "ParticleDataGroup:2020ssz", "collider": "LHC13", '
        '"subMeasurements": {"gamgam_4l_comb": {"obsMass": [125.08, 125.25, 125.42]}}}', encoding="utf-8")
    py = folder / "venv" / "bin" / "python"
    py.parent.mkdir(parents=True, exist_ok=True)
    py.write_text(f'#!/bin/sh\nPYTHONPATH="{site}" exec "{sys.executable}" "$@"\n', encoding="utf-8")
    py.chmod(py.stat().st_mode | stat.S_IEXEC)
    return py
