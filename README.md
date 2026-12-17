# Phonebook — Test Automation Framework

[Русская версия](README.ru.md)

[![Tests](https://github.com/warmanofmars-star/QA3553_Phonebook/actions/workflows/tests.yml/badge.svg)](https://github.com/warmanofmars-star/QA3553_Phonebook/actions/workflows/tests.yml)
**Live Allure report:** [warmanofmars-star.github.io/QA3553_Phonebook](https://warmanofmars-star.github.io/QA3553_Phonebook/)

UI and API test automation for the [Phonebook](https://telranedu.pages.dev) training web application: <!-- generated:counts -->**189 tests** (130 API, 59 UI)<!-- /generated:counts -->
in Python + pytest, running locally, in Docker with Selenium Grid 4 (Chrome, Firefox, Edge),
in GitHub Actions and in a self-hosted Jenkins.

This is a learning project built during a QA automation course. It was later refactored
step by step after a code review against enterprise practices; the reasoning behind the main
decisions is documented below and in the code comments.

---

## What is tested

The application under test is a contact book: registration, login and CRUD for contacts,
with a React frontend and a REST backend.

| Area | Examples |
|---|---|
| **API** | contacts CRUD, JSON Schema validation, negative payloads, auth tokens |
| **API security** | BOLA (access to another user's contacts), mass assignment, BFLA, error message leaks |
| **UI** | registration and login, adding / editing / deleting contacts, form validation |
| **Hybrid** | preconditions via API, action via UI, result verified via API |
| **Playwright** | login, network interception (backend response mocking) |

Expected behaviour comes from the project documentation, not from the current behaviour of the app:
the **SRS** (requirements T1–T86, F1–F16), the **Swagger** contract and the manual test design (**STD**,
test cases TC-0001…TC-0036). Tests are tagged in the Allure report with the SRS items (`SRS-T41`),
STD cases (`TC-0012`) and API checks (`API-CHECK-15`) they verify.

## Coverage

The requirements coverage matrix — **[docs/coverage.md](docs/coverage.md)** (Russian version:
[docs/coverage.ru.md](docs/coverage.ru.md)) — is generated from the test tags
by [`ci/coverage_matrix.py`](ci/coverage_matrix.py) (tests are collected, not run); requirement summaries live in
[`docs/requirements_index.yml`](docs/requirements_index.yml). CI fails if either matrix or the generated numbers in either README are out of date.

<!-- generated:coverage -->

| Source | Testable | Covered | of them hit a known bug | Not covered |
|---|---:|---:|---:|---:|
| SRS (T1–T48, T54–T86, F1–F16) | 95 of 97 | 95 (100%) | 21 | 0 |
| STD test cases | 33 of 34 | 33 (100%) | 12 | 0 |
| API checks ("20 checks" article) | 19 of 20 | 19 (100%), check 14 partially | 8 | 0 |

Not testable: F15, F16, TC-0032; not applicable: API check 18; partially: API check 14 — reasons and revisit conditions in [docs/coverage.md](docs/coverage.md).

<!-- /generated:coverage -->

## Known bugs

The application is no longer maintained, so found defects will never be fixed. Tests that hit them
are marked as expected failures — but only through a single registry, [`data/known_bugs.py`](data/known_bugs.py),
where every defect is linked to the requirement it violates:

<!-- generated:known_bugs -->

| Key | Requirement | Actual behaviour |
|---|---|---|
| `DUPLICATE_CONTACT` | SRS T32, T45, T70, T83; Swagger 409 | Duplicate email / phone is saved |
| `EMAIL_NOT_REQUIRED` | SRS T26–T27, T64–T65 | Contact with an empty, null or missing email is saved (create and update) |
| `PHONE_NOT_REQUIRED` | SRS T38–T39, T76–T77 | Contact without a phone is saved (create and update) |
| `EMAIL_NON_LATIN_ALLOWED` | SRS T6, T31, T69 | Non-Latin letters in the email are accepted (registration and contacts) |
| `EDIT_DESCRIPTION_BROKEN` | SRS section 2 (update with valid data); STD TC-0026, TC-0027 | Editing the description in UI saves `[object Undefined]`; it appears in the form field right after typing — a frontend bug |
| `TYPE_COERCION` | Swagger: `ContactDto.name` is `type: string` | Boolean in `name` is silently converted to a string, response 200 |
| `PASSWORD_NO_MAX_LENGTH` | SRS T15 | Password longer than 15 characters is accepted; there is no upper limit |
| `PASSWORD_NON_LATIN_ALLOWED` | SRS T10 | Non-Latin letters in the password are accepted |
| `NO_AUTH_403` | Swagger 401 | Missing `Authorization` header returns 403 with an empty body |
| `NOT_FOUND_400` | Swagger 404 | Missing or foreign contact returns 400 |
| `WRONG_CONTENT_TYPE_500` | HTTP semantics | `text/plain` body crashes the server with 500 |
| `CUSTOMER_CAN_CLEAR_ALL` | SRS section 2 (Delete all contacts: Customer — Can't) | A regular user deletes all of their own contacts via `DELETE /v1/contacts/clear`, which the SRS forbids for a Customer (BFLA) |
| `NO_ERROR_ON_EMPTY_FIELD` | SRS F5, F6, F9 | Empty required field shows no error message |
| `USER_EXISTS_WORDING` | SRS F3 | Error text differs from the requirement |
| `EMAIL_ERROR_WORDING` | SRS F7 | Error text differs from the requirement |

<!-- /generated:known_bugs -->

All known bugs reproduce identically in Chrome, Firefox and Edge, so they are defects of the application,
not of a particular browser.

How the registry protects the test results:

- **Strict xfail.** If a "known bug" test suddenly passes, the run fails with `XPASS` — the behaviour
  changed and the test must be reviewed.
- **Only assertion failures are expected.** `raises=AssertionError`: a timeout, a network error or a bug
  in the test code is reported as a normal failure, not hidden behind a known bug.
- **Preconditions are not assertions.** Setup steps use `require()` ([`utils/preconditions.py`](utils/preconditions.py)),
  so a broken environment is never reported as an expected defect.
- **Security checks are separate from contract checks.** For example, the BOLA test verifies that the other
  user's data is intact and has no xfail; the exact status code is checked by a separate contract test.

## Observations: bad behaviour without a requirement

The SRS says nothing about backend failures (non-functional requirements: *Nil*). Playwright tests in
[`tests/test_playwright_resilience.py`](tests/test_playwright_resilience.py) intercept the network
([`utils/network_faults.py`](utils/network_faults.py): error status, a held request, a dropped connection)
and fall into three categories:

| Category | Registry | Meaning | In the run |
|---|---|---|---|
| Known bug | [`data/known_bugs.py`](data/known_bugs.py) | Violates a requirement (SRS, Swagger) | strict xfail |
| Observation | [`data/observations.py`](data/observations.py) | No requirement; the expectation comes from general UX principles or HTTP semantics. **Not a requirement violation** — a decision for the analyst | strict xfail, tag `OBS-<KEY>` |
| Good behaviour | — | The application already behaves well; the test keeps it that way | passes |

Observations by importance:

<!-- generated:observations -->

| # | Key | What happens | Source of the expectation |
|---:|---|---|---|
| 1 | `DOUBLE_SUBMIT` | Save is not disabled while the request is pending: a double click sends two `POST /v1/contacts` and creates two identical contacts (the duplicate itself is the known bug `DUPLICATE_CONTACT`, SRS T45) | UX: protect forms from double submission |
| 2 | `SILENT_FAILURE` | A 500 or a dropped connection on add, edit or delete shows no message at all | UX: visibility of system status |
| 3 | `EDIT_FORM_CLOSES_ON_FAILURE` | The edit form closes as soon as Save is clicked, before the server responds, so on a failed `PUT /v1/contacts` the entered values are lost | UX: do not lose user input |
| 4 | `ENDLESS_LOADING` | A 500 on the contact list leaves `Loading...` forever | UX: loading ends with data, an empty state or an error |
| 5 | `EXPIRED_SESSION_NO_REDIRECT` | A 401 on the contact list keeps the user on `/contacts` with `Loading...` and *Sign Out* | HTTP 401 semantics (RFC 9110) |
| 6 | `UNHANDLED_NETWORK_ERROR` | A dropped connection on `POST` raises an unhandled `Failed to fetch` in the page | Frontend practice: fetch errors are handled |

<!-- /generated:observations -->

Protected good behaviour: a failed `PUT` keeps the old value in the card and on the backend; a failed
`DELETE` keeps the card and the contact; a failed `POST` creates nothing and keeps the form data;
an empty list shows *No Contacts here!*; a slow list shows `Loading...` first, then the contacts.

Not covered by tests: a failed login (500) reports the error twice and differently — the page shows
*Login Failed with code 500* and an alert shows *Undefined Error 500*.

The coverage matrix lists observations in a separate section; they do not count towards SRS coverage.

## Key design decisions

- **A fresh user for every test.** The `temp_user` fixture registers a new user via API, so tests are
  isolated from each other and from any real data, and run safely in parallel (`pytest-xdist`).
  No permanent account credentials are needed to run the suite. The backend is a shared training
  instance, so after each test its user's contacts are deleted via API, one by one. The user itself
  stays: the API has no endpoint for deleting users.
- **API for preconditions and verification, UI for the action.** The `create_contact` / `created_contact`
  fixtures prepare data via API; UI tests then check the saved state via API instead of trusting what the
  page shows. This is how the tests catch the `EDIT_DESCRIPTION_BROKEN` bug: the backend stores
  `[object Undefined]` instead of the typed description.
- **Negative async checks wait for the bad thing to happen.** `eventually()` ([`utils/waits.py`](utils/waits.py))
  polls the backend for a few seconds — a check right after a click would pass while the bug is still there.
- **Readable reports.** Page Object actions are Allure steps with human-readable names (`@step`);
  API calls attach the request and the response, with passwords and tokens masked.
- **One place for configuration.** Environment variables are read only in [`config.py`](config.py);
  everything else imports `settings`.

Why these decisions were made, what they cost and which framework defects they fixed: [docs/review.md](docs/review.md) (Russian version: [docs/review.ru.md](docs/review.ru.md)).

## Project structure

```text
api/            API client: single request() entry point, timeouts, masked Allure attachments
api_tests/      API, contract and security tests
tests/          Selenium UI tests and Playwright tests
pages/          Page Objects (public user actions; waits and locators are private)
drivers/        WebDriver factory: local browsers or Selenium Grid
data/           test data generators, negative CSV data, known bugs and observations registries
models/         Contact and User dataclasses
schemas/        JSON Schemas for API responses
utils/          logging, Allure steps, waits, validators, preconditions, network faults for Playwright
ci/             script that merges cross-browser Allure results in GitHub Actions
```

## Running the tests

### Locally

Requires **Python 3.14** (the code itself is compatible with 3.12+).

```bash
git clone https://github.com/warmanofmars-star/QA3553_Phonebook.git
cd QA3553_Phonebook
py -3.14 -m venv .venv             # Windows; on Linux / macOS: python3.14 -m venv .venv
.venv\Scripts\activate             # Windows; on Linux / macOS: source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
playwright install chromium
cp .env.example .env               # Windows: copy .env.example .env
```

Create the venv with an explicit Python version: on Windows with several Pythons installed, a plain
`python -m venv` may pick another version (e.g. 3.15), while the lock files are built for 3.14. Check with
`python --version` after activating. Commit from the activated `.venv` as well: the ruff pre-commit hooks
use the ruff installed there.

`requirements.txt` and `requirements-dev.txt` are lock files (the full dependency tree, generated by
pip-compile from `requirements.in` / `requirements-dev.in`; the dev file is a layer on top of the main one).
Edit only the `*.in` files and regenerate the locks with `ci/lock_requirements.sh` inside the Dockerfile base
image (see `commands.md`); CI fails if the pins drift from the sources.

Set `USE_GRID=false` in `.env` to run browsers locally, then:

```bash
pytest -n 4 --alluredir=allure-results       # the whole suite in 4 parallel workers
pytest -m api                                # API tests only
pytest -m "smoke and ui" --browser_name=firefox
allure serve allure-results                  # open the report
```

Markers: `smoke`, `regression`, `api`, `ui`, `hybrid`, `security`, `playwright`.
All settings are described in [`.env.example`](.env.example) and [`config.py`](config.py).

### In Docker (Selenium Grid 4)

The browser is selected by two variables with the same value — `chrome`, `firefox` or `edge`:
`COMPOSE_PROFILES` starts the browser nodes, `BROWSER` tells the tests which browser to use.

```bash
COMPOSE_PROFILES=chrome BROWSER=chrome docker compose up --build --exit-code-from qa-framework
COMPOSE_PROFILES=edge BROWSER=edge PYTEST_ADDOPTS='-m "smoke"' docker compose up --build --exit-code-from qa-framework
```

Selenium tests run on Selenium Grid nodes (a hub and two nodes of the selected browser). Each node records
a video of its sessions, and the video is attached to the Allure report. Compose pulls the Grid images itself.
While the stack is running, the Grid UI is available at `http://localhost:4444/ui/` (the trailing slash is required).
The host port is set by `GRID_HOST_PORT` (default `4444`); Jenkins builds use `4445`, so a local stack and
a Jenkins build on the same machine do not take each other's port. The tests reach the hub inside the compose
network as `selenium-hub:4444`, so the host port does not affect them.
The stack previously used Selenoid; it was replaced because the project is discontinued.
More commands: [`commands.md`](commands.md).

## CI

**GitHub Actions** ([`.github/workflows/tests.yml`](.github/workflows/tests.yml)) runs on every push to `main`
and on every pull request:

- a lint job: `ruff check` and `ruff format --check`; the traceability matrix in both languages
  ([`docs/coverage.md`](docs/coverage.md), Russian: [`docs/coverage.ru.md`](docs/coverage.ru.md)) and the generated
  numbers in both READMEs (`README.md` and `README.ru.md`) are up to date
  (`ci/coverage_matrix.py --check`, which also checks the bug and observation table keys against the registries); all `selenium/*` images
  in `docker-compose*.yml` share one Selenium Grid 4 tag (`ci/check_selenium_images.py`); the lock files match
  `requirements*.in` (`ci/lock_requirements.sh --check`, compares pinned versions); `.github/dependabot.yml`
  and the workflows validate against their JSON schemas (check-jsonschema);
- a secrets job (gitleaks) that scans only the new commits of the push or pull request;
- API and Playwright tests (`-m "api or playwright"`) once, in Docker without Selenium Grid:
  they do not use the matrix browser (Playwright always runs its own Chromium);
- the remaining UI tests (`-m "not api and not playwright"`) in Chrome, Firefox and Edge in parallel (matrix),
  each in Docker Compose with Selenium Grid;
- one Allure report for all jobs with trend history, published to GitHub Pages from `main`
  as a Pages artifact (`actions/upload-pages-artifact`, then a separate `deploy` job with
  `actions/deploy-pages`; no `gh-pages` branch); the trend history is downloaded from the published
  site; if the history cannot be downloaded (for example, on the first deployment), the trend starts
  anew with a warning; for pull requests the report is available
  as a build artifact; API and Playwright tests are labelled `[API]`,
  UI tests by browser (`[CHROME]`, `[FIREFOX]`, `[EDGE]`); before the report is generated, the raw results
  are checked for unmasked passwords and tokens (`ci/scan_report_secrets.py`), and a report with findings
  is not published;
- a Telegram notification with the result of each part and test counts, sent after the deployment,
  so its link opens the updated report (for pull requests and failed deployments it links to the run).

The two expressions complement each other, so every test runs in exactly one job: <!-- generated:pipeline -->147 tests once plus 42 UI tests × 3 browsers = 273 test runs per pipeline (without the split: 189 × 3 = 567)<!-- /generated:pipeline -->.
This is checked, not assumed: `ci/coverage_matrix.py` fails if a test is selected by both jobs, by neither,
or runs in CI outside the coverage matrix (`api_tests/` and `tests/`).
A manual run (`workflow_dispatch`) accepts a `test_marker`; it is combined with each job's expression
as `(marker) and (expression)`. A job left with no tests by the marker succeeds without running anything;
in every other run (push, pull request, manual run without a marker) an empty selection fails the job,
so a broken split expression cannot turn the pipeline green without testing anything.

Failed tests fail the pipeline; the report is generated anyway.

**Jenkins** ([`Jenkinsfile`](Jenkinsfile)) runs in a local Docker container
([`docker-compose.jenkins.yml`](docker-compose.jenkins.yml)) and is triggered by a GitHub webhook through
an ngrok tunnel. Parameters: browser and pytest markers. Failed tests mark the build `UNSTABLE`,
infrastructure errors mark it `FAILURE`; the Allure plugin keeps the trend history. Both CI systems send the Telegram
notification with the same script, [`ci/notify_telegram.sh`](ci/notify_telegram.sh), which reports a rejected delivery
instead of ignoring it. How to set up this Jenkins from scratch: [`docs/jenkins.md`](docs/jenkins.md).

## Code quality

- **ruff** — linter and formatter, configured in [`pyproject.toml`](pyproject.toml); also checked in CI.
- **pre-commit** ([`.pre-commit-config.yaml`](.pre-commit-config.yaml)) — runs before every commit: basic file
  checks (whitespace, end of file, YAML/TOML syntax, merge conflict markers, large files, private keys), ruff,
  the JSON-schema checks of `.github/dependabot.yml` and the workflows, the Selenium image tag check, and
  **gitleaks**. ruff and check-jsonschema come from the project `.venv` (versions in `requirements-dev.in`),
  so commit from the activated `.venv`. Besides the built-in gitleaks rules, a custom rule in
  [`.gitleaks.toml`](.gitleaks.toml) catches `.env`-style passwords, which the built-in rules do not detect.
  The same gitleaks version and config run in CI on new commits, where the check cannot be skipped.

```bash
pre-commit install            # once after cloning
pre-commit run --all-files    # check the whole project manually
```

- **Dependabot** ([`.github/dependabot.yml`](.github/dependabot.yml)) — one grouped pull request per month for all
  ecosystems (pip, pre-commit, GitHub Actions, Docker, Docker Compose), with a 14-day cooldown for new releases.
  The repository owner reviews and merges the bot's pull requests; see [`commands.md`](commands.md) for how.

## Known limitations

- **The Jenkins setup is for local learning only.** The test stack itself no longer needs the Docker
  socket, but Jenkins still runs `docker compose` through the host Docker socket: its container runs
  as root with access to it (which effectively means root on the host), builds run on the controller itself,
  and Jenkins is exposed through ngrok. In a production setup builds would run on ephemeral agents,
  the grid would be a shared long-running service, and Jenkins would not be publicly accessible.
- **No `data-testid` attributes in the app.** Locators rely on stable prefixes of CSS Modules class names,
  e.g. `[class^='contact-item_card__']`; a frontend rebuild with different class prefixes would break them.
- **Tests depend on an external training environment.** The frontend and the backend (on Heroku) are not
  part of this repository; if they are down, the tests fail.
- **Playwright coverage is minimal:** two tests demonstrating the approach, including network mocking.
  The main UI suite uses Selenium.
- **Videos are available only in Docker.** Grid nodes write them to a Docker volume that a local run
  cannot access.
- **Cosmetic issue in Allure:** every fixture shows an extra `<fixture>::<lambda>` teardown step with
  the *Unknown* status. It is an incompatibility between pytest 9 (which registers an internal finalizer
  for every fixture) and allure-pytest 2.16; test results are not affected.

## License

[Apache License 2.0](LICENSE)
