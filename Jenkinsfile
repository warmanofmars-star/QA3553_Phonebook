pipeline {
    agent any

    // ==========================================
    // 1. ОБЩИЕ НАСТРОЙКИ СБОРКИ
    // ==========================================
    options {
        timeout(time: 30, unit: 'MINUTES')               // зависший Grid не повесит сборку навсегда
        buildDiscarder(logRotator(numToKeepStr: '20', artifactNumToKeepStr: '10'))   // история не копится на диске; Allure-отчёт — только у самых свежих сборок, у старых удаляется
        disableConcurrentBuilds()                        // две сборки в одном workspace мешали бы друг другу
    }

    // ==========================================
    // 2. ПАРАМЕТРЫ ЗАПУСКА ("Собрать с параметрами")
    // ==========================================
    parameters {
        choice(name: 'BROWSER', choices: ['chrome', 'firefox', 'edge'], description: 'Браузер для UI-тестов')
        string(name: 'TEST_MARKER', defaultValue: '', description: 'Маркеры pytest: smoke, api, "api and security"... Пусто — все тесты')
    }

    // ==========================================
    // 3. ПЕРЕМЕННЫЕ ОКРУЖЕНИЯ
    // ==========================================
    environment {
        // Секреты из хранилища Jenkins (Manage Jenkins -> Credentials)
        TG_BOT_TOKEN = credentials('TG_BOT_TOKEN')
        TG_CHAT_ID   = credentials('TG_CHAT_ID')
        // Явное имя проекта Docker Compose: контейнеры, сети и тома этой сборки
        // не пересекаются с локальными запусками docker compose на той же машине
        COMPOSE_PROJECT_NAME = 'phonebook-jenkins'
        // Какие узлы браузеров запускает compose (у каждого узла свой профиль).
        // Задаётся здесь, а не в withEnv этапа: так профиль виден и при запуске тестов,
        // и при уборке в post — иначе docker compose down не увидел бы узлы браузера
        COMPOSE_PROFILES = "${params.BROWSER}"
        // Хаб Grid публикуется на порт хоста 4445, а не 4444: иначе сборка и локальный
        // стенд (docker compose up на той же машине) роняли друг друга занятым портом.
        // Тесты ходят к хабу внутри compose-сети (selenium-hub:4444), им это не мешает
        GRID_HOST_PORT = '4445'
    }

    // ==========================================
    // 4. ЭТАПЫ
    // ==========================================
    stages {
        // Образы готовятся ДО тестов и отдельно от них. Раньше их скачивал и собирал сам
        // `docker compose up --build`: обрыв сети при скачивании образа Selenium (сборки #88, #89)
        // давал код выхода 1 — тот же, что у упавших тестов, — и сборка становилась UNSTABLE
        // «Есть упавшие тесты», хотя ни один тест не запускался. Здесь сбой — сразу FAILURE
        // с причиной, а стадия тестов не начинается.
        stage('Prepare images') {
            steps {
                script {
                    // Workspace Jenkins сохраняется между сборками: убираем результаты прошлой
                    // сборки и старый .env (раньше в него писались логин и пароль — тестам он больше не нужен).
                    // Убираем до всего остального: результаты прошлой сборки не должны попасть в подсчёт этой
                    sh 'rm -rf allure-results .env && mkdir -p allure-results'

                    // Остатки прошлой сборки, если её оборвали до post (перезапуск Jenkins или Docker):
                    // её остановленный контейнер qa-framework с её allure-results внутри и занятый порт хаба.
                    // Обычно post уже убрал всё, и команда ничего не делает
                    sh 'docker compose down -v --remove-orphans || true'

                    // Только образы, которые скачиваются: хаб и узел выбранного браузера (имя сервиса
                    // узла совпадает с параметром BROWSER). qa-framework собирается, а не скачивается.
                    // --policy missing: качать только отсутствующие — как делал `up`; закреплённый
                    // тег уже скачанного образа не меняется, лишний поход в реестр — лишний шанс сбоя
                    for (String service : ['selenium-hub', params.BROWSER]) {
                        if (!retryWithPause("Скачивание образа сервиса ${service}",
                                "docker compose pull --policy missing ${service}")) {
                            failBuild("не скачан образ сервиса ${service} после ${IMAGE_ATTEMPTS} попыток " +
                                    '(сеть или реестр Docker недоступны) — тесты не запускались')
                        }
                    }

                    if (!retryWithPause('Сборка образа тестов', 'docker compose build qa-framework')) {
                        failBuild("не собран образ тестов (qa-framework) после ${IMAGE_ATTEMPTS} попыток " +
                                '(сеть, базовый образ или зависимости — смотри лог стадии Prepare images) — тесты не запускались')
                    }
                }
            }
        }

        stage('Run tests in Docker') {
            steps {
                script {
                    // Параметры передаются в контейнер через переменные окружения
                    // (см. блок environment сервиса qa-framework в docker-compose.yml).
                    // PYTEST_ADDOPTS pytest дочитывает сам — маркер не вклеивается в текст команды
                    def marker = params.TEST_MARKER?.trim()
                    def pytestAddopts = marker ? "-m \"${marker}\"" : ''

                    int exitCode = 0
                    withEnv(["BROWSER=${params.BROWSER}", "PYTEST_ADDOPTS=${pytestAddopts}"]) {
                        // --no-build, --pull never: образы уже подготовлены стадией выше. Сбой сети
                        // здесь больше не может выдать себя за упавшие тесты: если образа нет, up
                        // падает сразу, без результатов, — и это FAILURE (см. judgeTests).
                        // --force-recreate: контейнеры создаются заново, а не перезапускаются старые
                        // остановленные — в старом qa-framework лежали бы результаты прошлого прогона.
                        // Страховка к down в стадии образов.
                        // returnStatus: не прерываем pipeline сразу — сначала заберём результаты
                        exitCode = sh(script: 'docker compose up --no-build --pull never --force-recreate --exit-code-from qa-framework',
                                returnStatus: true)
                    }

                    // Результаты забираем ВСЕГДА — отчёт нужнее всего именно при упавших тестах.
                    // Контейнер остановлен, но не удалён: docker cp работает и с остановленным.
                    // Неудача здесь сборку не роняет — её покажет подсчёт результатов ниже
                    // (раньше `|| true` молча глотал отсутствие контейнера)
                    sh '''
                        id="$(docker compose ps -a -q qa-framework)"
                        if [ -n "$id" ]; then
                            docker cp "$id":/app/allure-results/. ./allure-results/ || echo "Результаты из контейнера забрать не удалось"
                        else
                            echo "Контейнер qa-framework не найден — результатов нет"
                        fi
                    '''

                    judgeTests(exitCode, countResults())
                }
            }
        }
    }

    // ==========================================
    // 5. ПОСЛЕ ЛЮБОГО ИСХОДА
    // ==========================================
    post {
        always {
            script {
                int results = countResults()
                boolean reportPublished = false

                if (results > 0) {
                    // Сбой отчёта не должен оборвать post: без try уведомление и уборка ниже
                    // не выполнились бы, и стенд этой сборки остался бы висеть до следующей
                    try {
                        // environment.properties пишет сам фреймворк (conftest.py) — дополняем его
                        // данными о сборке, а не перезаписываем, как раньше
                        sh '''
                            echo "CI=Jenkins" >> allure-results/environment.properties
                            echo "Build=${BUILD_NUMBER}" >> allure-results/environment.properties
                        '''

                        // Плагин Allure сам хранит историю сборок — график трендов строится автоматически
                        allure([
                            includeProperties: false,
                            jdk: '',
                            properties: [],
                            reportBuildPolicy: 'ALWAYS',
                            results: [[path: 'allure-results']]
                        ])
                        reportPublished = true
                    } catch (org.jenkinsci.plugins.workflow.steps.FlowInterruptedException e) {
                        // Сборку остановили (вручную или timeout) во время отчёта: это не сбой отчёта.
                        // Статус ABORTED ставим сами — исключение дальше не идёт, чтобы уборка выполнилась
                        echo 'Сборку остановили во время формирования Allure-отчёта'
                        currentBuild.result = 'ABORTED'
                    } catch (Exception e) {
                        echo "Allure-отчёт сформировать не удалось: ${e}"
                        // Первая причина важнее: если сборка уже упала по своей причине, её не перетираем.
                        // currentBuild.result только ухудшается — FAILURE поверх FAILURE ничего не меняет
                        if (!env.FAIL_REASON) {
                            env.FAIL_REASON = 'не удалось сформировать Allure-отчёт — смотри лог'
                        }
                        currentBuild.result = 'FAILURE'
                    }
                } else {
                    // Пустой отчёт («0 тестов») выглядит как отчёт и сбивает с толку, а в истории
                    // трендов становится точкой-провалом. Без результатов отчёта нет вовсе
                    echo 'Файлов результатов нет — Allure-отчёт не публикуется'
                }

                def status = currentBuild.currentResult   // SUCCESS / UNSTABLE / FAILURE / ABORTED
                // UNSTABLE ставит только judgeTests и только при реально упавших тестах
                // (код 1 и есть результаты), поэтому 🟡 — это всегда упавшие тесты
                def icon = [SUCCESS: '✅', UNSTABLE: '🟡', FAILURE: '🔴'].get(status, '⚪')
                def report = reportPublished ? "${env.BUILD_URL}allure/" : 'отчёта нет'
                def text = """${icon} Phonebook — Jenkins
Сборка: ${env.JOB_NAME} #${env.BUILD_NUMBER}
Браузер: ${params.BROWSER}
Маркеры: ${params.TEST_MARKER ?: 'все тесты'}
Статус: ${status}
Отчёт: ${report}"""
                // Причину ставит failBuild. Её нет, если сборку уронило что-то другое
                // (исключение в шаге, ошибка Jenkins) — тогда честно говорим, где искать
                def reason = status == 'FAILURE' ? (env.FAIL_REASON ?: 'не определена — смотри лог сборки') : ''

                // Текст передаём через переменные окружения, а не вклеиваем в команду sh.
                // Отправляет общий с GitHub Actions скрипт: сборку он не роняет, но отказ
                // Telegram (протухший токен, неверный chat_id) печатает в лог с причиной.
                // TG_REASON скрипт добавляет строкой «Причина: …», пустой — пропускает.
                // Вызов через `sh <файл>`: бит исполнения не нужен (репозиторий правится на Windows)
                withEnv(["TG_TEXT=${text}", "TG_REASON=${reason}"]) {
                    sh 'sh ci/notify_telegram.sh'
                }
            }

            // Уборка. Благодаря COMPOSE_PROJECT_NAME --remove-orphans трогает
            // только контейнеры этой сборки, но не сам Jenkins
            sh 'docker compose down -v --remove-orphans || true'
            // Только висячие образы своего compose-проекта: машина общая (на ней и IlCarro),
            // а prune без фильтра удалил бы чужие. Метку com.docker.compose.project ставит
            // compose при сборке через buildx. На containerd-хранилище висячих может не быть
            // вовсе, но на overlay2 они остаются — фильтр оставляем как страховку.
            sh 'docker image prune -f --filter "label=com.docker.compose.project=${COMPOSE_PROJECT_NAME}" || true'
        }
    }
}

