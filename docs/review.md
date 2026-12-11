# Engineering review

[Русская версия](review.ru.md)

This document explains why the framework is built the way it is and why a green run can be trusted.
What is tested, how to run it and the current numbers are in the [README](../README.md); the requirements
coverage is in [docs/coverage.md](coverage.md). This review links to them instead of repeating them.

## Context

**What is tested.** Phonebook is a training web application: registration, login and contact CRUD, a React
frontend and a REST backend. The framework tests it through the API (requests), the UI (Selenium, the main
suite) and the browser network layer (Playwright).

**Constraints of the environment** — they shape most of the decisions below:

- The application is no longer maintained: defects found by the tests will not be fixed. A failing check
  on a known defect has to stay meaningful for as long as the defect exists.
- The backend is a shared training instance, not ours. Tests must not depend on data created by other
  people, and must not leave their own data behind.
- The frontend has no `data-testid` attributes; locators rely on CSS Modules class-name prefixes.
- Expected results come from three documents: the **SRS** (requirements T1–T86, F1–F16), the **Swagger**
  contract and the manual test design (**STD**). Where none of them says anything, there is no requirement,
  and a failure is not called a bug (it goes to the observations registry, see "Key decisions and trade-offs").

**Origin.** The project started in August 2026 as coursework (the first commits are titled with bare dates).
It was then reworked step by step after a review against industrial practices: every step is a separate
branch and pull request, and the releases are git tags:

