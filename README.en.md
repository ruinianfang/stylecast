# StyleCast

**Teach an Agent how closely to follow a reference, independently for each aspect of style.** A portable Agent Skill, Python API and local CLI share one engine. The renderer receives typed style goals and your target, never the reference document.

[中文](README.md) · [Interactive demo](demo/index.html) · [Skill](stylecast/SKILL.md) · [Command guide](stylecast/references/commands.md) · [Domain playbook](stylecast/references/playbook.md) · [Reproducible strength sweep](docs/evaluation.md)

## Run locally

From a checkout, use Python 3.10 or newer. The core has no third-party dependencies, hosted model calls or API keys.

```sh
python examples/run.py
python -m stylecast transfer examples/ui/draft.html -r examples/ui/reference.html -s 0 -a palette=100 -o out/workshop.html
```

Open `out/workshop.html`. The reference's colors have been transferred to a different page while keeping its original copy, type sizes, corner radii and layout. Try `-s 73` for a wider set of features. Open `demo/index.html` in a browser to explore 808 precomputed transfers and an Agent rewrite without a server. The interactive UI is in Chinese.

To install the CLI and optional Office, frontend, visual and YAML readers, run the following.

```sh
python -m pip install ".[all]"
stylecast domains
python examples/run.py --all
```

Separate extras are `office` (lxml), `visual` (Pillow and lxml), `frontend` (Tree-sitter with JS and TS grammars) and `yaml` (PyYAML). The core install uses `pip install .`.

## As an Agent Skill

Copy the entire [stylecast](stylecast) directory into your host's Skills directory or use `python -m stylecast export-skill ./out/skills`. The exported `stylecast/` contains the full engine. Point the host at it and reload its Skill catalog.

> Use $stylecast to restyle my workshop page. Borrow the type and spacing from the catalog at strength 75, keep my colors and check that every link and label survives.

For a voice or structural rewrite, the Agent performs the creative work. The Python helper produces measurements and a brief, applies conservative automatic edits and audits the finished artifact.

### Test a mounted Agent

Run `python evals/run.py prepare out/trial`, then give the Agent only the trial folder and the Skill. Ask it to follow `TASKS.md`. Run `python evals/run.py grade out/trial` from the original checkout for individual checks and manual review criteria. Add `--office` to both commands for two extra tasks. See the [trial guide](evals/README.md). The included grader self-test measures the grader itself.

## Controls and evidence

Set a strength from 0 to 100 or use `off` (0), `hint` (20), `balanced` (55, default), `close` (80), `strict` (100). Override axes with repeated `-a NAME=LEVEL`. A single feature override using `-f NAME=LEVEL` takes precedence over its axis. Use `-s 0 -f heading_size=100` to copy only the heading size of the sample page. Zero freezes measured baseline features. Continuous values and hex colors interpolate after activation. Categorical conventions switch at their activation point. Strict mode uses zero tolerance for measurable rules. The percentage controls transfer intensity. It is not a probability or a guarantee of visual similarity.

- **Learn** one profile from one or more examples. Aggregate continuous measurements by median and categorical signals by mode. For role sequences, pick the observed order with the lowest average normalized edit distance. Report coverage and agreement.
- **Compose** profiles by axis. Cross-format composition maps compatible palette roles.
- **Plan** with or without a target. A target-bound plan is specific to the draft's SHA-256. Use `brief` for a model-readable checklist.
- **Apply** automatically where supported, then let the Agent complete outstanding creative changes.
- **Check** externally authored work or **rank** candidates. Ranking requires all reference files and rejects candidates failing content gates before comparing adherence scores. A result of `selected: null` means no candidate passed.

```python
from stylecast import learn, plan, brief, check

sample = "examples/writing/reference.txt"
draft = "examples/writing/draft.txt"
spec = plan(learn(sample), draft, strength="close")
print(brief(spec))
audit = check(spec, "examples/writing/agent.txt", target=draft,
              references=sample, require_references=True, required=["三本"])
print(audit["style"]["met"], audit["guard"]["overlap"])
```

Open the [offline playground](demo/index.html), choose **写作口吻** and then **Agent 改写**. The slider compares the same book exchange notice at four strengths, plus the original. Each revised notice has an independent fact check and is scored against a common strict plan. These are prewritten examples. Run `python examples/run.py --case writing` to recheck them. A role sequence such as `question > statement > invitation` captures order without carrying over sentences.

## Formats

| Area | Automatic work and review boundary |
| --- | --- |
| Voice | Chinese and English rhythm, pronouns, opening and closing moves. Reflow plain TXT at sentence boundaries. The Agent rewrites wording. |
| Documents | Markdown marker conventions and DOCX role typography, paragraph spacing and margins. |
| Presentations | Slide Markdown and native PPTX text styles, simple top-level boxes and accent rules. Review masters, multi-column slides, groups and overflow visually. |
| Code | Python, PYI, JS, TS, JSX and TSX indentation and plain string quotes. Verify parsed structure, tokens and comments. |
| Web | HTML style blocks and static CSS literals. No script execution, external fetching or selector transplants. |
| Charts | Single-view Vega-Lite JSON and SVG presentation attributes. Keep data, encoding semantics and SVG geometry. |
| Workflows | Markdown lists, GitHub Actions-style JSON indentation and YAML inspection. No workflow execution. |
| Screenshot palette | Estimate color roles from PNG, JPEG or WebP. No OCR or image editing. |

Use `-d` to select a domain for ambiguous extensions. `python -m stylecast domains --json` lists every axis, feature, activation level and range. A standalone [SRT extension](examples/extension/subtitles.py) demonstrates another format without modifying core code.

## Verification and privacy

The report separates measured plan adherence, the content invariant and newly introduced sample overlap. Supply the original draft and all references. Use `--require-invariant` when auditing a formatting-only edit. `--require` and `--forbid` accept repeatable literal constraints. `--keep-numbers` checks the counts of visible numeric and percentage tokens against the target. Exit codes are 0 for passing requested gates, 1 for a gate failure and 2 for invalid input or I/O errors. Existing outputs require `--force`. Declared input paths are protected.

A style score describes one plan. It cannot establish factual equivalence, test an application, verify visual fit or rule out paraphrase. Check `guard.overlap` for `unchecked` when there was no textual comparison. Profiles contain measurements and file hashes that may identify known inputs. Review them before sharing.

For development, run `python -m pip install ".[dev]"`, then `python -m pytest -q` and `python tools/build_demo.py --check`. See the [test suite](tests), [wire schemas](schemas) and [MIT license](LICENSE).
