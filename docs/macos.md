# HEPmate on macOS

HEPmate runs on macOS as on Linux: the same installer (`install.sh`), the same commands and the same programs. Apple
computers with Apple silicon (M1 and later) and with Intel are both meant to work.

HEPmate has been tested on a Mac, from the installation to Mathematica and the physics programs, and the installation
itself (`install.sh`, the app's launcher `HEPmate.app`) is also checked automatically on macOS. The list at the end of
this page says what to look at on a new computer.

## 1. HEPmate

Open the Terminal (Applications → Utilities → Terminal) and paste the line of the
[installation](install.md#the-line-to-paste):

```
curl -LsSf https://raw.githubusercontent.com/hepmate-lab/hepmate/main/install.sh | sh
```

It installs uv in your home folder, HEPmate with its own Python, and asks the three questions of
`hepmate install`. Nothing needs administrator rights. The command `hepmate` is in `~/.local/bin`; uv adds that
folder to `~/.zshrc` (zsh is the shell of macOS), so it works in terminals opened afterwards.

If you choose the app, the installer writes **`~/Applications/HEPmate.app`** (the folder Applications of your home
folder, not the one of the system): open it with Launchpad or Spotlight, or drag it to the Dock. It starts
`hepmate ui` for your work folder and the app opens in your web browser. The bundle is made on your computer, so
Gatekeeper does not stop it. An application opened from the Finder or the Dock does not get the PATH of the
Terminal, so the launcher adds the usual places of the programs HEPmate runs: `~/.local/bin`, Homebrew
(`/opt/homebrew/bin` on Apple silicon, `/usr/local/bin` on Intel), XQuartz (`/opt/X11/bin`) and MacTeX
(`/Library/TeX/texbin`).

If you did not choose the app, the installation ends with a ⚠ line that gives the command that adds it later,
keeping what you chose (for example `hepmate install --for ui,claude --folder ~/HEPmate --yes`).

## 2. Mathematica

SARAH, Matchete, DsixTools and Sym2Int run in Mathematica through `wolframscript`. On macOS `wolframscript` is inside
the application, not on the PATH:

```
/Applications/Mathematica.app/Contents/MacOS/wolframscript
/Applications/Wolfram.app/Contents/MacOS/wolframscript        (Mathematica 14.1 and later)
```

A new work folder takes the first one it finds (`workspace.yaml`, `wolframscript:`); `hepmate doctor` says where it
is when the work folder names one that does not exist, with the command that sets it:
`hepmate init <folder> --wolframscript <path>`. Mathematica packages you already have are often in
`~/Library/Wolfram/Applications` or `~/Library/Mathematica/Applications`; the first-run guide of the app looks there.

## 3. Compilers and the programs that are built

SPheno, micrOMEGAs, MadGraph's Fortran code, HiggsTools and Z'-explorer are compiled on your computer. They need:

- the command-line tools of Xcode (C and C++ compilers, `make`): `xcode-select --install`;
- `gfortran`: `brew install gcc` with [Homebrew](https://brew.sh) (HEPmate does not install Homebrew);
- CMake for HiggsTools: `brew install cmake`;
- the X11 headers for CalcHEP inside micrOMEGAs: [XQuartz](https://www.xquartz.org).

`hepmate get` checks these before it downloads a program and gives the command for what is missing. Downloaded
programs go to `~/Library/Application Support/hepmate/programs/`. macOS asks once whether the Terminal (or Python)
may read the Downloads folder, where the browser leaves the archives of hepforge.

## 4. Checking that everything works

On a new computer, these are the things worth looking at once. If something fails, note the macOS version, the
processor (Apple silicon or Intel) and Mathematica's version when you report it.

1. The line of section 1: the three questions, then `hepmate --version` in a new terminal.
2. With the app: `~/Applications/HEPmate.app` opens from Launchpad, shows its icon, and the app opens in the browser;
   closing the browser tab and quitting the app from the Dock.
3. Without the app (choose only Claude Code): the last line is the ⚠ about the app; its command adds the app.
4. `hepmate doctor`: Mathematica found inside the application; the compilers.
5. `hepmate get sarah` and `hepmate get spheno` (through the browser for hepforge), then the Scotogenic example:
   `hepmate all models/scotogenic.yaml` and its numbers against [validation](validation.md).
6. micrOMEGAs 5.3.41 with XQuartz, and MadGraph.
7. Matchete and DsixTools: `hepmate flavio` on the Scotogenic example.
8. `hepmate update` from the app's folder of programs, and `hepmate uninstall`.
