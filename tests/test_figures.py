"""Step (4) of the scan/fit/plot redesign: the paper style, the layers of a plane (iso-lines, named points,
other profiles, curves of the user), the corner plot of a profile likelihood and the plots: block of the YAML."""
import json
import random
import re
import warnings

import pytest

from hepmate import figures as fg
from hepmate import i18n
from hepmate import likelihood as lk
from hepmate import load_model
from hepmate import params as pm
from hepmate import profile as pf

import test_profile as tp                       # the fake chain, the toy model and the fixtures of step (2)
from test_profile import ws  # noqa: F401  (fixture)

pytest.importorskip("matplotlib")
from hepmate import plot as pl  # noqa: E402


@pytest.fixture
def cli(ws, tmp_path, monkeypatch):  # noqa: F811
    import hepmate.__main__ as hm
    monkeypatch.setattr(hm, "_workspace", lambda a: ws)
    monkeypatch.setattr(tp.ec, "EFTChain", lambda model, ws_, workdir, **kw: tp.fake_chain(model, ws_, workdir, **kw))
    spec = tmp_path / "m.yaml"
    spec.write_text(tp.SCOTO.read_text(encoding="utf-8") + tp.BLOCKS, encoding="utf-8")
    return hm, spec, ws.root / "results" / "ScotogenicHM"


def ws_root(res):
    return res.parent.parent


def no_missing_glyphs(rec):
    return [str(w.message) for w in rec if "Glyph" in str(w.message) or "missing from" in str(w.message)]


# ------------------------------------------------------------------ helpers
def test_widths_styles_and_text_of_the_paper_style():
    assert pl.width_inches("single") == 3.4 and pl.width_inches("double") == 7.0 and pl.width_inches("5") == 5.0
    assert pl.width_inches(None, "double") == 7.0
    for bad in ("wide", "0.2", "50"):
        with pytest.raises(ValueError):
            pl.width_inches(bad)
    with pytest.raises(ValueError):
        pl.check_style("fancy")
    assert pl._txt("1σ · Δχ²") == "1σ · Δχ²"                              # diagnostic: unchanged
    i18n.set_language("es")
    with pl.drawing("paper"):
        assert i18n.get_language() == "en"                                # a figure for a paper is in English
        assert pl._txt("excluded at more than 3σ") == r"excluded at more than 3$\sigma$"
        assert pl._txt(r"$\Delta\chi^2$ and Δχ²") == r"$\Delta\chi^2$ and $\Delta \chi ^2$"
    assert i18n.get_language() == "es" and pl._state["style"] == "diagnostic"
    assert pl._sigma("2σ") == r"$2\sigma$"


def test_options_written_as_text():
    assert pl.parse_spec("tev;label=TeV point", "name") == {"name": "tev", "label": "TeV point"}
    assert pl.parse_spec("BP;x=1e7;y=2000", "name") == {"name": "BP", "x": "1e7", "y": "2000"}
    with pytest.raises(ValueError):
        pl.parse_spec("tev;label", "name")
    assert pl.parse_iso("flavio:BR(mu->egamma)=1e-14,1e-13") == {"column": "flavio:BR(mu->egamma)",
                                                                  "levels": [1e-14, 1e-13], "label": None}
    assert pl.parse_iso("m(etR)") == {"column": "m(etR)", "levels": None, "label": None}
    assert pl.parse_iso("m(etR)=1000;label=m_eta")["label"] == "m_eta"
    assert pl.parse_iso({"column": "mnu_3", "levels": "auto"})["levels"] is None
    c = pl.parse_curve("lim.csv;label=LZ 2024;shade=above;y_factor=1e36")
    assert c == {"file": "lim.csv", "label": "LZ 2024", "shade": "above", "x_factor": 1.0, "y_factor": 1e36}
    for bad in ("f.csv;shade=left", "f.csv;hue=red", "f.csv;x_factor=big"):
        with pytest.raises(ValueError):
            pl.parse_curve(bad)


