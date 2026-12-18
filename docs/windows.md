# HEPmate on Windows

On Windows HEPmate runs inside **WSL** (Windows Subsystem for Linux): a real Ubuntu that Windows runs next to
itself. The physics programs that HEPmate drives (SPheno, micrOMEGAs, MadGraph, Z'-explorer, HiggsTools) are
compiled with the Linux compilers, so inside WSL everything works as on Linux, with the same programs and the same
numbers. Windows is used for the browser (the app opens in it), the Downloads folder and the Start menu.
(HEPmate can also be installed on Windows itself, without WSL, with `HEPMATE_NATIVE=1`, but then those five programs
cannot be built: not supported.)

HEPmate has been tested on Windows with WSL and Ubuntu, from the installation to the physics programs; the list at
the end of this page says what to look at on a new computer.

## 1. WSL and Ubuntu (once)

Windows 10 (version 2004 or later) or Windows 11; the virtualization of the processor must be on (it usually is).

1. Open PowerShell **as administrator** (right click on the Start button → *Terminal (Admin)*) and run
   `wsl --install`.
2. Restart the computer. Ubuntu opens by itself and asks for a user name and a password for Linux (they can be
   different from those of Windows; Linux asks for this password when you install packages with `sudo`).

On a computer managed by your institution the first step may need the administrators.

## 2. HEPmate

In an ordinary PowerShell (not as administrator), paste the line of the [installation](install.md#the-line-to-paste):

```
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/hepmate-lab/hepmate/main/install.ps1 | iex"
```

`install.ps1` checks that WSL has a Linux distribution (without one it explains the step above and stops), and then
runs the Linux installer inside Ubuntu: uv, HEPmate with its own Python, and the three questions of `hepmate
install`. If you choose the app, it puts **HEPmate** in the Start menu and on the desktop of Windows. While the
repository is private: clone it on Windows and run
`$env:HEPMATE_SOURCE = 'C:\path\to\hepmate'; powershell -ExecutionPolicy ByPass -File C:\path\to\hepmate\install.ps1`
(the folder is passed to Ubuntu as `/mnt/c/path/to/hepmate`). Other options: `HEPMATE_ARGS` (options of
`hepmate install`), `HEPMATE_WSL_DISTRO` (another distribution than the default one).

You can also do everything from Ubuntu: open **Ubuntu** from the Start menu and use the Linux line
(`curl -LsSf .../install.sh | sh`).

## 3. Compilers and Mathematica (in Ubuntu)

Open **Ubuntu** from the Start menu and install the compilers once:

```
sudo apt update
sudo apt install build-essential gfortran libx11-dev cmake
```

Mathematica (for SARAH, Matchete, DsixTools and Sym2Int) must be the **Linux** version, installed inside Ubuntu:
download the Linux installer from your Wolfram account into the Windows Downloads folder and run it from Ubuntu
(`bash /mnt/c/Users/<you>/Downloads/Mathematica_..._LINUX.sh`), then activate it with your licence. Whether your
licence allows this second installation depends on the licence (campus licences usually do). If it does not, tell
us: using the Mathematica of Windows from WSL needs work in HEPmate (planned after version 1.0).

Then the programs, as on Linux: `hepmate get` ([install](install.md)). SARAH and SPheno come from sites that let only
browsers through: the browser of Windows saves them in the Windows Downloads folder, and HEPmate looks there too.

## 4. Using it

- **The app:** open **HEPmate** from the Start menu (or the desktop). A small minimized window (WSL) runs it, and the
  app opens in your Windows browser. Closing that window stops the app.
- **Commands** (`hepmate ...`, Claude Code, Codex): open **Ubuntu** and type them there, as on Linux.
- **Your files:** the work folder is in Ubuntu (by default `~/HEPmate`); Windows shows it in the File Explorer under
  *Linux → Ubuntu → home → <you>*, so you can open the YAML files, the figures and the PDFs with Windows programs.
  A work folder on `C:` (`/mnt/c/...`) also works, but is much slower.
- **Memory:** WSL takes part of the memory of the computer (by default up to half); a long scan with many `--jobs`
  may need more (`.wslconfig`, see Microsoft's documentation of WSL).
- `hepmate doctor` shows a row **WSL** with the distribution and the Windows Downloads folder; a warning there means
  that Windows cannot be reached from WSL (then the app does not open the browser: open the address it prints).

## Checking that everything works

On a new computer, these are the things worth looking at once:

1. `install.ps1` without WSL (or before `wsl --install`): the help, return code 3.
2. `install.ps1` with Ubuntu (from a clone, with `HEPMATE_SOURCE`): HEPmate installed inside Ubuntu; the three
   questions answered in the PowerShell window; choose the app.
3. The **HEPmate** shortcut in the Start menu and on the desktop: it opens the app in the browser; a second click
   shows the running app; closing the WSL window stops it. `hepmate ui --remove-launcher` (in Ubuntu) removes the
   shortcuts.
4. `hepmate doctor` in Ubuntu: the WSL row with the Windows Downloads folder.
5. Compilers and `hepmate get` for SPheno, micrOMEGAs 5.3.41, MadGraph, Z'-explorer and HiggsTools; SARAH and SPheno
   downloaded with the Windows browser and found by `hepmate get` in the Windows Downloads folder.
6. Mathematica for Linux in Ubuntu (does the licence allow it?), then the Scotogenic example with `hepmate all`, and
   its numbers against [validation](validation.md).
7. A short scan with `--jobs 2`, and stopping a job from the app.
