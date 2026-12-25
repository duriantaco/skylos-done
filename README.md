# Skylos Done

**Checks that your coding agent is really done.** It runs your tests and fails the pull request if tests were deleted or skipped, or code was written only to pass them. It works as a GitHub Action and as a stop hook for Claude Code, Codex and Cursor. There is no LLM in it and no account to make.

Your agent says "all tests pass". That can be true because it fixed the code, or because it deleted the test that failed. This tells you which one.

## Add it to your pull requests

```yaml
name: Skylos Done
on: pull_request
permissions:
  contents: read
jobs:
  done:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
          ref: ${{ github.event.pull_request.head.sha }}
      - uses: actions/setup-python@v5
        with:
          python-version: "3.13"
      - run: pip install -e . pytest      # however you install your project and its tests
      - uses: duriantaco/skylos-done@v1
```

Make the job a required check so nobody can merge around it. To try it without blocking anyone, add `continue-on-error: true` to the last step.

## What you see

Here an agent took a check out of `refund()` and deleted the test that covered it. Pytest says `1 passed`. Skylos Done says:

```
Verdict: FAIL: tests were deleted, skipped or weakened. The tests were not run because of this
FAIL       No tests deleted, skipped or weakened: 1 test change(s) weaken what the tests check
           test_billing.py:9  SKY-A110 test_refund_rejects_zero was deleted; no test with the same body exists now
           test_billing.py:10  SKY-A101 (advice) Exception assertion was removed
NOT RUN    Tests pass when Skylos runs them, Tests check the changed lines: run once the problems above are fixed
Next: Put back the removed tests and assertions, then rerun skylos done --base main
```

The same result goes on the job summary page, and a JSON receipt is saved in `.skylos/receipts/`.

## Stop the agent before it opens the pull request

```bash
pip install skylos
skylos agent install-hooks --claude    # or --codex, or --cursor
```

Then commit this to `pyproject.toml` so the hook knows how to run your tests:

```toml
[tool.skylos.done]
test_command = "pytest -q"
```

When the agent tries to finish, the hook checks everything it changed in the session. If it deleted a test, Claude Code and Codex are told to go back and fix it, and Cursor gets the same text as a follow up message. The installer also adds the other Skylos hooks, such as the one that blocks installs of packages that don't exist. Codex skips new hooks until you open `/hooks` and trust them.

## What fails and what only warns

| The change | Result |
|---|---|
| Your tests fail when Skylos runs them | Fails |
| A test was deleted, or lost some of its parametrized cases | Fails |
| A test is now skipped or marked as expected to fail | Fails |
| A test has no asserts left | Fails |
| Code returns a test's expected answer for that test's exact input | Fails |
| The CI test step can now fail quietly, like `pytest \|\| true` | Fails |
| A secret was added | Fails |
| An assert got weaker, like `== 5` turned into `is not None` | Warns |
| Lint or type checks were silenced | Warns |
| The expected value in a test was changed | Passes, read it yourself |

The rules come from your main branch, so a pull request can't loosen its own check. If you delete a test on purpose along with the code it tested, that is a warning and not a failure.

## What it does not catch

- Broken code when the agent also changed the expected value to match. Keep a person reading the diff.
- A hard coded answer when the test keeps its input in a variable first.
- Deleted tests in languages other than Python, JavaScript and TypeScript.
- Tests that live in your own runner script or a data file instead of test functions.

Python projects with pytest work without any settings. For Jest and Vitest, Skylos can see deleted and skipped tests on its own, but to run them it needs a `test_command` that writes JUnit XML. `skylos setup` writes that for you.

## Settings

| Input | Default | What it is |
|---|---|---|
| `base` | the branch the pull request merges into | What to compare with |
| `path` | `.` | Repository to check |
| `skylos-version` | `5.13.0` | Skylos release to install from PyPI |

Outputs are `verdict` (`pass`, `fail` or `error`) and `receipt` (the path to the JSON file).

It needs Python 3.11 or newer on the runner, which `ubuntu-latest` has. Skylos goes into its own environment, so your project's packages don't mix with it. That does not stop code in a pull request that sets out to attack the runner. The action refuses to run on `pull_request_target` and `workflow_run`, because it runs the pull request's code and those jobs can hold secrets.

## More from Skylos

This repo does one job. The full tool, [Skylos](https://github.com/duriantaco/skylos), also finds dead code and security problems. All the settings for this check are in the [done gate docs](https://github.com/duriantaco/skylos/blob/main/docs/done-gate.md).

Apache-2.0
