# Homemade Flare Builder (MVP)

Python package that compiles MadCap Flare `.fltar` / `.flbat` targets into HTML sites and PDFs without MadCap Flare / `madbuild`.

Lives as a sibling of Flare doc repos under `oi/` (e.g. `oi/flare_builder` next to `oi/ARS-docs`).

## Setup

```bash
cd ../flare_builder   # or: cd /path/to/oi/flare_builder
uv sync --extra dev
uv run playwright install chromium
```

## Usage

Point `-project` at any Flare project root (or its `.flprj`):

```bash
# From oi/flare_builder — build an ARS-docs target
uv run python -m flare_builder \
  -project ../ARS-docs/en.flprj \
  -target Project/Targets/FeatureGuide-HTML5

uv run python -m flare_builder \
  -project ../ARS-docs/en.flprj \
  -batch all-HTML5.flbat -workers 4
```

Or from a doc repo that has this package on `PYTHONPATH` / installed editable:

```bash
flare-builder -project en.flprj -target Project/Targets/FeatureGuide-HTML5
```

## Output

Writes Flare-compatible paths under the **project**:

`Output/<username>/<TargetName>/`

HTML5 matches madbuild WebHelp2 shape (guides paths, skins, Data/Tocs, topic chrome).
PDF: `_print.html` + resolved `.pdf` + `build.log`.

Vendored runtime: see [`flare_builder/runtime/README.md`](flare_builder/runtime/README.md).

## Ground-truth comparison tests

Defaults to sibling `../ARS-docs` (`Output_exact/` + homemade `Output/`). Override with `--project-root` or `FLARE_PROJECT_ROOT`.

```bash
uv run pytest -v
uv run pytest -v --rebuild-homemade
uv run pytest -v -m ground_truth
uv run pytest -v --project-root /path/to/Some-Docs
```
