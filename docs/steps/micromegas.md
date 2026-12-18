# micrOMEGAs

Relic density and direct detection, from SARAH's CalcHEP output and an SPheno spectrum: the dark-matter candidate,
Ω h², the freeze-out temperature, the annihilation channels, the spin-independent and spin-dependent cross sections
with nucleons, event rates, and the comparison of σ_SI on xenon with the limits that micrOMEGAs carries.

> **Ask the assistant:** "Compute the relic density and the direct detection of `models/scoto.yaml` at the base point,
> and tell me whether the point is excluded."\
> **It runs:** `hepmate all models/scoto.yaml --only sarah,spheno,micromegas`\
> **Results:** `results/<Model>/micromegas/summary.json` (`omega_h2`, the channels, `direct_detection`), with
> micrOMEGAs' own output files

## Usage

```
python -m hepmate init .. --micromegas-src /path/micromegas_5.x.y      # private copy, recompiled
python -m hepmate sarah model.yaml --run calchep
python -m hepmate micromegas model.yaml                                # uses the latest SPheno .spc
python -m hepmate micromegas model.yaml --spc other.spc --reference output.dat
python -m hepmate micromegas model.yaml --point NAME                   # spheno_NAME/ -> micromegas_NAME/
```

**Named points.** `--point NAME` reads the spectrum of `hepmate spheno model.yaml --run --point NAME`
(`results/<Model>/spheno_NAME/`) and writes `results/<Model>/micromegas_NAME/`, so the base point's results stay
(`--matchete-point`: `spheno_matchete/` and `micromegas_matchete/`), as for HiggsTools and Z'-explorer. `--spc` is
for a spectrum of your own and writes the base point's folder.

**Versions.** The step compiles one of the programs that SARAH writes with the CalcHEP output (`CalcOmega*.cpp`).
SARAH 4.15.1 writes them for micrOMEGAs 5 only (`..._MOv5.cpp`), and they do not compile with micrOMEGAs 7.1
(`'cutRecoilResult' was not declared`), probably not with 6 either. HEPmate was validated with
micrOMEGAs 5.3.41: use a micrOMEGAs 5 for this step. With 6 or later the step says so before compiling and, if the
build fails, how to add a micrOMEGAs 5; `hepmate get micromegas` says it in the plan of a version 6 or later (the
versions on Zenodo start at 6.0, so a 5.x is added from your own installation or archive).

**New compilers (GCC 14 and later).** CalcHEP, inside micrOMEGAs 5.3.41, is old C code: GCC 14 turns some of its
constructs into errors (incompatible pointer types, e.g. `char* alias[10][10]` used as strings in
`CalcHEP_src/c_source/dynamicME/dynamic_cs.c`, and callbacks `double(double, sVarW*)` passed as
`double(double, void*)` in `kin4.c`), and GCC 15 compiles C23 by default. With Ubuntu 26.04 and GCC 15.2 the core did not build, `CalcHEP_src/bin/s_calchep` was missing and every project failed
with `s_calchep: not found`. When the build of the copy fails (or leaves no `s_calchep`) and the C compiler is GCC 14
or later, `hepmate init --micromegas-src` (and so `hepmate get micromegas`) adds `-std=gnu17 -fpermissive` to
`CFLAGS` in `CalcHEP_src/FlagsForSh` and `FlagsForMake` of the copy and runs `make` again. These flags only turn the
errors back into warnings: the type errors of CalcHEP stay (the original sources are never changed). Tested with
GCC 14.2 on a file with the two constructs above (3 errors without the flags, none with them), not on a full build of
micrOMEGAs. `doctor` reports a copy without `s_calchep` as broken, and the step stops before building a project with
that reason.

## The copy

micrOMEGAs stores its own path when it is compiled, so the copy is recompiled; your installation is only
read. If the copy already exists, `init` *repairs* it: it cleans projects compiled with the original path
(your files stay and are recompiled on use), writes the new path into the text files the core writes once
(`include/microPath.h`, `CalcHEP_src/FlagsForMake`, ...), removes core libraries and executables that still
contain the old path, and runs `make`. It never uses `make clean`: micrOMEGAs' cleaning scripts ask for
confirmation and also delete downloaded packages. `Packages/` is never touched.

## What the step does

- Creates the project `tools/micromegas/<Model>` (`./newProject`), copies the `.mdl` files to `work/models`
  and SARAH's `CalcOmega*.cpp` programs, and puts the spectrum under the name `func1.mdl` reads
  (`SPheno.spc.<Model>`). If the model changes, the compiled processes (`work/so_generated`) are deleted.
- Compiles `make main=CalcOmega_with_DDetection_MOv5.cpp` (or `--driver`) and runs it.
- Prints the dark-matter candidate, Ω h², x_f, the annihilation channels, the SI/SD cross sections with
  nucleons and the event rates in Ge, Xe, Na and I. `output.dat`, `omg.out`, `channels.out`, `summary.json`
  and the spectrum used stay in `results/<Model>/micromegas`.
- `--reference` compares with another micrOMEGAs output (Ω h², x_f, sorted odd-sector masses, σ and events;
  tolerance 2 %).
- A project `<Model>` not created by HEPmate is not touched (with `--force` it is renamed).

## Changes to SARAH's files

HEPmate changes two things in what SARAH writes, in the copies it installs in the project (SARAH's output is not
touched); `summary.json` lists them under `calchep_changes`.

