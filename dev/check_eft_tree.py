"""Compare Matchete's coefficients for the leptoquark S1 and the vector-like lepton E examples with the tree-level
results (the one-loop parts of Matchete change them by a few per cent).

    python3 dev/check_eft_tree.py ../results          # after dev/battery_stages.sh leptoquark_s1 vll

Tree-level results (conventions L_EFT = sum C O, Warsaw basis; Matchete agrees within 0.3-2 %, 12 Dec 2026):
  * S1 ~ (3b, 1, 1/3) with -L ⊃ lambda_L[i,j] Q_i L_j S1 (i quark, j lepton), M = M_S1:
        C_lq1[p,r,s,t] = +lambda_L[s,p]^* lambda_L[t,r] / (4 M^2),   C_lq3 = -C_lq1
  * E ~ (1, 1, -1) with -L ⊃ y_E[i] Ec L_i H^*, M = M_E:
        C_Hl1[p,r] = C_Hl3[p,r] = -y_E[p]^* y_E[r] / (4 M^2)
Prints, for every non-zero reference entry, Matchete's value, the reference and their ratio.
"""
import json
import sys
from pathlib import Path

import numpy as np


def coefficients(summary):
    out = {}
    for k, (re_, im) in summary["coefficients"].items():
        name, idx = k.split("[", 1)
        out[(name, tuple(int(x) for x in idx.rstrip("]").split(",") if x.strip()))] = complex(re_, im)
    return out


def cval(x):
    return np.array(x, dtype=complex)


def compare(title, got, ref):
    print(title)
    bad = 0
    for key, r in sorted(ref.items()):
        if abs(r) == 0:
            continue
        g = got.get(key, 0)
        ratio = g / r if r else float("nan")
        ok = abs(ratio - 1) < 0.1
        bad += not ok
        print(f"  {key[0]}{list(key[1])}: Matchete {g.real:+.4e}  reference {r.real:+.4e}  ratio {ratio.real:.4f}"
              f"  {'ok' if ok else 'CHECK'}")
    return bad


def main(results):
    results = Path(results)
    bad = 0
    s = results / "LQS1HM" / "matchete" / "summary.json"
    if s.exists():
        d = json.loads(s.read_text())
        lam, M = cval(d["point"]["lambdaL"]), float(np.real(d["point"]["MS1"]))
        ref = {}
        for p in range(3):
            for r in range(3):
                for s_ in range(3):
                    for t in range(3):
                        v = np.conj(lam[s_, p]) * lam[t, r] / (4 * M ** 2)
                        ref[("clq1", (p + 1, r + 1, s_ + 1, t + 1))] = v
                        ref[("clq3", (p + 1, r + 1, s_ + 1, t + 1))] = -v
        bad += compare(f"S1 leptoquark (M = {M:.1f} GeV, scale {d['scale_GeV']} GeV)", coefficients(d), ref)
    else:
        print(f"no {s}")
    s = results / "VLLHM" / "matchete" / "summary.json"
    if s.exists():
        d = json.loads(s.read_text())
        y, M = cval(d["point"]["yE"]), float(np.real(d["point"]["MEh"]))
        ref = {}
        for p in range(3):
            for r in range(3):
                v = -np.conj(y[p]) * y[r] / (4 * M ** 2)
                ref[("cHl1", (p + 1, r + 1))] = v
                ref[("cHl3", (p + 1, r + 1))] = v
        bad += compare(f"vector-like lepton E (M = {M:.1f} GeV)", coefficients(d), ref)
    else:
        print(f"no {s}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "../results"))
