"""hepmate: deterministic checks for BSM models."""
__version__ = "1.0.0"
from .spec import load_model
from .checks import run_all
from .report import render_markdown

__all__ = ["load_model", "run_all", "render_markdown"]