// ==========================================
// 6. ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
// ==========================================

// Попыток скачать или собрать образ и пауза между ними
@groovy.transform.Field int IMAGE_ATTEMPTS = 3
@groovy.transform.Field int IMAGE_RETRY_PAUSE_SECONDS = 30

/**
 * Выполняет команду до IMAGE_ATTEMPTS раз; true — если хоть одна попытка удалась.
 * Пауза между попытками нужна потому, что обрыв сети или отказ реестра (в том числе лимит
 * запросов Docker Hub) не проходят за доли секунды: мгновенный повтор почти наверняка
 * упрётся в тот же сбой и потратит все попытки впустую.
 */
boolean retryWithPause(String what, String command) {
    for (int attempt = 1; attempt <= IMAGE_ATTEMPTS; attempt++) {
        if (sh(script: command, returnStatus: true) == 0) {
            return true
        }
        if (attempt < IMAGE_ATTEMPTS) {
            echo "${what}: попытка ${attempt} из ${IMAGE_ATTEMPTS} не удалась, повтор через ${IMAGE_RETRY_PAUSE_SECONDS} с"
            sleep(time: IMAGE_RETRY_PAUSE_SECONDS, unit: 'SECONDS')
        }
    }
    echo "${what}: все ${IMAGE_ATTEMPTS} попытки не удались"
    return false
}

