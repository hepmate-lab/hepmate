"""A fake Z'-explorer for the tests: the layout of the real one (lib/, cards/, incard/), a makefile that 'compiles'
by copying a Python script to program.out, and a program that does what lib/program.cpp and lib/aux.cpp do (read on
2 Dec 2026, commit 2091815): the same widths, branching ratios, production from the tables at the nearest mass,
sigma_lim = 1e9 pb at the first and last mass of a limit table, and the same output files (fixed point, 12
decimals). Its tables are invented (smooth exponentials over the mass ranges of the real ones)."""
import math
import sys
from pathlib import Path

# mass ranges (TeV) of the real limit tables (cards/exp_card_N.dat) and invented sigma_lim(M) = a exp(-b M) pb
EXP = {1: (1.18, 6.99, 5e-2, 0.9), 2: (1.21, 4.50, 5e-3, 0.9), 3: (0.51, 7.00, 20.0, 1.3), 4: (0.21, 5.40, 1e-2, 1.2),
       5: (0.23, 5.40, 6e-3, 1.1), 6: (0.20, 3.99, 1.5, 1.2), 7: (0.904, 6.999, None, 0), 8: (1.00, 4.50, 1e-2, 1.0),
       9: (0.81, 4.50, 3e-2, 1.0), 10: (0.904, 6.999, None, 0)}
SIM = (100.0, 50.0, 10.0, 8.0, 5.0)          # sigma(q qbar -> Z') = c exp(-1.5 M) pb for unit couplings, q = u d c s b

PROGRAM = r'''#!{python}
import math, os, sys
os.makedirs("output", exist_ok=True); os.makedirs("extra", exist_ok=True)
os.system("cd cards/ ;bash rows_card_maker.bash; cd ..")
def table(p):
    return [[float(x) for x in l.split()] for l in open(p) if l.split()]
card = table("incard/card_1.dat")
if any(len(r) != 26 for r in card):
    print("\nError: the number of columns of the input card must be 26\n"); sys.exit(1)
sims = [table("cards/sim_card_%d.dat" % i) for i in range(1, 6)]
exps = [table("cards/exp_card_%d.dat" % i) for i in range(1, 11)]
near = lambda t, m: min(range(len(t)), key=lambda i: abs(m - t[i][0]))
pi = math.pi
out, wid = [], []
for r in card:
    m = r[0]
    w = [3 * m * 2 / (48 * pi) * (r[1 + 2 * i] ** 2 + r[2 + 2 * i] ** 2) for i in range(5)]
    gl, gr, mt = r[11], r[12], 0.174
    w.append(m * 3 / (48 * pi) * math.sqrt(1 - 4 * (mt / m) ** 2) * ((gr - gl) ** 2 * (1 - 4 * (mt / m) ** 2)
             + (gr + gl) ** 2 * (1 + 2 * (mt / m) ** 2)) if m > 2 * mt else 0.0)
    w += [m * 2 / (48 * pi) * (r[13 + 2 * i] ** 2 + r[14 + 2 * i] ** 2) for i in range(3)]
    w += [r[19], r[20], r[21], r[25], 0.0, 0.0]
    tot = sum(w)
    br = [sum(w[0:4]) / tot] + [w[i] / tot for i in (4, 5, 6, 7, 8, 9, 10, 11, 12)]
    k = near(sims[0], m)
    sigma = sum((r[1 + 2 * i] ** 2 + r[2 + 2 * i] ** 2) * sims[i][k][1] for i in range(5))
    S = []
    for j in range(10):
        ke = near(exps[j], m)
        lim = 1e9 if ke in (0, len(exps[j]) - 1) else exps[j][ke][1]
        S.append(sigma * br[j] / lim)
    out.append(r + S[:9] + [0.0, S[9], tot, 1.0 if tot / m > 0.05 else 0.0])
    wid.append(w)
with open("extra/2.dat", "w") as f:
    f.write("\t".join(["G"] * 15) + "\n")
    for w in wid:
        f.write("".join("%.12f\t" % x for x in w) + "\n")
with open("output/1.dat", "w") as f:
    f.write("\t".join(["H"] * 39) + "\n")
    for o in out:
        f.write("".join("%.12f\t" % x for x in o) + "\n")
print("\nOutput has been written to: ./output/1.dat \n")
'''


