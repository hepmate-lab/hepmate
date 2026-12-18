import os

import pytest

from hepmate import i18n


@pytest.fixture(autouse=True)
def _spanish_ui(monkeypatch):
    """Most tests were written against the Spanish messages; run them in Spanish (test_i18n covers the rest)."""
    monkeypatch.setenv("HEPMATE_LANG", "es")
    i18n.set_language("es")
    yield
    i18n.set_language("en")


@pytest.fixture(autouse=True)
def _no_detection(monkeypatch):
    """The first-run guide of hepmate ui looks for installations under the home folder: not the real one in tests."""
    monkeypatch.setenv("HEPMATE_NO_DETECT", "1")


@pytest.fixture(autouse=True, scope="session")
def _spheno_path_limit(tmp_path_factory):
    """SPheno keeps 120 characters of a file name, so HEPmate passes longer paths as short names in SPheno's folder
    (steps/spheno.py). The tests expect the files where a short path leaves them; on macOS the temporary folder alone
    is about 85 characters (/private/var/folders/...), so the limit is moved by what that folder adds to Linux's
    (/tmp/pytest-of-<user>/pytest-<n>, about 30), also for the commands the tests run."""
    from hepmate.steps import spheno
    base = len(str(tmp_path_factory.getbasetemp().resolve()))
    old = os.environ.get("HEPMATE_SPHENO_PATH_MAX")
    os.environ["HEPMATE_SPHENO_PATH_MAX"] = str(max(spheno.SPHENO_PATH_MAX, spheno.SPHENO_PATH_MAX - 31 + base))
    yield
    if old is None:
        os.environ.pop("HEPMATE_SPHENO_PATH_MAX", None)
    else:
        os.environ["HEPMATE_SPHENO_PATH_MAX"] = old


def pytest_collection_modifyitems(config, items):
    """Tests marked posix_shell write fake programs as sh scripts (SPheno, wolframscript, make, ...): skipped on Windows."""
    if os.name != "nt":
        return
    skip = pytest.mark.skip(reason="needs a POSIX shell: its fake programs are sh scripts")
    for item in items:
        if "posix_shell" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def _yaml_loaders_unchanged():
    """Importing wilson (or flavio) in the test process registers an OrderedDict constructor in PyYAML's safe loader
    for the whole process, and yaml.safe_dump then refuses what yaml.safe_load gives. Only tests that import them see
    it, and only where they are installed (9 Dec 2026): restore the loaders after every test."""
    import yaml
    saved = {cls: (dict(cls.yaml_constructors), dict(getattr(cls, "yaml_multi_constructors", {})))
             for cls in (yaml.SafeLoader, yaml.FullLoader, yaml.Loader)}
    yield
    for cls, (cons, multi) in saved.items():
        cls.yaml_constructors = cons
        cls.yaml_multi_constructors = multi