| Tag | Content (from the tag message and the merged PRs) |
|---|---|
| v1.0 | Refactored framework on Selenoid: page objects, logging, Docker, CI pipelines (PRs #1–#6) |
| v2.0 | Selenium Grid 4 instead of Selenoid (Chrome, Firefox, Edge); gitleaks in CI (#7, #8) |
| v2.1 | Coverage of SRS/STD/API checks, the traceability matrix, the CI split (#9–#13) |
| v2.2 | UI behaviour on backend failures: Playwright tests and the observations registry (#15) |
| v2.3 | Reproducible builds, report safety, bilingual docs (#16–#42) |

## How a green run earns trust

A passing suite is only evidence if each check could have failed and nothing was hidden on the way.
The principles below are what the project relies on; each has a concrete example.

- **A check must be able to fail.** A new safety check is shown red on deliberately broken input before
  it is trusted; such breakage is made for the proof only and is not committed. Example: the Allure secret
  scanner was calibrated on a run with masking switched off and on old published reports with real leaks
  ([`ci/scan_report_secrets.py`](../ci/scan_report_secrets.py), docstring).
- **Expectations come from requirements, not from current behaviour.** Every entry in
  [`data/known_bugs.py`](../data/known_bugs.py) names the SRS item or Swagger section it violates; without
  that reference an entry does not go into the bug registry. Bad behaviour that no requirement covers is
  registered only as an observation ([`data/observations.py`](../data/observations.py)), with the source
  of the expectation.
- **Closed by default, fails loudly.** When a guard cannot decide, it fails. Examples: an empty test
  selection fails the CI job (except a manual run with a marker); xfail exists only through a registry and
  is always `strict=True`; the secret scanner exits with code 2 on empty input instead of reporting "clean";
  the error detector of the Playwright tests raises `PreconditionError` if a test forgot to call
  `before_action()`.
- **A known bug is registered, not hidden.** `@known_bug("KEY")` and `@observation("KEY")` produce a strict
  xfail with `raises=AssertionError`: only a failed assertion counts as the known defect, while a timeout or a
  broken environment stays FAILED. Preconditions use `require()` ([`utils/preconditions.py`](../utils/preconditions.py))
  instead of `assert`, so a broken setup cannot pass for the expected bug.
- **Decide by measurement, verify tool behaviour.** Example: the quiet window for negative Playwright checks
  (`QUIET_MS = 500`) comes from a 25-run measurement where the DOM settled within 2 ms. Tools are checked,
  not assumed: `curl` without a status check treats HTTP 401 as success; Docker Compose without buildx sets
  no project label on images (see the defects below).
- **A rerun is a measurement, not a fix.** The suite has no automatic reruns. A test that failed once is
  investigated even when reruns stay green. The Firefox edit test (PR #12) failed once in CI; reruns did not
  reproduce it (before the fix, 10/10 green in Firefox via Grid), so those green runs proved nothing by
  themselves. The fix came from analysis: the test logged nothing that would tell the two possible causes
  apart, so it gained synchronization points by UI state, without retries, and failure messages that report
  the actual state. The commit records 10/10 green before and 10/10 after.
- **A rule lives as long as its basis.** Rules record their reason and the condition to revisit them.
  Examples: the scanner's Bearer rule was removed because the backend issues only JWTs, with "bring it back
  if a non-JWT token appears"; every observation has a `fixed_when` condition; untestable or partial
  coverage items require a `revisit` condition in [`docs/requirements_index.yml`](requirements_index.yml).

## Key decisions and trade-offs

| Decision | Alternatives considered | Why | Cost |
|---|---|---|---|
| A fresh user per test (`temp_user`) | One permanent account | Tests are isolated from each other and from other people's data, and run in parallel; no account credentials to store (the permanent account was retired in PR #37) | One registration per test on the shared backend; users cannot be deleted through the API |
| API for preconditions and verification, UI for the action | Everything through the UI | The UI is exercised only where it is tested; the result is read from the backend, not from what the page shows. This is how `EDIT_DESCRIPTION_BROKEN` was caught | A UI test depends on the API being healthy |
| Strict xfail through a registry, `raises=AssertionError` | `skip`; plain `xfail` on the test | A fixed bug turns into XPASS and fails the run; only assertion failures are absorbed; all defects are in one file with a requirement reference | A changed behaviour breaks the run until the registry is updated |
| Observations separate from bugs ([`data/observations.py`](../data/observations.py)) | Count them as bugs; do not test them | Bad behaviour without a requirement is reported honestly: an expectation, not a violated requirement. Observations do not count towards SRS coverage | A second registry with its own rules (`source`, `rationale`, `fixed_when`) |
| `eventually()` for negative async checks ([`utils/waits.py`](../utils/waits.py)) | Check immediately; a fixed sleep | A check right after a click passes while the bug is still there; polling gives the application time to do the bad thing | A negative check costs up to its timeout |
| Selenium Grid 4 | Selenoid (used up to v1.0) | Selenoid is discontinued; Grid 4 is the maintained option and supports Chrome, Firefox and Edge | Heavier stack; browser chosen by two variables (`COMPOSE_PROFILES`, `BROWSER`) |
| CI split: API and Playwright once, UI in three browsers | Full suite in every browser | API and Playwright tests do not use the matrix browser; running them three times adds runtime and load on the shared backend without new information | The split has to be checked: [`ci/coverage_matrix.py`](../ci/coverage_matrix.py) verifies that every test runs in exactly one job |
| Lock files and one version source per tool | Direct pins only; versions repeated in several configs | The same dependency tree everywhere; the Lint job compares pins; an exact Python image tag, because the floating tag changed the image without a repository change | Lock files are regenerated in a container (`ci/lock_requirements.sh`) |
| README numbers and the matrix are generated | Written by hand | Hand-written numbers and tables drift; generated blocks are checked with `--check` in pre-commit and CI | Edits go through the generator and its `LABELS` dictionary |
| Allure results scanned for secrets before publishing | Rely on masking in code; gitleaks | Published reports had contained passwords and JWTs when masking broke. No reused credential is exposed by them: the permanent account was retired (PR #37) and its password is used nowhere else, and each temporary user gets a new random password, so a leaked one opens only that throwaway user. gitleaks does not see a password inside a JSON field of a report | One more CI step; new sensitive fields must be masked in code, not allow-listed |
| Jenkins in a local container, webhook through ngrok | Hosted CI only; ephemeral agents | A training setup to practise a second CI system | Root access to the host Docker socket, builds on the controller, publicly exposed (see README "Known limitations") |

## Defects found in the framework itself

These are cases where the framework could report a result it had not earned. Each entry: symptom, cause,
fix, and how the fix was shown to work. PR numbers refer to the merged pull requests.

**1. False XPASS in the SILENT_FAILURE detector (PR #18).**
Symptom: `put-500` / `delete-500` resilience tests sometimes reported XPASS(strict) — as if the
application had shown an error message. Cause: the detector scanned the whole page for error-like words;
Faker's word list contains "wrong", so about 0.6% of generated contact descriptions matched, and the open
contact card displays the description. Fix: `PwFeedback.before_action()` records what was visible before
the failing action; only new text counts, and values entered by the test are cut out. A second commit made
the detector fail closed: without `before_action()` it raises `PreconditionError`, which the strict xfail
does not absorb. Proof: the cause was traced to concrete data (the Faker word list) and the rate was
measured, as recorded in the commit message.

**2. Fixed waits in Playwright tests replaced by state synchronization (PR #27).**
Symptom: negative checks ("the value did not change") waited a fixed `SETTLE_MS = 2000` after the
response — a guess, not a condition. Cause: no synchronization point for "the response has reached the
page and the application has finished reacting". Fix: `wait_for_delivery()` (the intercepted response has
been delivered) followed by `wait_dom_quiet(QUIET_MS)` (the DOM has not changed for 500 ms); for "no extra
request" — a quiet window on intercepted requests. Proof: the window is based on a 25-run measurement
(the DOM changes within 2 ms of delivery), recorded next to the constant in
[`tests/test_playwright_resilience.py`](../tests/test_playwright_resilience.py).

**3. A network fault that never fired gave a false green (PR #29).**
Symptom: a resilience test could pass although its fault was never applied — the application "survived"
an error that did not happen. Cause: nothing checked that an installed fault intercepted a request.
Fix: the `network_faults` fixture ([`conftest.py`](../conftest.py)) calls `verify_all_applied()` on
teardown; a teardown ERROR is not hidden by a strict xfail, unlike an assertion inside the test. A related
fix: `respond()` without a body is allowed only for statuses with a default error body, otherwise
`ValueError`. Proof: the check is made structural (teardown for every fault) instead of relying on the
test author; the reasoning is in the fixture docstring.

**4. The CI split could lose or duplicate a test (PR #31).**
Symptom: none visible — that was the problem. Cause: the CI guard caught only an empty selection; a job
expression that lost part of the tests (say `-m "api"` instead of `-m "api or playwright"`) would keep the
pipeline green while those tests silently stopped running. Fix: `check_split()` in
[`ci/coverage_matrix.py`](../ci/coverage_matrix.py) collects each job's selection the way CI does and fails
if a test is selected by both jobs, by neither, or lies outside the coverage matrix. Proof: it runs in the
pre-commit hook and in the Lint job with `--check`.

**5. Test contacts accumulated on the shared backend (PR #33).**
Symptom: every run left hundreds of contacts on a backend that belongs to someone else. Cause: no cleanup
after tests. Fix: after each test the `temp_user` user's contacts are deleted one by one through
`DELETE /v1/contacts/{id}`. Not through `DELETE /v1/contacts/clear`: a regular user can call it only
because of the known bug `CUSTOMER_CAN_CLEAR_ALL`, and the cleanup would silently stop working once the bug
was fixed. A failed cleanup is a `PytestWarning`, not an ERROR that would turn an honest PASSED red.

**6. Telegram notifications were lost silently (PR #34).**
Symptom: none — an expired token or a wrong chat id went unnoticed. Cause: both pipelines used
`curl -sS ... > /dev/null || true`; without a response check curl treats HTTP 401/400 as success.
Fix: one POSIX sh script, [`ci/notify_telegram.sh`](../ci/notify_telegram.sh), used by GitHub Actions and
Jenkins: only HTTP 200 with `"ok":true` counts as delivered, otherwise it prints the HTTP code and
Telegram's description (never the token) and still exits 0.

**7. The Jenkins image prune found nothing to prune (PR #35).**
Symptom: dangling images accumulated; an unfiltered `docker image prune` would have removed other
projects' images on the shared machine. Cause: without buildx, Compose builds with the classic builder,
which sets no `com.docker.compose.project` label, so a filter by project matched nothing. Fix: buildx in
[`Dockerfile.jenkins`](../Dockerfile.jenkins) and a prune filtered by the pipeline's compose project in the
[`Jenkinsfile`](../Jenkinsfile). The CLAUDE.md rule now requires the label filter for any prune.

**8. False positives in the report secret scanner (PR #38).**
Symptom: findings that were not secrets. Cause: two shapes of value looked like leaks — the `repr` of a
Python callable stored by Allure as a parameter value (the `make_password` factory), and deliberately
fake `Bearer` values in the parameters of the invalid-token tests. Fix: an exception by the form of the
value (`CALLABLE_REPR`: the whole value is a callable's repr), not by key name; the Bearer rule (R4) was
removed, the JWT rule (R3) stays. Proof: per the scanner's docstring, on the measurement made when the scanner was introduced (the leaking
gh-pages reports and a run with masking switched off) R3 caught every real token, and R4 fired only on the
fake values. The PR is a single commit, so the intermediate version is not in the history; the reasoning
is recorded in the code.

## Defects found in the application

The suite found defects in the application itself; they are listed with requirement references in the
README: [known bugs](../README.md#known-bugs) (violations of SRS or Swagger) and
[observations](../README.md#observations-bad-behaviour-without-a-requirement) (bad behaviour where no
requirement exists). Two examples. `CUSTOMER_CAN_CLEAR_ALL` is a BFLA: a regular user can call
`DELETE /v1/contacts/clear`, which the SRS forbids for a Customer. `EDIT_DESCRIPTION_BROKEN` stores
`[object Undefined]` instead of an edited description; it appears in the form field right after typing,
so it is a frontend bug, and it is caught because the UI test reads the result from the API. Contract
deviations, such as 403 with an empty body instead of the documented 401 (`NO_AUTH_403`), are tested
separately from the security checks.

## Working with an AI coding agent

Most of the rework after v1.0 was done with Claude Code; the commits carry a `Co-Authored-By` trailer.
The roles are split: the human reviews the project and plans a step; the agent implements it in a branch
and reports with evidence; the human checks the report and CI, then merges the pull request.

The constraints are visible in the repository:

- [`CLAUDE.md`](../CLAUDE.md) (written in Russian; the quotes are translated): "Do not `git push`, do not create PRs and do not merge branches — the user
  does it manually"; "Never read or print `.env`"; "Search by content — `git grep` only", because the
  `Read` deny rule does not apply to Bash commands; "Do not 'fix' failing tests and XPASS by adding xfail
  and do not weaken checks. Collect the data … and report — the user decides"; "Pull requests from
  Dependabot are reviewed and merged by the user — the agent does not merge them".
- [`.claude/settings.json`](../.claude/settings.json) denies reading and editing `.env` at any depth,
  `git push`, `git reset --hard`, `git clean`, and destructive Docker volume and system prune commands.
- The end-of-task report is required by CLAUDE.md: what was done, run results (passed / xfailed / failed /
  XPASS), changes beyond the task, open questions.
- Pre-commit hooks (ruff, schema checks, gitleaks, the coverage matrix) and the same checks in CI apply to
  the agent's commits as to anyone else's.

## Limitations and next steps

Current limitations are listed in the README: [Known limitations](../README.md#known-limitations).
What would come next:

- Reuse a registered user within a pytest-xdist worker, cleaning its contacts between tests, to cut the
  number of registrations on the shared backend.
- A baseline gitleaks scan of the full history, so that new findings stand out from the known ones
  (history is deliberately not rewritten, see CLAUDE.md).
- Jenkins builds on ephemeral agents instead of the controller with the host Docker socket.
- `data-testid` attributes in the application, if it were maintained, instead of CSS Modules prefixes.
- Allure steps and assertion messages in English; titles and xfail reasons already are (as of v2.3).
