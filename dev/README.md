# Notes for the developers

This folder is for the people (and agents) who develop HEPmate. It is not part of the documentation: the wheel, the
manual and the assistant use `docs/` only, and `dev/` is not in the source archive either.

- `open-issues.md`: the working diary of the project (decisions, findings, the road to 1.0, the priorities, with
  dates and local paths). It was `docs/open-issues.md` until 10 Dec 2026. The public summary of what is planned is
  `docs/roadmap.md`; keep it in step when an item there is done or a new one is decided.
  It stays out of every archive made from the repository (`export-ignore` in `.gitattributes`), and so out of
  the public repository, which starts at 1.0.0 from such an archive (18 Dec 2026).
- `releasing.md`: the two repositories (private development, public releases), how a release is made
  (`publish.sh`), contributions from outside, and what goes into the next release.
- `publish.sh`: makes the public commit of a release in a clone of the public repository. It pushes nothing: it prints the
  commands for the commit, the checks and the tag, in this order.
- `updating-programs.md`: what to check and update when a physics program has a new version (decision of the user,
  13 Dec 2026).
