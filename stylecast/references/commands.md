# Local command guide

Run from the Skill folder or use an absolute path to `scripts/run.py`. From a repository checkout, `python -m stylecast` is equivalent. Paths with spaces need quotes. All output files must be new by default. `--force` can replace regular outputs but cannot replace declared input paths.

If the helper lacks an optional dependency, use an environment already containing it or the host's authorized installation process. The repository supplies `.[all]` and separate `.[office]`, `.[visual]`, `.[yaml]` and `.[frontend]` extras. The portable Skill can use these packages directly.

| Input | Optional requirements |
| --- | --- |
| Office and SVG | `lxml>=4.9,<7` |
| YAML | `PyYAML>=6,<7` |
| Screenshot palette | `Pillow>=10,<14` |
| JavaScript and TypeScript | `tree-sitter>=0.25,<0.27`, `tree-sitter-javascript>=0.25,<0.26`, `tree-sitter-typescript>=0.23.2,<0.24` |

## A reusable voice

```sh
python scripts/run.py learn a.txt b.txt -d writing -o voice.json
python scripts/run.py plan voice.json -t draft.txt -s 70 -a tone=95 -a structure=0 -o target.json
python scripts/run.py brief target.json -o guide.md
python scripts/run.py apply target.json draft.txt -r a.txt -r b.txt -o pass1.txt --report report.json
```

Use the guide to rewrite a new `pass2.txt`. A reference contributes at most one vote per distinct file. Inspect coverage and agreement before following a rare habit. If the examples describe incompatible styles, choose a representative subset or compose axes deliberately.

```sh
python scripts/run.py rank target.json pass1.txt pass2.txt -t draft.txt -r a.txt -r b.txt --require "24 seats" --forbid "old venue" -o ranking.json
```

`selected` is a 1-based input index, or null if all candidates failed. Ranking requires all original references. Check the winning candidate again when manual adjustments change it. Use separate report paths for each iteration.

## A new piece with no draft

Omit `-t` when planning and run `brief`. Draft from the user's material and the guide. Use `check` with references and the user's literal constraints. An unbound plan has no interpolated baseline. Its goals are reference anchors, strength controls the active rules and tolerances. To lock existing features, first create a factual baseline draft and bind a plan to that draft.

## Individual controls

Use `-s LEVEL` for the overall strength, `-a AXIS=LEVEL` to override one dimension, and `-f FEATURE=LEVEL` to override a single measurement. The most specific setting wins. You can repeat the last two options for different names. Activation thresholds still apply. A positive feature override requires an observation from the reference.

```sh
python scripts/run.py transfer draft.docx -r sample.docx -s 0 -f title_size=100 -o larger-title.docx
python scripts/run.py transfer draft.html -r sample.html -s 80 -a typography=0 -f heading_size=50 -f accent=0 -o result.html
```

In the second command all measured typography is locked except heading size. The accent remains fixed even if the rest of the palette changes.

## Mix and isolate

```sh
python scripts/run.py learn reference.html -o web.json
python scripts/run.py learn screenshot.png -o colors.json
python scripts/run.py compose web.json --take palette=colors.json -o mix.json
python scripts/run.py plan mix.json -t draft.html -s 55 -a palette=100 -a typography=0 -o spec.json
python scripts/run.py apply spec.json draft.html -r reference.html -r screenshot.png --require-references -o result.html
```

Use one `--take AXIS=PROFILE` per override. An axis is replaced as a unit. Composition across formats maps only supported palette roles, e.g. a slide's title color to a web accent. For only screenshot colors use `transfer draft.html -r screenshot.png -s 80 -o result.html`. No image text, assets or locations are transferred.

## When a source has no adapter

Use the host's authorized reader to examine the source. Measure repeatable traits into a small table with role, observed pattern, support count, desired degree and acceptance check. Describe functions such as “question → observation → action”, never sample sentences or named entities. For screenshots use the visual palette helper if available, then inspect hierarchy and spacing manually. For a PDF, match explicit positions and styles in an editable target if requested. Do not rename extensions to force a parser. Use a supported representation for checks when faithful, or give a manual comparison and name its limits.

## Interpretation

- `learn` emits typed measurements, support and SHA-256 fingerprints. Profiles can identify known files by hash. Treat them as private unless intended for release.
- `plan` binds a profile to the original target bytes. Never run `apply` against another target without re-planning. `brief` is safe to share with a drafting pass after reviewing the style metadata.
- `apply` verifies the adapter's preservation invariant in memory before writing. `check` reports the invariant separately unless `--require-invariant` is given. `--min-score N` adds a desired style threshold.
- `--keep-numbers` compares the multiset of visible numeric tokens and percentages to the target. A change in which number belongs to which field needs a separate check. `guard.reference_file_match` flags exact sample bytes even without access to the original file.
- Missing original files are counted under `guard.missing_references`. `--require-references` makes this fatal. A reported overlap is a review signal, including accidental boilerplate. Check the target before accepting any shared phrase.
- Exit 0 means the requested gates passed. Exit 1 means a gate failed. Exit 2 means an invalid request, unsupported file or I/O error. A failed automated pass does not publish its candidate.
