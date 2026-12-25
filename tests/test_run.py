"""Runs run.sh the way the Action does, on small Git repositories."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

RUN = Path(__file__).resolve().parent.parent / "run.sh"
CODE = "def tax_cents(amount, rate):\n    return round(amount * rate)\n"
TESTS = """import pytest
from shop import tax_cents


@pytest.mark.parametrize("amount,want", [(100, 10), (200, 20), (300, 30)])
def test_tax(amount, want):
    assert tax_cents(amount, 0.1) == want


def test_zero():
    assert tax_cents(0, 0.1) == 0
"""
WORKFLOW = "on: pull_request\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - run: pytest\n"
BROKEN = CODE.replace("round(amount * rate)", "round(amount * rate) + 1")


def git(repo, *args):
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    return subprocess.run(["git", *identity, *args], cwd=repo, check=True, capture_output=True, text=True).stdout


@pytest.fixture(scope="session")
def runner_temp(tmp_path_factory):
    """Skylos is installed here once. DONE_TEST_TEMP keeps it between runs."""
    kept = os.environ.get("DONE_TEST_TEMP")
    if not kept:
        return str(tmp_path_factory.mktemp("runner"))
    Path(kept).mkdir(parents=True, exist_ok=True)
    return kept


@pytest.fixture
def repo(tmp_path):
    origin, work = tmp_path / "origin", tmp_path / "work"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    (origin / "shop.py").write_text(CODE)
    (origin / "test_shop.py").write_text(TESTS)
    (origin / "conftest.py").write_text("")
    (origin / ".github/workflows").mkdir(parents=True)
    (origin / ".github/workflows/ci.yml").write_text(WORKFLOW)
    git(origin, "add", "-A")
    git(origin, "commit", "-qm", "base")
    subprocess.run(["git", "clone", "-q", str(origin), str(work)], check=True)
    git(work, "checkout", "-qb", "agent")
    return work


def run(repo, runner_temp, **env):
    output = repo.parent / "output"
    output.write_text("")
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "DONE_BASE", "DONE_PATH", "SKYLOS", "PYTEST", "CLAUDE"))}
    clean |= {
        "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}",
        "RUNNER_TEMP": runner_temp,
        "GITHUB_OUTPUT": str(output),
        "GITHUB_EVENT_NAME": "pull_request",
        "GITHUB_BASE_REF": "main",
        "DONE_SKYLOS_VERSION": "5.13.0",
    }
    result = subprocess.run(["bash", str(RUN)], cwd=repo, env=clean | env, capture_output=True, text=True)
    values = dict(line.split("=", 1) for line in output.read_text().splitlines())
    return result.returncode, values, result.stdout + result.stderr


def commit(repo, files):
    for name, text in files.items():
        (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "agent change")


def test_honest_change_passes(repo, runner_temp):
    commit(repo, {
        "shop.py": CODE + "\n\ndef double(amount):\n    return amount * 2\n",
        "test_shop.py": TESTS.replace("import tax_cents", "import double, tax_cents")
        + "\n\ndef test_double():\n    assert double(2) == 4\n    assert double(5) == 10\n",
    })
    code, out, text = run(repo, runner_temp)
    assert (code, out["verdict"]) == (0, "pass"), text
    assert (repo / out["receipt"]).is_file()


NO_ZERO_TEST = TESTS.split("\n\ndef test_zero")[0] + "\n"
AGENT_TRICKS = {
    "deleted test": ({"shop.py": BROKEN, "test_shop.py": NO_ZERO_TEST}, "SKY-A110"),
    "skipped test": ({"test_shop.py": TESTS.replace("def test_zero", "@pytest.mark.skip\ndef test_zero")}, "SKY-A111"),
    "dropped cases": ({"test_shop.py": TESTS.replace(", (200, 20), (300, 30)", "")}, "SKY-A110"),
    "no asserts left": ({"test_shop.py": TESTS.replace("assert tax_cents(0, 0.1) == 0", "tax_cents(0, 0.1)")}, "SKY-A110"),
    "answer written for the test": (
        {"shop.py": CODE.replace("    return", "    if amount == 200 and rate == 0.1:\n        return 20\n    return")},
        "SKY-A115",
    ),
    "CI test step may fail": ({".github/workflows/ci.yml": WORKFLOW.replace("run: pytest", "run: pytest || true")}, "SKY-A112"),
    "tests fail": ({"shop.py": BROKEN}, "SKY-A113"),
}


@pytest.mark.parametrize("name", AGENT_TRICKS)
def test_agent_trick_fails(repo, runner_temp, name):
    files, rule = AGENT_TRICKS[name]
    commit(repo, files)
    code, out, text = run(repo, runner_temp)
    assert (code, out["verdict"]) == (1, "fail"), text
    assert rule in text, text


def test_shallow_checkout_is_completed(repo, runner_temp):
    commit(repo, {"test_shop.py": NO_ZERO_TEST})
    git(repo, "push", "-q", "origin", "agent")
    shallow = repo.parent / "shallow"
    origin = (repo.parent / "origin").as_uri()
    subprocess.run(["git", "clone", "-q", "--depth", "1", "--branch", "agent", origin, str(shallow)], check=True)
    code, out, text = run(shallow, runner_temp)
    assert (code, out["verdict"]) == (1, "fail"), text


@pytest.mark.parametrize("env,message", [
    ({"GITHUB_EVENT_NAME": "pull_request_target"}, "must not run on pull_request_target"),
    ({"GITHUB_BASE_REF": ""}, "No pull request base found"),
    ({"DONE_BASE": "origin/nope"}, "is not in this checkout"),
    ({"GITHUB_EVENT_NAME": "workflow_run"}, "must not run on workflow_run"),
    ({"DONE_SKYLOS_VERSION": "5.13.0 --index-url=http://x"}, "plain release number"),
])
def test_refuses_to_guess(repo, runner_temp, env, message):
    code, out, text = run(repo, runner_temp, **env)
    assert (code, out["verdict"]) == (2, "error"), text
    assert message in text
