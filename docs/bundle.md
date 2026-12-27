# Bundle: a text snapshot of the repository

Two small scripts keep a faithful, compact snapshot of the whole repository in **one UTF-8 text file**, for
example to store it in a claude.ai Project, and rebuild the tree from it. Standard library only, Python 3.10 or
later, no dependency on the HEPmate package (so they survive its renaming). They live in `tools/` and are not
subcommands of the CLI, so they do not appear in [commands](commands.md) and have no translated messages: they are
developer tools, their output is plain English.

```
python tools/hepmate_bundle.py                       # writes hepmate_bundle.txt in the repository root
python tools/hepmate_bundle.py --check               # is the bundle in the Project stale?
python tools/hepmate_unbundle.py hepmate_bundle.txt /tmp/rebuilt          # rebuild (target must be empty)
python tools/hepmate_unbundle.py hepmate_bundle.txt --list                # show the tree, write nothing
python tools/hepmate_unbundle.py hepmate_bundle.txt /tmp/x --only docs/pipeline.md hepmate/steps/
```

Keep both scripts in the same folder: the bundler imports the format code of the unbundler.

## What is included

Files listed by `git ls-files` (a filesystem walk if the folder is not a git repository), that are UTF-8 text of
a source type (`.py .yaml .yml .json .md .tex .toml .cfg .txt .cff .ini .sh .m .wl`, `CLAUDE.md`, `AGENTS.md`,
`LICENSE`, `.gitignore`, `.claude/skills/**`, `.claude/agents/**`, `.claude/settings.json`, `tests/data/**`).
The files are taken as
they are on disk, so a **dirty working tree is bundled as is**, and the bundle says so.

Never included, and listed with the reason when the bundler runs: binaries (NUL bytes or not UTF-8), the build
products in `docs/manual/`, `results/`, the third-party program copies under `tools/<program>/`, `__pycache__`,
`.git`, `*.zip`, the bundle itself, symbolic links and any file larger than 500 kB. Change this with
`--include PATTERN` (overrides the exclusions and the file types, but not the binary check), `--exclude PATTERN`,
`--max-file-kb N` and `--include-untracked`; the defaults are constants at the top of `hepmate_bundle.py`.

The bundler warns if the working tree is dirty, if the folder is not a git repository, and about untracked files
that would have been included. If the bundle would exceed **8 MiB** it writes nothing, exits with status 2 and
prints the ten largest files.

## `--check`

Compares an existing bundle with the repository (same options) and lists the files that are modified, new or
deleted. Exit status 0 if identical, 1 if the bundle is stale. Use the same `--include/--exclude` options as when
the bundle was made, or the difference will include the files those options change.

## Format (version 1)

```
=== HEPMATE BUNDLE v1 ===
format_version: 1
project: HEPmate
generated_utc: 2026-11-13T16:29:35Z
package_dir: hepmate                  (the folder with __main__.py and pipeline.py; auto-detected)
git_commit: <hash or unknown>
git_dirty: no | yes (N entries) | unknown
git_status: <porcelain line>         (one per modified or untracked entry)
files: 134
bytes: 1180212                       (sum of the file sizes)
=== TREE ===
<bytes> <lines> <path>               (one per file; "(exec)" if executable)
=== FILES ===
### FILE: <path> | bytes=<n> | sha256=<first 12 hex> [| exec]
<content>
### END FILE
```

- Content is the file text, except that every line starting with `###` or `\` gets one extra leading `\`
  (removed when reading), so a content line can never be mistaken for a delimiter.
- A newline is always written after the content. `bytes` is authoritative: the file has that many bytes, which
  tells whether its last line had a newline. Lines are split on `\n` only, so CRLF files are kept exactly.
- `| exec` marks the executable bit. This optional last field is the only addition to the plain
  `### FILE: <path> | bytes=<n> | sha256=<12 hex>` header.
- `hepmate_unbundle.py` verifies every byte count and sha256 prefix (exit status 1 and a `MISMATCH` line if one
  fails), rejects absolute paths and `..`, and refuses a non-empty target directory without `--force`.

## Not tested

Windows paths and permissions, repositories much larger than the HEPmate one (about 1.2 MB of text),
sub-modules, files with unusual names (names containing a newline, a backslash or ` | ` are skipped), and git
older than 2.x.
