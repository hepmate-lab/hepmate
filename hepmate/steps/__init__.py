"""Tool steps: one module per external program.

Every step wraps one program of the chain and is described by a ``Step`` entry in ``STEPS``.
The command-line dispatcher, ``hepmate doctor`` / ``selftest`` / ``all`` and the documentation
are all driven from this registry, so adding a program means writing its module and one entry here
(see docs/adding_a_step.md).
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Step:
    name: str                    # subcommand and results folder (results/<Model>/<name>)
    tool: str                    # the external program
    summary: str                 # one line, shown in --help
    module: str                  # module inside hepmate.steps with the helpers
    needs: tuple = ()            # steps whose results this one reads
    aliases: tuple = ()          # deprecated subcommand names, kept for one version
    workspace_field: str = ""    # Workspace attribute holding the tool location, if any
    legacy_results: str = ""     # old results folder name, still read if present


STEPS = (
    Step("sarah", "SARAH", "model files for SARAH (and SARAH run: checks, UFO, SPheno/CalcHEP output)",
         "sarah_run", workspace_field="sarah"),
    Step("spheno", "SPheno", "build and run SPheno: spectrum, mixings, flavour observables",
         "spheno", needs=("sarah",), workspace_field="spheno"),
    Step("micromegas", "micrOMEGAs", "dark-matter relic density and direct detection",
         "micromegas", needs=("spheno",), workspace_field="micromegas"),
    Step("madgraph", "MadGraph5_aMC@NLO", "collider cross sections from the SARAH UFO model",
         "madgraph", needs=("sarah",), workspace_field="madgraph"),
    Step("matchete", "Matchete", "one-loop matching onto the SMEFT (Warsaw basis)",
         "matchete", workspace_field="matchete", aliases=("eft",), legacy_results="eft"),
    Step("dsixtools", "DsixTools", "SMEFT running and matching onto the LEFT",
         "dsixtools", needs=("matchete",), workspace_field="dsixtools", aliases=("dsix",),
         legacy_results="dsix"),
    Step("flavio", "flavio", "flavour observables from the SMEFT Wilson coefficients",
         "flavio_step", needs=("matchete",), workspace_field="flavio_python"),
    Step("smelli", "smelli", "global likelihood of the flavour and electroweak data against the SM",
         "smelli_step", needs=("matchete",), workspace_field="flavio_python"),
    Step("higgstools", "HiggsTools", "searches for scalars (HiggsBounds) and Higgs measurements (HiggsSignals)",
         "higgstools", needs=("spheno",), workspace_field="higgstools"),
    Step("zprime", "Z'-explorer", "LHC searches for a Z' (resonances into jj, bb, tt, ll, WW, Zh)",
         "zprime", needs=("spheno",), workspace_field="zprime"),
    Step("sym2int", "Sym2Int", "the operators allowed by the symmetries (with GroupMath), compared with the checks",
         "sym2int", workspace_field="sym2int"),
)

BY_NAME = {s.name: s for s in STEPS}
BY_ALIAS = {a: s for s in STEPS for a in s.aliases}


def get(name):
    """Step by name or deprecated alias, or None."""
    return BY_NAME.get(name) or BY_ALIAS.get(name)