def make_zprime(root, nested=True):
    """A fake clone of Z'-explorer in ``root`` (with the program in ``Z'-explorer 2.0/`` as in the real repository
    when ``nested``). Returns the folder with lib/ and cards/."""
    root = Path(root)
    z = root / "Z'-explorer 2.0" if nested else root
    (z / "lib").mkdir(parents=True)
    (z / "cards" / "DM" / "AXIAL").mkdir(parents=True)
    (z / "incard" / "example").mkdir(parents=True)
    (z / "lib" / "program.cpp").write_text("// fake\n", encoding="utf-8")
    (z / "lib" / "aux.cpp").write_text("// fake\n", encoding="utf-8")
    (z / "lib" / "fake_program.py").write_text(PROGRAM.replace("{python}", sys.executable), encoding="utf-8")
    (z / "lib" / "makefile").write_text("go: program.cpp aux.cpp\n\tcp fake_program.py ../program.out\n"
                                        "\tchmod +x ../program.out\n", encoding="utf-8")
    (z / "cards" / "rows_card_maker.bash").write_text("#!/bin/bash\nrm -f rows_card_1.dat\n"
                                                      "echo 'fake' > rows_card_1.dat\n", encoding="utf-8")
    (z / "cards" / "DM" / "AXIAL" / "DM_1.dat").write_text("1.0 0.1 1.0\n", encoding="utf-8")
    masses = [0.4 + 0.1 * i for i in range(78)]                      # 0.4 ... 8.1 TeV
    for i, c in enumerate(SIM, 1):
        (z / "cards" / f"sim_card_{i}.dat").write_text("".join(f"{m:.3f} {c * math.exp(-1.5 * m):.6e}\n"
                                                               for m in masses), encoding="utf-8")
    for n, (lo, hi, a, b) in EXP.items():
        ms = [lo + (hi - lo) * i / 199 for i in range(200)]
        (z / "cards" / f"exp_card_{n}.dat").write_text("".join(
            f"{m:.4f} {(1e9 if a is None else a * math.exp(-b * m)):.6e}\n" for m in ms), encoding="utf-8")
    return z


def spectrum(mass=4000.0, total=40.0, brs=None, zp=True, extra_mass=""):
    """A SPheno-like spectrum with a Z' (PDG 32, VZp) of mass ``mass`` and total width ``total`` (GeV), decaying
    with the branching ratios ``brs`` {(id1, id2): br}."""
    brs = brs or {(-1, 1): 0.05, (-2, 2): 0.05, (-3, 3): 0.05, (-4, 4): 0.05, (-5, 5): 0.05, (-6, 6): 0.05,
                  (-11, 11): 0.0001, (-13, 13): 0.30, (-15, 15): 0.001, (-12, 12): 0.02, (-14, 14): 0.02,
                  (-16, 16): 0.02, (-24, 24): 0.03, (23, 25): 0.03, (-50, 50): 0.10, (-13, 17): 0.13}
    s = ("Block MASS  # Mass spectrum\n#   PDG code      mass          particle\n"
         "        25     1.25000000E+02  # hh_1\n        35     2.00000000E+03  # hh_2\n"
         "        23     9.11887000E+01  # VZ\n        24     8.03500000E+01  # VWp\n"
         "        50     1.73205081E+03  # chi\n")
    if zp:
        s += f"        32     {mass:.8E}  # VZp\n"
    s += extra_mass
    if zp:
        s += f"DECAY        32     {total:.8E}   # VZp\n#    BR                NDA      ID1      ID2\n"
        for (a, b), br in brs.items():
            s += f"     {br:.8E}    2     {a:>6d}   {b:>6d}   # BR(VZp)\n"
        s += "DECAY1L      32     4.00000000E+01   # VZp\n     5.00000000E-01    2      -13     13\n"
    return s