def test_read_curve_keeps_the_order_and_the_pieces(tmp_path):
    f = tmp_path / "c.csv"
    f.write_text("# m [GeV], sigma [cm^2]\nmass,limit\n10, 1e-46\n100, 1e-47\n1000, 1e-46\n\n10 5e-46\n100 5e-47\n", encoding="utf-8")
    c = pl.read_curve({"file": "c.csv", "label": "X", "y_factor": 1e36}, tmp_path)
    assert c["x"][:3] == [10.0, 100.0, 1000.0] and c["y"][1] == pytest.approx(1e-11)
    assert c["x"][3] != c["x"][3] and len(c["x"]) == 6                  # nan between the two pieces
    with pytest.raises(ValueError, match="not found|encontrada|no se encuentra|Curve"):
        pl.read_curve("nope.csv", tmp_path)
    (tmp_path / "bad.csv").write_text("1 2\n3 4\nfoo bar\n", encoding="utf-8")
    with pytest.raises(ValueError):
        pl.read_curve("bad.csv", tmp_path)


def test_iso_levels():
    assert pl.iso_levels([2e-15, 1e-14, 3e-12], True) == pytest.approx([1e-14, 1e-13, 1e-12])
    assert pl.iso_levels([1.5, 3.0, 40.0], True) == pytest.approx([2.0, 5.0, 10.0, 20.0])   # < 2 decades: 1, 2, 5
    lv = pl.iso_levels([0.0, 1.0, 0.3], False)
    assert lv and all(0 < v < 1 for v in lv)
    assert pl.iso_levels([1.0, 1.0, 1.0], False) == []


def test_get_value_of_a_named_point():
    model = load_model(str(tp.SCOTO))
    v = pm.read(model, point="tev")
    assert pm.get_value(model, v, "mu_eta2") == pytest.approx(2.5e7)
    assert pm.get_value(model, v, "M_N[1]") == pytest.approx(1000.0) and pm.get_value(model, v, "M_N[3,3]") == 3000.0
    assert pm.get_value(model, v, "lambda5") == pytest.approx(1e-9)
    with pytest.raises(ValueError):
        pm.get_value(model, v, "nonsense")


# ------------------------------------------------------------------ the plane with layers (toy model)
def _toy_profile(tmp_path, sub="p"):
    like = tp.toy_like()
    r = pf.run_profile(tmp_path / sub, {}, tp.PX, tp.PY, 9, 9, [], like, tp.toy_eval, best_evals=0, adapt=1)
    cfg, nodes = pf.load_grid(tmp_path / sub)
    return pf.points(cfg, nodes), r, like


def test_plane_layers_in_the_paper_style(tmp_path):
    pts, r, like = _toy_profile(tmp_path)
    assert set(pts["obs"]) >= {"a", "b", "c", "MINPAR.1"} and len(pts["obs"]["a"]) == len(pts["x"])
    other = dict(pts, chi2=[c + 0.8 * (x - 1.2) for c, x in zip(pts["chi2"], pts["x"])])
    (tmp_path / "lim.txt").write_text("0.8 0.9\n1.6 0.3\n", encoding="utf-8")
    curve = pl.read_curve("lim.txt;label=a limit;shade=above", tmp_path)
    report = {}
    with warnings.catch_warnings(record=True) as rec:
        warnings.simplefilter("always")
        out, drawn = pl.make_plane_plot(
            pts, tmp_path / "plane.pdf", like.data, best=(1.2, 0.6, 0.0), chi2_ref=r["reference_chi2"],
            style="paper", width="single",
            iso=[{"column": "a", "levels": None, "values": pts["obs"]["a"], "label": None},
                 {"column": "c", "levels": [55.0], "values": pts["obs"]["c"], "label": "c"}],
            marks=[{"name": "BP1", "x": 1.0, "y": 0.5}, {"name": "far", "x": 5.0, "y": 0.5}],
            overlays=[{"label": "another likelihood", "pts": other, "chi2_ref": None}], curves=[curve], report=report)
    assert out.read_bytes()[:4] == b"%PDF" and not no_missing_glyphs(rec)
    assert [i["drawn"] for i in report["iso"]] == [True, False] and report["iso"][0]["levels"]
    assert [m["inside"] for m in report["marks"]] == [True, False]
    assert report["overlays"][0]["levels_drawn"] >= 1
    png, _ = pl.make_plane_plot(pts, tmp_path / "lines.png", like.data, chi2_ref=r["reference_chi2"], fill=False,
                                label="toy", legend="inside", style="paper", width=5)
    assert png.read_bytes()[:4] == b"\x89PNG"


