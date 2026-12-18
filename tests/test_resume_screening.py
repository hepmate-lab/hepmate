"""--resume of a run that chose the smelli sectors by screening."""
import pytest
import json

from test_profile import cli, ws  # noqa: F401  (fixtures)


@pytest.mark.posix_shell
def test_resume_with_smelli_screening_is_the_same_configuration(cli, capsys):
    """The time of the screening is a result, not part of the configuration: a run that reuses the saved screening
    (--resume) must still find its own folder (it used to say 'another configuration')."""
    hm, spec, res = cli
    args = ["scan", str(spec), "--param", "mu_eta2=4e5:2.5e7:log", "--param", "M_N[1]=500:5000:log", "--point", "tev",
            "--points", "10", "--method", "lhs", "--stages", "spheno,smelli", "--json", "--label", "r"]
    assert hm.main(args) == 0
    capsys.readouterr()
    assert hm.main(args + ["--resume"]) == 0
    assert json.loads(capsys.readouterr().out)["done"] == 10
    pargs = ["profile", str(spec), "--point", "tev", "--grid", "3", "--adapt", "0", "--no-plot", "--json", "--label", "pr"]
    assert hm.main(pargs) == 0
    capsys.readouterr()
    assert hm.main(pargs + ["--resume"]) == 0

