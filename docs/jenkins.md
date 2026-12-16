# Jenkins: setting it up from scratch

How to rebuild the Jenkins that runs [`Jenkinsfile`](../Jenkinsfile) for this project.
Everything below is taken from the repository and from the configuration of the running instance
(job `Phonebook_Docker_Tests`).

## What it is and why it is local

Jenkins runs in a Docker container on the developer's machine
([`docker-compose.jenkins.yml`](../docker-compose.jenkins.yml), image from
[`Dockerfile.jenkins`](../Dockerfile.jenkins)). Builds run on the controller itself and start the test stack
with `docker compose` through the host Docker socket. GitHub reaches it through an ngrok tunnel.

It is a learning setup, not a production one: see [Known limitations](../README.md#known-limitations).
The main CI is GitHub Actions; Jenkins shows the same suite in a second CI system.

The machine is shared: the same Jenkins also has the job `IlCarro_Docker_Tests` of another project.
That is why the compose commands of the pipeline (`up`, `down -v --remove-orphans`) are limited to this
project's compose project `phonebook-jenkins`, and so is the image cleanup — see
[Build result and cleanup](#build-result-and-cleanup).

## Requirements

- Docker with Docker Compose (Docker Desktop on Windows).
- ngrok account and the `ngrok` CLI — only for the GitHub webhook.
- A Telegram bot token and chat id — required as Jenkins credentials (see [Credentials](#credentials)).
  If notifications are not needed, create the credentials with any values: the build will not fail,
  and the script will print a failed-delivery warning to the build log.

## First start

```bash
docker volume create jenkins_home                       # once per machine
docker compose -f docker-compose.jenkins.yml up -d --build
docker logs jenkins-master                              # the initial admin password is printed here
```

- `jenkins_home` is an **external** volume: compose never creates or deletes it, even with `down -v`.
  Jobs, builds, credentials and plugins survive any rebuild of the container.
- The compose project is `phonebook-jenkins-server`, the container is `jenkins-master`,
  `restart: unless-stopped` brings it back after Docker Desktop restarts.
- The container runs as `root` and mounts `/var/run/docker.sock` — needed to run `docker compose`
  (see the comment in `Dockerfile.jenkins` for why this is acceptable only locally).
- The image adds the Docker CLI with the compose and buildx plugins to `jenkins/jenkins`. It has `sh` (dash)
  and `curl`, but no Python. With buildx compose builds through BuildKit, the same way as locally and in
  GitHub Actions (without it compose falls back to the deprecated classic builder).

Open `http://localhost:8081` (host port; inside the container Jenkins listens on 8080), enter the initial password, install plugins and create the admin user.
The instance has 2 executors (`numExecutors`).

## Plugins

Required by `Jenkinsfile` and the job:

| Plugin (file) | Used for |
|---|---|
| Pipeline (`workflow-aggregator`), Declarative Pipeline (`pipeline-model-definition`) | `pipeline { ... }`, `options`, `parameters`, `post` |
| Git (`git`) | Pipeline script from SCM |
| Credentials Binding (`credentials-binding`), Plain Credentials (`plain-credentials`) | `credentials('TG_BOT_TOKEN')` with Secret text |
| Allure (`allure-jenkins-plugin`) | the `allure([...])` step, report and trend history |
| GitHub (`github`) | the push trigger from the webhook |

The running instance has 93 plugins in total, mostly the suggested set and their dependencies;
besides the ones above it includes, for example, `github-branch-source`, `pipeline-graph-view`, `timestamper`,
`ws-cleanup`, `email-ext`, `build-timeout`, `dark-theme`. They are not needed by this pipeline.

## Allure Commandline

The Allure plugin generates the report with Allure Commandline configured as a Jenkins tool
(Manage Jenkins → Tools → Allure). The running instance has one installation:

- name: `Allure`;
- Install automatically, version policy **Recommended Allure 2** — pinned on purpose, see below.

`Jenkinsfile` does not name an installation (`allure([...])` has no `commandline` argument), so a single
installation is enough. The console of a build shows which version was used: `Using Allure CLI <version>
from installation 'Allure'`. The report is generated in the job workspace (`allure-report`).

### Why Allure 2 is pinned

Jenkins used to run Allure 3, and the switch to Allure 2 in December 2026 was a deliberate move, not a
return to an earlier state. From the builds of `IlCarro_Docker_Tests`:

| Build | When | Console | Result |
|---|---|---|---|
| #36 | before the plugin update | `Using cached Allure 3.16.0 with Node.js 24.14.1` | the allure step worked: Node 24 runs without `libatomic` |
| #37 | after the plugin update | `Installing Allure 3.33.0 with private Node.js 26.14.0` | tests passed, the allure step failed: Node 26 needs `libatomic.so.1`, which is not in the image |
| #38 | policy set to "Recommended Allure 2" | `Installing Allure CLI 2.46.2 from https://repo1.maven.org/...` | green |

Allure 3 runs on a private Node.js that the installer downloads itself; the new installer brings Node.js 26,
and it does not start without `libatomic1` (`Dockerfile.jenkins` installs only `ca-certificates`, `curl`
and the Docker packages). It is the same library that Playwright's Node 26 needed in the test image — see
the `libatomic1` comment in [`Dockerfile`](../Dockerfile). Allure 2 is a Java application and needs no Node.

A side effect of the decision: Jenkins and GitHub Actions are now both on Allure 2 and may differ only in the
patch, so the reports of the two CI systems no longer look different. Where each version is set: Jenkins —
Manage Jenkins → Tools → Allure, the version policy (stored in `jenkins_home`); GitHub Actions — the install
step in [`.github/workflows/tests.yml`](../.github/workflows/tests.yml) (see below).

The installation is part of the Jenkins configuration in `jenkins_home`, not of the repository: after
restoring from a backup or setting Jenkins up from scratch, check the version policy.

GitHub Actions: the `allure-report` job of [`.github/workflows/tests.yml`](../.github/workflows/tests.yml)
installs `allure-commandline` with `npm install -g` (step "Генерируем отчёт"); the version is pinned in
that step. Dependabot does not
see this version — it is updated by hand (see `commands.md`, the Dependabot section). The exact Allure 2
version in Jenkins is whatever the plugin recommends (2.46.2 in build #38) and may move on with the next
plugin update.

### Moving to Allure 3 deliberately

Not on its own and not as a side effect of a plugin update:

1. New builds of the installer bring Node.js 26, which needs `libatomic1`. Add it to the `apt-get install`
   line of `Dockerfile.jenkins` and rebuild the image the way
   described in [Updating Jenkins](#updating-jenkins) (pull request, check of the build log).
2. In Manage Jenkins → Tools → Allure switch the version policy to the recommended Allure 3.
3. Run a check build of both jobs: the allure step must pass and the report must open; look at the trend
   history as well.
4. Update this section. GitHub Actions stays on Allure 2 until its own step is changed, so the reports of the
   two CI systems will look different again.

## Credentials

Two **Secret text** credentials in the global store. Their IDs must match `Jenkinsfile` exactly:

| ID | Value |
|---|---|
| `TG_BOT_TOKEN` | Telegram bot token |
| `TG_CHAT_ID` | Telegram chat id |

Both are referenced in the `environment` block, so they must exist even if notifications are not needed:
without them the build fails at once, before any tests run.
The message is sent by [`ci/notify_telegram.sh`](../ci/notify_telegram.sh), shared with GitHub Actions:
it never fails the build, but a rejected delivery (expired token, wrong chat id) is printed to the build log
as `ВНИМАНИЕ: Telegram: ...` with the HTTP code and Telegram's reason.

The pipeline itself needs no other secrets: tests create their own temporary users, and the build deletes
any old `.env` from the workspace.

## The job

New Item → **Pipeline**, name `Phonebook_Docker_Tests`. Settings of the running job:

| Setting | Value |
|---|---|
| Definition | Pipeline script from SCM |
| SCM | Git, `https://github.com/warmanofmars-star/QA3553_Phonebook` (public, no credentials) |
| Branch | `*/main` |
| Script Path | `Jenkinsfile` |
| Lightweight checkout | on |
| Build trigger | GitHub hook trigger for GITScm polling |

Parameters, build retention (see [Build retention](#build-retention)) and "no concurrent builds" are
declared in `Jenkinsfile` and applied by Jenkins on the first run — do not set them by hand in the job.

## GitHub webhook through ngrok

```bash
ngrok config add-authtoken <token>    # once
ngrok http 8081
```

In the GitHub repository: Settings → Webhooks → Add webhook, **Payload URL** =
`https://<ngrok address>/github-webhook/` (the trailing slash matters), event: push.

Every ngrok account, the free one included, has a permanent dev domain on `ngrok-free.dev`, and
`ngrok http <port>` uses it on every start. So the Payload URL is set once and stays valid after ngrok
restarts.

## Parameters

| Parameter | Values | Meaning |
|---|---|---|
| `BROWSER` | `chrome`, `firefox`, `edge` | browser of the UI tests and the compose profile of the grid node |
| `TEST_MARKER` | pytest `-m` expression, empty = all tests | passed as `PYTEST_ADDOPTS`, not pasted into the command |

Parameters live in `Jenkinsfile`, and Jenkins learns about a change only by running it. The first build
after `parameters` change (and the very first build of a new job) runs with the old values or the defaults;
"Build with Parameters" shows the new ones from the next build on.

## Ports

| Port | What |
|---|---|
| 8081 | Jenkins web UI on the host (`8081:8080`: inside the container Jenkins still listens on 8080); ngrok forwards to it. Not 8080 because that host port is taken by the QA Bookings training stand from the course |
| 50000 | inbound agents (not used: builds run on the controller) |
| 4445 | Selenium Grid hub of a build (`GRID_HOST_PORT` in `Jenkinsfile`), so a build does not clash with a local stack on 4444 |

## Build result and cleanup

- pytest exit code 1 (failed tests) → `UNSTABLE`, any other non-zero code → `FAILURE`.
- `allure-results` are copied out of the test container whatever the result; the Allure plugin keeps the history.
- `post { always }`: Allure report, Telegram notification, then
  `docker compose down -v --remove-orphans` — scoped to the compose project `phonebook-jenkins`
  (`COMPOSE_PROJECT_NAME`), so it never touches Jenkins itself or other projects' containers —
  `docker image prune -f --filter "label=com.docker.compose.project=${COMPOSE_PROJECT_NAME}"` —
  dangling images of this compose project only.

Compose sets the `com.docker.compose.project` label when it builds through buildx, which is why the image
has buildx. On a Docker daemon with the containerd image store a rebuild may leave no dangling images at all;
on the classic overlay2 store it does, so the filtered prune stays as a safeguard.

## Build retention

Build history in `jobs/` of `jenkins_home` grows with every build. The `buildDiscarder(logRotator(...))` line
in the `options` block of [`Jenkinsfile`](../Jenkinsfile) limits it; the numbers are changed there and only there.

- **Kept:** the last `numToKeepStr` builds with their logs and results; the artifacts — the Allure report
  among them — only for the last `artifactNumToKeepStr` of them.
- **Deleted:** older builds as a whole, and the artifacts of kept builds outside the artifact limit
  (the build itself and its log stay, the Allure report link no longer opens).
- **When:** Jenkins applies a new setting at the end of the first build after the change: that build
  deletes everything over the limit at once. Later builds delete one old build each.
- **Irreversible:** deleted builds come back only by restoring a backup of `jenkins_home`
  (see [Restoring from a backup](#restoring-from-a-backup)), which also rolls back everything else in the volume.
- The setting is per job: `IlCarro_Docker_Tests` on the same Jenkins has its own `Jenkinsfile` and is not affected.

## Updating Jenkins

The order: backup → check the archive → core through `FROM` and a pull request → plugins from the UI →
check build of both jobs. Commands are for Windows PowerShell (Docker Desktop); the backup folder is
`C:\backup\jenkins`.

- **Do not update the core with the button in the UI.** It updates Jenkins inside the container only,
  and the next rebuild brings back the version from `Dockerfile.jenkins`.
- **Only forward.** Rolling back with an already upgraded `jenkins_home` may break the configuration.
- **The check build is mandatory.** Jenkins being up says nothing about the jobs: after the December 2026
  update the core and the plugins were fine, and a build still failed at the allure step.
- Dependabot ignores `jenkins/jenkins` on purpose: CI never builds this image, so a green pull request
  would prove nothing. Update and check it locally.

### 1. Backup of `jenkins_home`

Stop Jenkins so the files do not change while they are packed:

```powershell
docker stop jenkins-master
docker run --rm -v jenkins_home:/var/jenkins_home -v C:\backup\jenkins:/backup alpine tar czf /backup/jenkins_home-<date>.tgz -C /var/jenkins_home .
docker start jenkins-master
```

`tar` prints nothing while it works. For reference: the archive was about 3.5 GB and took about 3 minutes.
The backup covers jobs, builds, credentials and plugins — everything lives in the volume.

### 2. Check the archive

```powershell
docker run --rm -v C:\backup\jenkins:/backup alpine sh -c "gzip -t /backup/jenkins_home-<date>.tgz && echo ARCHIVE_OK"
```

No `ARCHIVE_OK` — do not go on with the update.

### 3. Core: the `FROM` tag and a pull request

In a branch, change the tag in the `FROM` line of `Dockerfile.jenkins` (for example
`jenkins/jenkins:<old>-lts-jdk21` → `jenkins/jenkins:<new>-lts-jdk21`). Check `git diff` **before** the
build: only that line should change. Then rebuild:

```powershell
docker compose -f docker-compose.jenkins.yml up -d --build
```

The compose project name `phonebook-jenkins-server` comes from the file itself; `-p phonebook-jenkins-server`
gives the same result. In the build log check that the base image is the new one and that the `apt-get`
layer is **not** `CACHED`: with a new base the Docker CLI layer must be built again.
Merge the change through a pull request (the 2.580.3 update was PR #45); the webhook build on the merge
must pass.

### 4. Plugins from the UI

Manage Jenkins → Plugins → Updates, select the updates, install them with a restart. Plugins live in the
`jenkins_home` volume, not in the image: rebuilding the image neither updates nor rolls them back, and this
step leaves nothing in git.

A plugin update can change defaults of the tools it manages: that is how the Allure plugin moved from
Allure 3.16.0 on Node.js 24 to Allure 3.33.0 on Node.js 26 (see [Why Allure 2 is pinned](#why-allure-2-is-pinned)).

### 5. Check build of both jobs

Run `Phonebook_Docker_Tests` and `IlCarro_Docker_Tests` — both live on this Jenkins. Look at the whole build,
not only the tests: the allure step and the Telegram notification run in `post` and fail separately.
A red build after the update is fixed first (in the UI or with a pull request), then checked with the next build.

### Restoring from a backup

> **Not tested in practice yet.** The steps below follow from how the backup is made; nobody has restored
> this Jenkins from an archive so far.

```powershell
docker stop jenkins-master
docker run --rm -v jenkins_home:/var/jenkins_home alpine sh -c "find /var/jenkins_home -mindepth 1 -delete"
docker run --rm -v jenkins_home:/var/jenkins_home -v C:\backup\jenkins:/backup alpine tar xzf /backup/jenkins_home-<date>.tgz -C /var/jenkins_home
docker start jenkins-master
```

- The second command deletes everything in the volume. Run `gzip -t` on the archive (step 2) **before** it.
- The archive holds the data of the core and the plugins it was made with. To undo a failed update,
  go back to the old `FROM` tag as well (revert the pull request and rebuild), then restore; `up -d --build`
  starts the container, so stop it again before the restore commands. With the new tag Jenkins would simply
  migrate the old data once more.
- After the start check the version policy of Allure in Tools and run the check build of both jobs.