# ------------------------------------------------------------------ the corner plot (toy model, three parameters)
def _toy_rows(n=900, seed=3):
    rnd = random.Random(seed)
    rows = []
    for _ in range(n):
        v = {"MINPAR.1": rnd.uniform(0.8, 1.6), "MINPAR.2": rnd.uniform(0.2, 1.0), "MINPAR.3": rnd.uniform(0.0, 1.0)}
        rows.append({"status": "ok", **v, **tp.toy(v)})
    rows.append({"status": "no_spectrum", "MINPAR.1": 1.55, "MINPAR.2": 0.95, "MINPAR.3": 0.95})
    return rows


PARAMS = [{"name": "MINPAR.1", "lo": 0.8, "hi": 1.6, "log": False},
          {"name": "MINPAR.2", "lo": 0.2, "hi": 1.0, "log": False},
          {"name": "MINPAR.3", "lo": 0.0, "hi": 1.0, "log": False}]


def test_corner_grid_profiles_the_toy_model():
    like = tp.toy_like()
    g = pf.corner_grid(_toy_rows(), like, PARAMS, bins=8)
    assert g["points"] == 901 and g["points_chi2"] == 900 and g["outside"] == 0
    assert g["best"]["MINPAR.1"] == pytest.approx(1.2, abs=0.1) and g["ref"] == g["best_chi2"]
    assert not g["allowed_region_only"]
    one = g["one"]["MINPAR.1"]
    k = min(range(8), key=lambda i: one["dchi2"][i])
    assert abs(0.85 + 0.1 * k - 1.2) <= 0.1 and min(one["dchi2"]) == 0.0      # 1.2 is a bin edge
    two = g["two"]["1,0"]
    assert len(two["state"]) == 8 and two["state"][7][7] in (1, 2)      # the failed point lands there
    assert all(s in (0, 1, 2) for col in two["state"] for s in col)
    # every 1D value is the lowest of the 2D cells of that column (the same points, profiled further)
    for a in range(8):
        col = [d for d in two["dchi2"][a] if d == d]
        assert not col or one["dchi2"][a] == pytest.approx(min(col))
    with pytest.raises(ValueError):
        pf.corner_grid(_toy_rows(), like, PARAMS[:1] * 2)
    with pytest.raises(ValueError):
        pf.corner_grid([], like, PARAMS)


def test_corner_plot_files(tmp_path):
    like = tp.toy_like()
    g = pf.corner_grid(_toy_rows(400), like, PARAMS, bins=6)
    report = {}
    with warnings.catch_warnings(record=True) as rec:
        warnings.simplefilter("always")
        out = pl.make_corner(g, tmp_path / "c.pdf", style="paper", report=report)
    assert out.read_bytes()[:4] == b"%PDF" and not no_missing_glyphs(rec)
    assert report["bands"] and report["empty_bins"] in (True, False)
    assert pl.make_corner(g, tmp_path / "c.png", title="toy").read_bytes()[:4] == b"\x89PNG"
    with pytest.raises(ValueError):
        pl.make_corner(dict(g, params=g["params"][:1]), tmp_path / "x.png")


# ------------------------------------------------------------------ the commands (fake SPheno, Matchete, smelli)
FIGURES = """
plots:
  defaults: {formats: [pdf, png]}
  plane_p1:
    from: p1
    iso: ["flavio:BR(mu->egamma)", {column: "m(etR)", levels: [1000, 3000], label: "m_eta"}]
    mark: [tev, {name: BP, x: 3.0e+6, y: 2000}]
    overlay: [{from: p2, label: "lfv only"}]
    curves: [{file: lim.csv, label: a limit}]
    export: true
  corner_s1_f1:
    from: [s1, f1]
    bins: 6
    formats: png
  scatter_s1:
    from: s1
    x: mu_eta2
    y: flavio:BR(mu->egamma)
    color: chi2
    logx: true
    logy: true
    style: diagnostic
  missing:
    from: p9
"""