- **Masses of c, b and t.** SARAH's CalcHEP model writes the Yukawa couplings of c, b and t with micrOMEGAs' running
  masses `McEff(Q)`, `MbEff(Q)` and `MtEff(Q)`, but gives the quarks the masses of the spectrum. For the direct
  detection micrOMEGAs sets $Q = 2 M_{\rm DM}$ and divides the amplitude of each quark by the mass of the quark in the model,
  so the c, b and t parts of σ_SI (through the gluons) came out multiplied by $m_q(Q)/m_q$: 0.33, 0.59 and 0.86 at
  $M_{\rm DM} = 1$ TeV, and σ_SI of a Higgs portal about 1.8 times too small. HEPmate gives the three quarks the same
  `McEff(Q)`, `MbEff(Q)`, `MtEff(Q)` as their couplings (new names `McQeff`, `MbQeff`, `MtQeff` in `func1.mdl`), as
  micrOMEGAs' own model `SingletDM` does: the heavy quarks then give the usual $\frac{2}{27} f_{TG}\, m_N/v$. `MtEff`
  is the pole mass for $Q < 2 m_t$, so thresholds do not move; `MbEff` and `McEff` change the kinematics of b and c
  by less than 2 GeV. A model whose couplings do not use these functions (Yukawa couplings read from the spectrum) is
  left as it is. Without the change, the singlet example at M_S = 1 TeV, λ_HS = 0.3 gave 3.9·10⁻⁴⁶ cm² against
  7.1·10⁻⁴⁶ cm² from the tree-level formula (the code of micrOMEGAs 5.3.41 was read: `nucleonAmplitudes` in
  `sources/directDet.c`). With it, micrOMEGAs 5.3.41 gives σ_SI(p) = 7.894·10⁻¹⁰ pb at that point, against
  7.896·10⁻¹⁰ pb from micrOMEGAs' own `SingletDM` (Mdm1 = 1000, laSH = 0.15, its laSH being $\lambda_{HS}/2$); Ω h² goes from
  0.121 to 0.123.
- **Virtual W and Z.** SARAH's `CalcOmega*.cpp` programs set `VZdecay = VWdecay = 0`, so annihilation into one
  virtual W or Z was left out; micrOMEGAs' own programs keep it. It matters below the WW threshold and on the Higgs
  resonance ($M_{\rm DM} \approx m_h/2$, where $h \to W W^*$ is about a fifth of the width): Ω h² came out too large there. HEPmate sets
  both to 1. micrOMEGAs then compiles the 2 → 3 processes it needs the first time, which makes that run slower.
  At M_S = 62 GeV, λ_HS = 10⁻³: Ω h² goes from 1.1·10⁻² to 8.57·10⁻³, with $W W^*$ 20 % and $Z Z^*$ 3 % of the
  annihilation.

The processes compiled for a project without these changes (`work/so_generated`) are deleted at the next run, as for
a changed model.

## Direct-detection limits

The drivers also print σ_SI on xenon (the proton and neutron amplitudes weighted with $Z = 54$ and $A - Z = 77$, $A = 131$)
and the 90 % C.L. limits on it that the installed micrOMEGAs carries as functions of the mass, those of `LZ5T`,
`PandaX4T` and `XENON1T_90` that `include/micromegas.h` declares (HEPmate adds the block to SARAH's driver, after the
direct-detection part; listed in `calchep_changes`). `summary.json` has them under `direct_detection`:

```json
"direct_detection": {"mass": 308.0, "sigma_SI_Xe_cm2": 2.0e-47,
  "limits": [{"name": "LZ5T", "label": "LZ 2022 (first release)", "limit_cm2": 8.4e-47, "ratio": 0.24, "excluded": false}, ...],
  "note": "..."}
```

`ratio` is σ/limit; `excluded` is true when it is above 1 and `null` outside the mass range of a curve (micrOMEGAs
returns NaN there: `XENON1T_90` stops at 1 TeV). The comparison takes the candidate as all the local dark matter
(micrOMEGAs' 0.3 GeV/cm³); for a candidate that is only part of it, the rate scales with its fraction. These are the
limits of micrOMEGAs 5.3.41: its LZ curve is that of LZ's first release (minimum 5.9·10⁻⁴⁸ cm² at 30 GeV), which LZ
later revised to weaker limits, and newer searches are stronger and not included. The example is illustrative
(a made-up σ_SI at 308 GeV).

## Moved copies and X11

A copy that was compiled in one work folder and then moved (for example after renaming the folder) records the path
of its *old* folder, not that of your original installation. `init` finds it in `include/microPath.h` and
`CalcHEP_src/FlagsForSh` and repairs the copy from there as well (`previous` in the report). If micrOMEGAs was
configured without X11 (`LX11` empty in `CalcHEP_src/FlagsForMake`), linking fails with undefined `X...` symbols.
CalcHEP's `getFlags` writes `FlagsForMake` again at every `make`, from the values in `CalcHEP_src/FlagsForSh`, so a
`FlagsForSh` written once without X11 (before `libx11-dev` was installed) keeps `LX11` empty however often
`FlagsForMake` is fixed by hand. When the X11 headers are installed (`Xlib.h` in
`/usr/include/X11` or the usual places of macOS), `init` sets `LX11="-lX11"` and `HX11="-I<that folder>"` in
`FlagsForSh` (and `FlagsForMake`) of the copy before compiling, and says so; the original is not touched. Without
the headers it warns: install `libx11-dev` (`libX11-devel`, XQuartz on macOS) and run `init` again.

`init` also removes the symbolic link `CalcHEP_src/work/bin` of the copy before compiling: CalcHEP's `setPath`
makes it with a plain `ln -s`, which fails when it is there (a copy, or a second `make`), and `make` then ends with
an error although everything was built.

The version that `doctor` reports for the copy is read from the name of the folder it was copied from
(`micromegas_5.3.41`), else from micrOMEGAs' own `history` file, whose last entry in a copy of 5.3.41 is 5.3.36 (no
file of micrOMEGAs states the version). A copy made from the copy of another work folder takes the version that folder records.
