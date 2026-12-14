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
(Manage Jenkins → Tools → Allure Commandline installations). The running instance has one installation:

- name: `Allure`;
- installed automatically by the plugin's managed installer, version policy `recommended-3`
  (plugin version 3.0.0).

`Jenkinsfile` does not name an installation (`allure([...])` has no `commandline` argument), so a single
installation is enough.

The console of a build shows `Using Allure CLI 3.16.0 from installation 'Allure'`: Jenkins uses Allure 3,
while GitHub Actions uses Allure 2.46.1, so the reports of the two CI systems look different.
The report is generated in the job workspace (`allure-report`).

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

Parameters, build retention (20 builds) and "no concurrent builds" are declared in `Jenkinsfile`
and applied by Jenkins on the first run — do not set them by hand in the job.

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

## Updating Jenkins

Change the tag in the `FROM` line of `Dockerfile.jenkins` and rebuild:

```bash
docker compose -f docker-compose.jenkins.yml up -d --build
```

- Do not use the "update automatically" button in the UI: it updates Jenkins inside the container only,
  and the next rebuild brings back the version from `Dockerfile.jenkins`.
- Only forward: rolling back with an already upgraded `jenkins_home` may break the configuration.
- Dependabot ignores `jenkins/jenkins` on purpose: CI never builds this image, so a green pull request
  would prove nothing. Update and check it locally.