@pytest.mark.posix_shell
def test_plot_options_and_figures_end_to_end(cli, capsys, tmp_path):
    hm, spec, res = cli
    (tmp_path / "lim.csv").write_text("4e5 4000\n2.5e7 600\n", encoding="utf-8")
    assert hm.main(["profile", str(spec), "--label", "p1", "--point", "tev", "--grid", "5", "--adapt", "0",
                    "--no-plot"]) == 0
    assert hm.main(["profile", str(spec), "--label", "p2", "--point", "tev", "--grid", "4", "--adapt", "0",
                    "--no-plot", "--include", "lfv"]) == 0
    capsys.readouterr()
    rc = hm.main(["plot", str(spec), "p1", "--style", "paper", "--iso", "flavio:BR(mu->egamma)", "--mark", "tev",
                  "--overlay", "p2;label=lfv only", "--curve", f"{tmp_path / 'lim.csv'};label=lim", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert rc == 0 and out["style"] == "paper" and out["files"][0].endswith("plane_paper.pdf")
    assert out["iso"][0]["column"] == "flavio:BR(mu->egamma)" and out["marks"][0]["inside"]
    assert [s["label"] for s in out["sources"]] == ["p1", "p2"] and out["sources"][0]["sha256"]
    assert out["curves"][0].endswith("lim.csv")
    assert hm.main(["plot", str(spec), "p1", "--iso", "nonexistent"]) == 2
    assert hm.main(["plot", str(spec), "p1", "--mark", "nonexistent"]) == 2
    assert hm.main(["plot", str(spec), "p1", "--overlay", "p1", "--no-fill", "--nodes"]) == 0
    assert hm.main(["plot", str(spec), "p1", "--style", "paper", "--width", "huge"]) == 2
    # a scan and a fit of the same plane: a corner plot from both
    assert hm.main(["scan", str(spec), "--param", "mu_eta2=4e5:2.5e7:log", "--param", "M_N[1]=500:5000:log",
                    "--point", "tev", "--points", "30", "--method", "lhs", "--stages", "spheno,smelli",
                    "--label", "s1", "--include", "lfv"]) == 0
    assert hm.main(["fit", str(spec), "--param", "mu_eta2=1.2e6:2.5e7:log", "--param", "M_N[1]=1100:5000:log",
                    "--point", "tev", "--max-evals", "20", "--label", "f1", "--include", "lfv"]) == 0
    capsys.readouterr()
    rc = hm.main(["plot", str(spec), "s1,f1", "--corner", "--bins", "5", "--json"])
    cap = capsys.readouterr()
    out = json.loads(cap.out)
    assert rc == 0 and out["kind"] == "corner" and out["params"] == ["mu_eta2", "M_N[1]"]
    assert out["points"] == 50 and out["likelihood"] == "smelli" and out["allowed_region_only"]
    assert out["best"] is not None and len(out["sources"]) == 2 and "coarse sampling" in cap.err + cap.out \
        or "muestreo" in cap.err + cap.out
    assert hm.main(["plot", str(spec), "s1,f1", "--x", "mu_eta2", "--y", "chi2"]) == 2     # several labels
    assert hm.main(["plot", str(spec), "s1", "--corner", "--params", "mu_eta2"]) == 2       # one parameter
    assert hm.main(["plot", str(spec), "s1", "--iso", "m(etR)", "--x", "mu_eta2", "--y", "chi2"]) == 2
    # the plots: block
    spec.write_text(spec.read_text(encoding="utf-8") + FIGURES, encoding="utf-8")
    capsys.readouterr()
    rc = hm.main(["plot", str(spec), "--figures", "--json"])
    cap = capsys.readouterr()
    out = json.loads(cap.out)
    figdir = res / "figures"
    assert rc == 1 and [f["figure"] for f in out["failed"]] == ["missing"]
    assert set(out["figures"]) == {"plane_p1", "corner_s1_f1", "scatter_s1"}
    assert (figdir / "plane_p1.pdf").read_bytes()[:4] == b"%PDF" and (figdir / "plane_p1.png").is_file()
    assert (figdir / "corner_s1_f1.png").is_file() and not (figdir / "corner_s1_f1.pdf").exists()
    man = json.loads((figdir / "figures.json").read_text(encoding="utf-8"))
    e = man["figures"]["plane_p1"]
    assert e["command"].startswith("hepmate plot p1 --contours") and "--overlay" in e["command"]
    assert [s["label"] for s in e["sources"]] == ["p1", "p2"] and all(s["sha256"] for s in e["sources"])
    assert e["kind"] == "plane" and e["options"]["style"] == "paper"
    ex = ws_root(res) / "exchange"
    assert {p.split("/")[-1] for p in e["export"]} >= {"plane_p1.npz", "plane_p1.json", "plane_p1.py"}
    assert (ex / "plane_p1.py").is_file()
    prm = json.loads((ex / "plane_p1.json").read_text(encoding="utf-8"))["provenance"]["parameters"]
    assert prm["point"] == "tev" and prm["on_axes"] == ["mu_eta2", "M_N[1]"]           # the values of the run's point
    assert prm["fixed"]["lambda5"] == pytest.approx(1e-9) and prm["fixed"]["M_N"][1][1] == pytest.approx(2000.0)
    assert man["figures"]["corner_s1_f1"]["kind"] == "corner"
    assert man["figures"]["scatter_s1"]["kind"] == "scatter"
    assert "p9" in cap.err + cap.out
    assert hm.main(["plot", str(spec), "--figures", "scatter_s1"]) == 0
    # drawn again: the script the agent may have annotated is kept, and the data are written anew
    (ex / "plane_p1.py").write_text((ex / "plane_p1.py").read_text(encoding="utf-8") + "# mine\n", encoding="utf-8")
    capsys.readouterr()
    assert hm.main(["plot", str(spec), "--figures", "plane_p1", "--json"]) == 0
    e = json.loads(capsys.readouterr().out)["figures"]["plane_p1"]
    assert e["export_kept"][0].endswith("plane_p1.py") and "# mine" in (ex / "plane_p1.py").read_text(encoding="utf-8")
    assert hm.main(["plot", str(spec), "--figures", "nope"]) == 2
    assert hm.main(["plot", str(spec), "p1", "--figures"]) == 2
    spec.write_text(spec.read_text(encoding="utf-8").replace("    bins: 6\n", "    bins: 6\n    hue: red\n"), encoding="utf-8")
    assert hm.main(["plot", str(spec), "--figures"]) == 2                    # unknown key: nothing drawn


def test_figures_block_to_command():
    figs = {"a": {**fg.DEFAULTS, "from": "p1", "iso": ["x=1,2"], "edges": False, "fill": False, "width": "double"},
            "b": {**fg.DEFAULTS, "from": ["s1", "f1"], "params": ["x", "y"]},
            "c": {**fg.DEFAULTS, "from": "s1", "hist": "omega_h2", "logx": True},
            "d": {**fg.DEFAULTS, "from": "s1", "x": "u", "y": "v", "kind": "plane"}}
    assert fg.kind_of(figs["a"]) == "plane" and fg.kind_of(figs["b"]) == "corner"
    assert fg.kind_of(figs["c"]) == "hist" and fg.kind_of(figs["d"]) == "plane"
    a = fg.argv_of("m.yaml", figs["a"])
    assert a[:3] == ["m.yaml", "p1", "--contours"] and "--no-edges" in a and "--no-fill" in a
    assert a[a.index("--iso") + 1] == "x=1,2" and a[a.index("--style") + 1] == "paper"
    assert fg.argv_of("m.yaml", figs["b"])[:5] == ["m.yaml", "s1,f1", "--corner", "--params", "x,y"]
    assert fg.argv_of("m.yaml", {"from": "p1", "mark": [{"name": "BP", "x": 1, "y": 2}]})[-1] == "BP;x=1;y=2"
    with pytest.raises(ValueError):
        fg.argv_of("m.yaml", {"from": ["s1", "f1"], "kind": "plane"})
    with pytest.raises(ValueError):
        fg.argv_of("m.yaml", {"iso": ["x"]})
    with pytest.raises(ValueError):
        fg.formats_of({"formats": ["jpg"]})
    with pytest.raises(ValueError):
        fg.argv_of("m.yaml", {"from": "p1", "curves": [{"file": "a.csv", "label": "x;y"}]})


@pytest.mark.posix_shell
def test_light_clean_keeps_the_figures(ws):  # noqa: F811
    from hepmate import clean as cl
    r = ws.root / "results" / "ScotogenicHM"
    for d in ("figures", "profile", "spheno"):
        (r / d).mkdir(parents=True)
    light = {t.path.name for t in cl.targets(ws, ["ScotogenicHM"])}
    assert "figures" not in light and "spheno" in light
    assert any(t.path == r for t in cl.targets(ws, ["ScotogenicHM"], full=True))


def test_fill_and_smooth_keys():
    """fill and smooth of a figure: true and false are options; absent, the style decides."""
    from hepmate import figures as fg
    a = fg.argv_of("m.yaml", {"from": "p1", "fill": True, "smooth": False})
    assert "--fill" in a and "--no-smooth" in a
    a = fg.argv_of("m.yaml", {"from": "p1", "fill": False})
    assert "--no-fill" in a and "--smooth" not in a and "--no-smooth" not in a
    assert "--fill" not in fg.argv_of("m.yaml", {"from": "p1"})


def test_export_key(ws):  # noqa: F811
    """export: true -> exchange/<name>, a text -> exchange/<text>; only for a plane."""
    from hepmate import figures as fg
    import pytest
    assert fg.export_of(ws, "f1", {"from": "p1"}) is None
    assert fg.export_of(ws, "f1", {"from": "p1", "export": True}) == ws.exchange_dir / "f1"
    assert fg.export_of(ws, "f1", {"from": "p1", "export": "paper/fig2"}) == ws.exchange_dir / "paper/fig2"
    with pytest.raises(ValueError, match="export"):
        fg.export_of(ws, "f1", {"from": "s1", "x": "a", "y": "b", "export": True})
    with pytest.raises(ValueError, match="export"):
        fg.export_of(ws, "f1", {"from": "p1", "export": "../x y"})


# ------------------------------------------------------------------ characters of the labels and shading of a curve
def _outside_math(s):
    """The part of a label outside $...$ (an escaped dollar is a character)."""
    return "".join(re.split(r"(?<!\\)\$(?:\\.|[^$\\])+\$", s))


def _texts(fig):
    from matplotlib.text import Text
    return [x.get_text() for x in fig.findobj(Text) if x.get_text()]


@pytest.mark.parametrize("text, paper, usetex", [
    ("x < 3 (90% CL)", "x $<$ 3 (90% CL)", r"x $<$ 3 (90\% CL)"),
    ("a_b > {c|d}", r"a$\_$b $>$ $\{$c$|$d$\}$", r"a$\_$b $>$ $\{$c$|$d$\}$"),
    ("P->A, <= 1, >= 2, ~3", r"P$\to$A, $\leq$ 1, $\geq$ 2, $\sim$3", r"P$\to$A, $\leq$ 1, $\geq$ 2, $\sim$3"),
    ('"$x$ < 1" & #2', "``$x$ $<$ 1'' & #2", r"``$x$ $<$ 1'' \& \#2"),          # a pair of quotes; math stays as it is
    ('5" and $x_1<2$', '5" and $x_1<2$', '5" and $x_1<2$'),
    ("5 $ < 3", r"5 \$ $<$ 3", r"5 \$ $<$ 3"),                                      # a dollar without its pair
    ("a\\b", r"a$\backslash$b", "a\\b"),
    (r"\textbf{LZ} 90% < 2σ", r"$\backslash$textbf$\{$LZ$\}$ 90% $<$ 2$\sigma$", r"\textbf{LZ} 90\% $<$ 2$\sigma$")])
def test_characters_that_the_paper_font_prints_as_others(text, paper, usetex):
    """27 Dec 2026 (the user): cmr10 printed "<" as an inverted exclamation mark and ">" as an inverted question mark in
    the legend; LaTeX (--usetex) does the same and takes "%" as the start of a comment."""
    assert pl._txt(text) == text                                              # diagnostic: DejaVu has them all
    with pl.drawing("paper"):
        assert pl._txt(text) == paper and pl._txt(paper) == paper             # a text is not changed twice
    for style in pl.STYLES:
        with pl.drawing(style):                                               # the strings only: no LaTeX needed
            pl._state["usetex"] = True
            try:
                assert pl._txt(text) == usetex
            finally:
                pl._state["usetex"] = False


def test_value_of_a_limit_in_the_legend():
    d = lk.parse_data([{"observable": "BR(mu->egamma)", "upper": 1.5e-13, "cl": 0.90},
                       {"observable": "x", "lower": 0.12}])
    assert pl.datum_legend(d[0]).endswith(r" < $1.5\times 10^{-13}$ (90% CL)")
    assert pl.datum_legend(d[1]).startswith("x > 0.12")


def _plane_with_a_shaded_curve(tmp_path, **kw):
    pts, r, like = _toy_profile(tmp_path)
    like.data += lk.parse_data([{"observable": "a", "upper": 1.0, "cl": 0.9}])
    pts["raw"] = list(pts["raw"]) + [[x - 1.2 for x in pts["x"]]]
    (tmp_path / "lim.txt").write_text("0.8 0.9\n1.6 0.3\n", encoding="utf-8")
    curve = pl.read_curve("lim.txt;label=lim_1 > {x|y};shade=above", tmp_path)
    return pl.make_plane_plot(pts, tmp_path / "p.png", like.data, best=(1.2, 0.6, 0.0), chi2_ref=r["reference_chi2"],
                              curves=[curve], report={}, labels={"MINPAR.1": "x_1 < 2"}, **kw)


def _check_shading(ax):
    """The shading of the curve is over the regions and under every contour."""
    from matplotlib.colors import to_hex
    hues = {c.lower() for c in pl.REGION_FILL + [pl.REGION_TINT]}
    colls = list(ax.collections)
    shade = [c for c in colls if c.get_alpha() == pl.SHADE_ALPHA]
    regions = [c for c in colls if any(to_hex(f) in hues for f in c.get_facecolor())]
    lines = [c for c in colls if c not in shade and c not in regions]
    assert len(shade) == 1 and regions and lines
    assert max(c.get_zorder() for c in regions) < shade[0].get_zorder() < min(c.get_zorder() for c in lines)
    assert shade[0].get_zorder() < min(x.get_zorder() for x in ax.lines)


@pytest.mark.parametrize("fill", [True, False])
def test_shading_over_the_regions_and_labels_of_a_paper_plane(tmp_path, monkeypatch, fill):
    """27 Dec 2026 (the user): the shading of --curve was under the opaque regions, so it did not show there. The same in
    the exported script, whose legend is the one of the figure."""
    import runpy
    figs = []
    monkeypatch.setattr(pl, "_save", lambda fig, out: figs.append((fig.axes[0], _texts(fig))))
    _plane_with_a_shaded_curve(tmp_path, style="paper", fill=fill, export=tmp_path / "fig")
    ax, texts = figs[0]
    _check_shading(ax)
    assert any("(90% CL)" in x and "$<$" in x for x in texts) and any("lim" in x for x in texts)
    assert not [x for x in texts if set(_outside_math(x)) & set("<>|_{}")]
    monkeypatch.setattr("sys.argv", ["fig.py"])
    import matplotlib
    with matplotlib.rc_context():                                             # the script applies hepmate.mplstyle
        got = runpy.run_path(str(tmp_path / "fig.py"))
    _check_shading(got["ax"])
    texts = _texts(got["fig"])
    assert any("(90% CL)" in x and "$<$" in x for x in texts)
    assert not [x for x in texts if set(_outside_math(x)) & set("<>|_{}")]


def test_shading_of_other_planes_and_of_scatter_plots(tmp_path, monkeypatch):
    """The triangles of the diagnostic style too; on a scatter plot the shading stays under the points, whose color is a
    value to be read."""
    axes = []
    monkeypatch.setattr(pl, "_save", lambda fig, out: axes.append(fig.axes[0]))
    _plane_with_a_shaded_curve(tmp_path, style="diagnostic")
    _check_shading(axes[0])
    curve = pl.read_curve("lim.txt;shade=above", tmp_path)
    rows = [{"status": "ok", "x": 0.8 + 0.1 * k, "y": 0.1 * k, "c": k} for k in range(9)]
    pl.make_plot(rows, tmp_path / "s.png", x="x", y="y", color="c", curves=[curve], style="paper")
    points, shade = axes[1].collections
    assert shade.get_alpha() == pl.SHADE_ALPHA and shade.get_zorder() < points.get_zorder()


def test_exported_plane_keeps_the_ticks_at_the_ends_of_the_axes(tmp_path):
    """27 Dec 2026: the nodes at the ends come from the unit square with a rounding error, which left the ticks at 10^6 and
    10^8 out of STEM.json."""
    import numpy as np
    pts = tp._toy_plane()
    for key, lo, hi in (("x", 1e6, 1e8), ("y", 1000.0, 10000.0)):
        v = np.array(pts[key])
        v[v == v.min()], v[v == v.max()] = np.nextafter(lo, hi), np.nextafter(hi, lo)     # just inside the ends
        pts[key] = list(v)
    pl.make_plane_plot(pts, tmp_path / "p.png", style="paper", report={}, export=tmp_path / "fig")
    ax = json.loads((tmp_path / "fig.json").read_text(encoding="utf-8"))["axes"]
    assert ax["xticklabels"][0] == "$10^{6}$" and ax["xticklabels"][-1] == "$10^{8}$"
    assert ax["yticklabels"][-1] == "10000" and len(ax["xticks"]) == len(ax["xticklabels"])
    assert pl._ticks_inside([1.0, 1.99, 2.0, 2.01], [1.0 + 1e-15, 2.0 - 1e-15], False) == [1.0, 1.99, 2.0]
