"""bench/: the reference run still gives the README's figures, every task can be graded, and the meter's accounting."""

import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "bench"
sys.path.insert(0, str(BENCH))


def test_the_reference_run_gives_the_readme_results():
    scored = subprocess.run([sys.executable, str(BENCH / "score.py")], capture_output=True, text=True, check=True)
    readme = (ROOT / "README.md").read_text()
    sonnet = scored.stdout.split("Everyday coding · Sonnet")[1].split("\n\n")[0]
    assert "42/42 passed, 75 generator and 244 Drex requests" in sonnet and "progress reply 0.50 s" in sonnet
    assert "168 generator" in sonnet and "progress reply 26.67 s" in sonnet and "32.7% lower" in sonnet
    verified = scored.stdout.split("SWE-bench Verified")[1]
    assert "20/24 passed" in verified and "(3.017¢" in verified and "30.6 s" in verified
    assert "21/24 passed" in verified and "(3.414¢" in verified and "16.8 s" in verified
    for figure in ("42/42", "75 generator", "244 Drex", "32.7%", "0.50 seconds", "26.67 seconds", "3.017¢", "3.414¢"):
        assert figure in readme, figure


def test_every_task_has_its_grader_and_every_issue_its_base():
    tasks = tomllib.loads((BENCH / "tasks.toml").read_text())
    assert len(tasks["cases"]) == 14
    for name, case in tasks["cases"].items():
        for check in re.findall(r'"\$CHECKS"/(\w+\.py)', case["check"]):
            assert (BENCH / "checks" / check).is_file(), (name, check)
        assert case["source"] in tasks["files"] or case["source"] in ("callosum_main", "callosum_bug", "django")
    issues = (BENCH / "verified" / "tasks.csv").read_text().splitlines()[1:]
    rows = (BENCH / "reference.csv").read_text().splitlines()
    reference = {line.split(",")[1] for line in rows if line.startswith("verified,")}
    assert {line.split(",")[0] for line in issues} == reference and len(issues) == 24


@pytest.mark.parametrize("task", ["calc_bug", "status", "server", "rename"])
def test_a_task_with_its_own_files_prepares_offline(task, tmp_path: Path):
    from prepare import prepare

    prepare(task, tmp_path / task, port=8765)
    assert (tmp_path / task / "work").is_dir() and (tmp_path / task / "check.sh").read_text().startswith("#!/bin/sh")


def test_the_meter_prices_each_route_as_the_reference_did():
    from accounting import Request, usage_of

    def request(route, **usage):
        return Request(1, 1, 0, 1, 200, route, "", "", 0, **usage_of(route, usage))

    drex = request("drex", input_tokens=1_000_000, output_tokens=500)
    assert drex.usd == pytest.approx(0.04)
    sonnet = request(
        "sonnet", input_tokens=100, cache_read_input_tokens=1000, cache_creation_input_tokens=200, output_tokens=10
    )
    assert (sonnet.input, sonnet.cache_read, sonnet.cache_write) == (1300, 1000, 200)
    assert sonnet.usd == pytest.approx((2 * 100 + 0.1 * 1000 + 2.5 * 200 + 10 * 10) / 1e6)
    assert request("sonnet", input_tokens=10, output_tokens=1, cost=0.5).usd == 0.5
    with pytest.raises(ValueError):
        usage_of("ds", {"prompt_tokens": 10, "completion_tokens": 1})  # a charge must come with the tokens
