"""Black-box checks for the portable host trial and its negative controls."""

import json
import subprocess
import sys

import pytest
from conftest import EXAMPLES, ROOT

SCRIPT = ROOT / "evals" / "run.py"


def trial(tmp_path, *args, expected=0, full=False):
    p = subprocess.run(
        [sys.executable, "-I", *([] if full else ["-S"]), str(SCRIPT), *map(str, args)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=35,
    )
    assert p.returncode == expected, (p.stdout, p.stderr)
    return p.stdout


@pytest.mark.parametrize("office", [False, True])
def test_grader_tests_both_negative_controls(tmp_path, office):
    output = trial(tmp_path, "selftest", *(["--office"] if office else []), full=office)
    assert f"{9 if office else 7} fixtures" in output


def test_fresh_trial_includes_no_answers_and_grades_drift(tmp_path):
    folder = tmp_path / "run one"
    trial(tmp_path, "prepare", folder)
    trial(tmp_path, "prepare", folder, expected=2)
    assert len(list((folder / "inputs").iterdir())) == 7
    assert not list((folder / "answers").iterdir())
    assert not list(folder.rglob("agent*.txt"))
    assert "answers/voice.txt" in (folder / "TASKS.md").read_text(encoding="utf-8")
    assert not list(folder.rglob("*.pyc"))
    (folder / "answers/voice.txt").write_bytes((EXAMPLES / "writing/agent.txt").read_bytes())
    (folder / "inputs/code/draft.py").write_text("pass")
    report = json.loads(trial(tmp_path, "grade", folder, expected=1))
    assert report["total"] == 7 and report["automatic_passed"] == 1
    assert report["human_review_required"] is True
    seen = {task["id"]: task for task in report["tasks"]}
    assert seen["code"]["problem"] == "input_changed_or_missing"
    assert seen["voice"]["automatic_passed"]
    assert seen["web"]["problem"] == "answer_missing_or_linked"
    assert "河畔图书馆" not in str(report)


def test_trial_cannot_silently_skip_office(tmp_path):
    folder = tmp_path / "extra"
    trial(tmp_path, "prepare", folder, "--office")
    trial(tmp_path, "grade", folder, expected=2)
    seen = json.loads(trial(tmp_path, "grade", folder, "--office", expected=1))
    assert seen["total"] == 9 and seen["automatic_passed"] == 0