/**
 * Роняет сборку (FAILURE) и запоминает причину для уведомления в Telegram.
 * env.FAIL_REASON переживает error() и доступен в post.
 */
void failBuild(String reason) {
    env.FAIL_REASON = reason
    error(reason)
}

/** Сколько тестов оставили результат: по одному *-result.json на тест (вложения и контейнеры — другие файлы). */
int countResults() {
    return Integer.parseInt(sh(
            script: "find allure-results -maxdepth 1 -name '*-result.json' 2>/dev/null | wc -l",
            returnStdout: true).trim())
}

/**
 * Переводит код выхода и число результатов в статус сборки.
 * Код 1 бывает и у pytest (упавшие тесты), и у docker compose (не запустился стенд) — различить
 * их можно только по результатам: без них тестов не было, и это сбой инфраструктуры, а не тестов.
 * По соглашению Jenkins: упавшие тесты = UNSTABLE (жёлтая), сломанная сборка = FAILURE (красная).
 */
void judgeTests(int exitCode, int results) {
    echo "Код выхода: ${exitCode}, файлов результатов: ${results}"
    if (exitCode == 5) {
        // Код 5 pytest — ни одного теста не отобрано; как и раньше, это FAILURE
        failBuild("pytest не отобрал ни одного теста (код 5) — проверь TEST_MARKER")
    } else if (results == 0) {
        // В том числе код 0 без результатов: тесты «прошли», но подтвердить это нечем
        failBuild("тесты не запускались или их результаты не забраны (код выхода ${exitCode}, " +
                'файлов результатов 0) — смотри лог стадии Run tests in Docker')
    } else if (exitCode == 1) {
        unstable('Есть упавшие тесты — смотри Allure Report')
    } else if (exitCode != 0) {
        failBuild("сбой запуска тестов (код выхода ${exitCode}, файлов результатов ${results}) — " +
                'смотри лог стадии Run tests in Docker')
    }
}
