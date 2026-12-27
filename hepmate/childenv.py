"""Environment of the ``python -m hepmate`` processes that HEPmate starts (the stages of ``all``, the commands of the app).

They need the folder of this package on PYTHONPATH, because a checkout is not installed. For an installed HEPmate that
folder is its site-packages: a program with a Python of its own (HiggsTools, flavio, smelli, MadGraph) that inherited it
would import numpy or pandas from there, built for another version of Python, and stop with an ImportError. So the child
puts back the PYTHONPATH of the user as soon as it starts, before it runs any program."""
import os

USER_PATH = "HEPMATE_USER_PYTHONPATH"                       # the PYTHONPATH of the user, for the child ("" if there is none)


def child_env(parent):
    """A copy of the environment in which ``python -m hepmate`` finds the package in the folder ``parent``."""
    env = dict(os.environ)
    own = env.get("PYTHONPATH", "")
    env[USER_PATH] = own
    env["PYTHONPATH"] = os.pathsep.join([str(parent)] + ([own] if own else []))
    return env


def restore_user_path():
    """In a process started with ``child_env``: the PYTHONPATH of the user again (this process has read it already)."""
    own = os.environ.pop(USER_PATH, None)
    if own:
        os.environ["PYTHONPATH"] = own
    elif own is not None:
        os.environ.pop("PYTHONPATH", None)
