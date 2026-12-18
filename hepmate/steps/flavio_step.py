"""flavio step: reference values from the other steps (SPheno at the same point, DsixTools)."""
import json
import re
from pathlib import Path


def spheno_lfv(spc):
    """{observable without spaces: value} from the FlavorKitLFV block of an SPheno spectrum."""
    out, inside = {}, False
    for ln in Path(spc).read_text(encoding="utf-8", errors="replace").splitlines():
        if ln.upper().startswith("BLOCK"):
            inside = ln.split()[1].upper() == "FLAVORKITLFV"
            continue
        if inside:
            m = re.match(r"\s*\d+\s+(\S+)\s*#\s*(BR\(.*\)|CR\(.*\))", ln)
            if m:
                out[m.group(2).replace(" ", "")] = float(m.group(1).replace("D", "E"))
    return out


def references(ws, name, point=None, eft_point=None):
    """Reference columns for the comparison: SPheno and DsixTools at the same point.

    Without ``point`` (a single run) they are those of the EFT chain: ``spheno_matchete`` and ``dsixtools``.
    With ``point`` (one of ``--points``) only results of that very point are used: SPheno of ``spheno``
    (base) or ``spheno_<point>`` (and ``spheno_matchete`` if ``point`` is the point of the EFT chain,
    ``eft_point``), and DsixTools only if it was run at that point."""
    names, values = [], {}
    if ws is None:
        return {"names": names, "values": values}
    if point is None:
        dirs = ["spheno_matchete"]
    else:
        dirs = ["spheno" if point == "base" else f"spheno_{point}"]
        if eft_point is not None and point == eft_point and point != "base":
            dirs.append("spheno_matchete")
    for d in dirs:
        spc = ws.results(name, d) / f"SPheno.spc.{name}"
        if spc.is_file():
            v = spheno_lfv(spc)
            if v:
                names.append("SPheno")
                values["SPheno"] = v
                break
    ds = ws.results(name, "dsixtools") / "summary.json"
    if ds.is_file():
        d = json.loads(ds.read_text(encoding="utf-8"))
        if d.get("br_mu_e_gamma") and (point is None or d.get("point_name") == point):
            names.append("DsixTools")
            values["DsixTools"] = {"BR(mu->egamma)": d["br_mu_e_gamma"]}
    return {"names": names, "values": values}
