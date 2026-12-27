// Tests PilotApp and builds its images side by side: Playwright's suite, the frontend's unit suite once
// Playwright's is over, each half of the backend's, and Core's two together, every one in a Kubernetes
// Job of its own, and in the pod the tests of the repository's own scripts, the pilot-sync sidecar's, the
// editors' proxy's and the collector's, and the pilot, pilot-ui, pilot-sync, pilot-collector,
// pilot-codeproxy, pilot-core and pilot-core-ui images, each pushed as dev-<n>. Once all of it is green,
// it moves the images' dev-latest to dev-<n> and pins all but pilot-sync into PilotDeploy's main, which
// Argo CD syncs to pilot-dev.
//
// A push that changed only docs or environment configuration since the last green build has none of
// that to do: its build skips all of it and ends green, and its page says since which build.
//
// Only a build of main builds the images and does what comes after them. A job on another branch runs
// the tests alone: it counts its builds from 1, so its images would write over old dev-<n> of main's.
//
// Unless every test and every image is green, no dev-latest moves and no pin is written, so nothing
// of the build reaches a stage. One that fails later, as it writes its pins, has moved dev-latest.
// The prd pins take effect when PilotApp/Promote-PRD retags the seven images prd-<n> and advances prd.
// pilot-sync, the store environment's sync sidecar, runs in no pod of PilotDeploy's: the dev store
// runs registry:5000/pilot-sync:dev-latest.
//
// Controller config:
//   - Job: PilotApp/Build-Main
//   - SCM: pvginkel/PilotApp, branch main
//   - Script Path: Jenkinsfile

library identifier: 'JenkinsPipelineUtils', changelog: false

/**
 * What scripts/skip-build.py judges a build by, as the JSON it reads: `commit`, the last green
 * build's, null where there is none, and the builds, newest first, from `build` back to the last
 * green one.
 */
@NonCPS
String judged(String commit, build) {
    List<Map<String, Object>> builds = [described(build)]
    def before = build.previousBuild
    while (before != null) {
        builds << described(before)
        before = before.result == 'SUCCESS' ? null : before.previousBuild
    }
    return groovy.json.JsonOutput.toJson([commit: commit, builds: builds])
}

@NonCPS
Map<String, Object> described(build) {
    return [number: build.number, result: build.result, causes: build.buildCauses.collect { it._class }]
}

/**
 * Runs half of the backend's suite in the Job `job`, beside a PostgreSQL of its own.
 *
 * It goes off the Jenkins nodes, so that it takes no CPU from Playwright, and to no node by name:
 * where a node has no room it takes another, Playwright's too, and does not wait. The limit leaves
 * production's pods on a node of three vCPUs a share of them, and the request is small because those
 * pods request none and a larger one would outweigh them. The cluster sets the memory request, from
 * what a Job of the same name used before.
 */
void testBackend(String job, String half) {
    modernApp.testSuites(
        job: job,
        nodes: 'other',
        cpu: [request: '100m', limit: '2400m'],
        install: 'uv sync --locked --no-dev',
        run: 'uv run --no-sync',
        suites: ['backend'],
        services: [
            [name: 'postgres', image: 'postgres:18-trixie', env: [
                POSTGRES_PASSWORD: 'postgres',
            ]],
        ],
        env: [
            STAGE: 'tst',
            // Three processes (pytest-xdist) for the pod's 2.4 cores, at a peak of 3.1 GiB with the
            // database. pytest reads the variable itself, --half with it.
            PYTEST_ADDOPTS: "-n 3 --half ${half}",
        ],
        secrets: [],
    )
}

// Set by the Checkout stage, read by the `when` of the stages after it.
boolean skipped = false
boolean ofMain = false

// Set as the Playwright stage ends, green or red, for the unit suite's, which waits for it.
boolean playwrightOver = false

pipeline {
    agent {
        kubernetes {
            inheritFrom 'jenkins-agent kaniko'
            yamlMergeStrategy merge()
            // golang runs the image this environment's `go` tool runs (.kubecoder/config.yaml), so a
            // failure of the sidecar's or the editors' proxy's tests here is one there too.
            // modern-app-toolchain, the validation Jobs' image, runs the collector's and the root's.
            yaml podYaml(templates: ['k8s', 'modern-app-toolchain'], images: [
                [image: 'registry:5000/kube-coder-go-toolchain:latest', name: 'golang'],
            ])
        }
    }

    options {
        disableConcurrentBuilds(abortPrevious: true)
        skipDefaultCheckout()
        timeout(time: 60, unit: 'MINUTES')
        timestamps()
    }

    triggers {
        githubPush()
    }

    stages {
        stage('Checkout') {
            steps {
                script {
                    Map checkedOut = checkout scm
                    // The job's branch, as its checkout names it. `when { branch 'main' }` reads
                    // BRANCH_NAME, which only a multibranch job has, so here it would hold for no
                    // build, main's included.
                    ofMain = checkedOut.GIT_BRANCH == 'origin/main'
                    if (!ofMain) {
                        currentBuild.description = "Tests alone, no image and no pin: a build of ${checkedOut.GIT_BRANCH}"
                        echo currentBuild.description
                    }
                    String lastGreen = checkedOut.GIT_PREVIOUS_SUCCESSFUL_COMMIT
                    String builds = "${env.WORKSPACE_TMP}/builds.json"
                    writeFile file: builds, text: judged(lastGreen, currentBuild), encoding: 'UTF-8'
                    // The judgment is a script so that the root's suite tests it.
                    container('modern-app-toolchain') {
                        String skip = sh(script: "scripts/skip-build.py '${builds}'", returnStdout: true).trim()
                        if (skip) {
                            skipped = true
                            currentBuild.description = skip
                            echo skip
                        }
                    }
                }
                // Each frontend's build names the commit it was made from, and neither the suite's tree
                // (modernApp.testSuites leaves out .git) nor the image's build context holds .git to
                // read it from (vite-build-commit.ts of today's app, vite.config.ts of Core's).
                sh '''
                    git rev-parse HEAD > apps/projects/frontend/git-rev
                    cp apps/projects/frontend/git-rev apps/core/frontend/git-rev
                '''
                // apps/projects/frontend/openapi-cache links to ../backend/openapi-cache, outside the pilot-ui
                // image's build context, where the link would dangle in the image. The copy is made
                // here and not in that image's stage, beside which the suites take the tree.
                sh '''
                    test -f apps/projects/backend/openapi-cache/openapi.json
                    rm apps/projects/frontend/openapi-cache
                    cp -r apps/projects/backend/openapi-cache apps/projects/frontend/openapi-cache
                '''
            }
        }

        // Every worker of the browser suite runs the editors' proxy and the fake editor, and its Job's
        // image has no Go to build them with: they go to it with the tree.
        stage('Build codeproxy') {
            when {
                expression { !skipped }
            }
            steps {
                container('golang') {
                    sh 'apps/projects/codeproxy/scripts/build.sh'
                }
            }
        }

        // None of these stages needs another's result, so they all start at once, and the unit suite's
        // then waits for Playwright's to end. A red one stops no other (no failFast), so that a build's
        // page names the failures of them all.
        //
        // Nothing writes into the tree from here on, since modernApp.testSuites tars it as it starts
        // and tar fails on a directory that changes while it reads it. Where a stage goes:
        //   - One that makes a part of the tree a suite runs on comes before this one, and has its
        //     `when`, as every stage after Checkout has, so that a skipped build does none of it.
        //   - Another Job of tests is another stage here, its `job` a name of its own.
        //   - A test in the pod is a stage here. It changes directory with a `cd`: dir('x') keeps
        //     its control files in x@tmp, in the tree.
        //   - An image is a stage of Build images, pushed as dev-<n> alone. Move dev-latest tags
        //     moves its dev-latest, and Write image pins writes its pin.
        stage('Test and build images') {
            when {
                expression { !skipped }
            }
            parallel {
                // Playwright, on the Jenkins nodes, for the cores its four workers keep busy. Its CPU
                // request holds its share of them against the pod's own tests and image builds.
                stage('Test frontend') {
                    steps {
                        script {
                            try {
                                modernApp.testSuites(
                                    job: 'pilot-frontend-validation',
                                    nodes: 'jenkins',
                                    cpu: [request: '1', limit: null],
                                    install: 'uv sync --locked --no-dev',
                                    run: 'uv run --no-sync',
                                    suites: ['frontend'],
                                    // This Job, the backend's two and Core's have a PostgreSQL each to
                                    // create and drop their databases on, at the default
                                    // TEST_DATABASE_ADMIN_URL, Playwright's for the backend it boots per
                                    // worker. It starts with the suite, so the suite runner waits for it
                                    // (the backend's scripts/wait-for-services.py). Its major version is
                                    // production's, in all four.
                                    services: [
                                        [name: 'postgres', image: 'postgres:18-trixie', env: [
                                            POSTGRES_PASSWORD: 'postgres',
                                        ]],
                                    ],
                                    env: [
                                        // CI is the tst tier; under testing STAGE would default to
                                        // local-tst.
                                        STAGE: 'tst',
                                        // The library fixes run-suite's flags, so what they leave out goes
                                        // in here: the suite runner's pnpm store cache (--build-cache) and
                                        // Playwright's workers (--workers), four as `kc project test` has.
                                        BUILD_CACHE: 'true',
                                        PLAYWRIGHT_WORKERS: '4',
                                    ],
                                    secrets: [],
                                )
                            } finally {
                                playwrightOver = true
                            }
                        }
                    }
                }

                // The frontend's unit tests, in Node and in headless Chromium, on the config's four
                // workers. They have no backend and no database, so the Job has no service. It starts once
                // Playwright's stage is over, green or red, and has the node nearly to itself: beside
                // Playwright on a busy host its tests got so little CPU that some ran into their 15 s. The
                // wait is in this stage, since a stage after Playwright's in a `stages` of the two would be
                // skipped by a red one. So the stage's time has the wait in it. The limit leaves two of the
                // node's eight cores to production's pods there.
                stage('Test frontend-unit') {
                    steps {
                        script {
                            waitUntil(quiet: true) { playwrightOver }
                            modernApp.testSuites(
                                job: 'pilot-frontend-unit-validation',
                                nodes: 'jenkins',
                                cpu: [request: '1', limit: '6'],
                                install: 'uv sync --locked --no-dev',
                                run: 'uv run --no-sync',
                                suites: ['frontend-unit'],
                                services: [],
                                env: [
                                    BUILD_CACHE: 'true',
                                ],
                                secrets: [],
                            )
                        }
                    }
                }

                // The backend's suite in its two halves, which take about as long as each other. Every
                // test is in exactly one, by its name (apps/projects/backend/tests/support/halves.py).
                stage('Test backend (1 of 2)') {
                    steps {
                        script {
                            testBackend('pilot-backend-validation', '1/2')
                        }
                    }
                }

                stage('Test backend (2 of 2)') {
                    steps {
                        script {
                            testBackend('pilot-backend-2-validation', '2/2')
                        }
                    }
                }

                // Core's backend's suite and its frontend's, in one Job, since they are over in a minute
                // or two. It goes off the Jenkins nodes for the reason the backend's halves do. Beside one
                // of them on a node of three vCPUs it takes from the share that production's pods have
                // there, so its limit is one core, which is enough for it.
                stage('Test core') {
                    steps {
                        script {
                            modernApp.testSuites(
                                job: 'pilot-core-validation',
                                nodes: 'other',
                                cpu: [request: '100m', limit: '1'],
                                install: 'uv sync --locked --no-dev',
                                run: 'uv run --no-sync',
                                suites: ['core-backend', 'core-frontend'],
                                services: [
                                    [name: 'postgres', image: 'postgres:18-trixie', env: [
                                        POSTGRES_PASSWORD: 'postgres',
                                    ]],
                                ],
                                env: [
                                    STAGE: 'tst',
                                    BUILD_CACHE: 'true',
                                ],
                                secrets: [],
                            )
                        }
                    }
                }

                // The sidecar's tests are no suite of a validation Job, whose image has no Go.
                stage('Test sidecar') {
                    steps {
                        container('golang') {
                            sh '''
                                cd apps/projects/sidecar
                                go vet ./...
                                go test -race ./...
                            '''
                        }
                    }
                }

                // The editors' proxy's tests need Go too: the browser suite only runs the program they
                // test.
                stage('Test codeproxy') {
                    steps {
                        container('golang') {
                            sh '''
                                cd apps/projects/codeproxy
                                go vet ./...
                                go test -race ./...
                            '''
                        }
                    }
                }

                // The collector's tests are no suite of a validation Job either: run-suite runs those of
                // the apps' backends and frontends alone. They need no service. The walk's proof against
                // Pilot's routes is the backend suite's (apps/projects/backend/tests/collector). The environment is
                // made outside the tree, and pytest writes no bytecode and no cache into it.
                stage('Test collector') {
                    steps {
                        container('modern-app-toolchain') {
                            withEnv(['UV_PROJECT_ENVIRONMENT=/tmp/collector-venv', 'PYTHONDONTWRITEBYTECODE=1']) {
                                sh '''
                                    cd apps/projects/collector
                                    uv sync --locked
                                    uv run --no-sync pytest -p no:cacheprovider
                                '''
                            }
                        }
                    }
                }

                // The tests of the repository's own scripts, settings and pipeline (scripts/tests). They
                // are no suite of a validation Job: those install the root without its dev group, which
                // these run on, and have a tree without .git. They need no service, and leave the tree
                // as the collector's do.
                stage('Test root') {
                    steps {
                        container('modern-app-toolchain') {
                            withEnv(['UV_PROJECT_ENVIRONMENT=/tmp/root-venv', 'PYTHONDONTWRITEBYTECODE=1']) {
                                sh '''
                                    uv sync --locked
                                    uv run --no-sync pytest -p no:cacheprovider
                                '''
                            }
                        }
                    }
                }

                // One after another, in the pod's one kaniko container, so a red one skips those
                // after it.
                stage('Build images') {
                    when {
                        expression { ofMain }
                    }
                    stages {
                        stage('Build pilot image') {
                            steps {
                                container('kaniko') {
                                    script {
                                        helmCharts.kaniko2(
                                            dockerfile: 'apps/projects/backend/Dockerfile',
                                            context: 'apps/projects/backend',
                                            destinations: ["registry:5000/pilot:dev-${currentBuild.number}"],
                                            trackingTag: 'dev-latest',
                                        )
                                    }
                                }
                            }
                        }

                        stage('Build pilot-ui image') {
                            steps {
                                container('kaniko') {
                                    script {
                                        helmCharts.kaniko2(
                                            dockerfile: 'apps/projects/frontend/Dockerfile',
                                            context: 'apps/projects/frontend',
                                            destinations: ["registry:5000/pilot-ui:dev-${currentBuild.number}"],
                                            trackingTag: 'dev-latest',
                                        )
                                    }
                                }
                            }
                        }

                        stage('Build pilot-sync image') {
                            steps {
                                container('kaniko') {
                                    script {
                                        helmCharts.kaniko2(
                                            dockerfile: 'apps/projects/sidecar/Dockerfile',
                                            context: 'apps/projects/sidecar',
                                            destinations: ["registry:5000/pilot-sync:dev-${currentBuild.number}"],
                                            trackingTag: 'dev-latest',
                                        )
                                    }
                                }
                            }
                        }

                        // The context is the repository's root: the collector takes packages by
                        // path from apps/projects/backend/packages, and the root's .dockerignore keeps the
                        // context to what the image copies.
                        stage('Build pilot-collector image') {
                            steps {
                                container('kaniko') {
                                    script {
                                        helmCharts.kaniko2(
                                            dockerfile: 'apps/projects/collector/Dockerfile',
                                            context: '.',
                                            destinations: ["registry:5000/pilot-collector:dev-${currentBuild.number}"],
                                            trackingTag: 'dev-latest',
                                        )
                                    }
                                }
                            }
                        }

                        stage('Build pilot-codeproxy image') {
                            steps {
                                container('kaniko') {
                                    script {
                                        helmCharts.kaniko2(
                                            dockerfile: 'apps/projects/codeproxy/Dockerfile',
                                            context: 'apps/projects/codeproxy',
                                            destinations: ["registry:5000/pilot-codeproxy:dev-${currentBuild.number}"],
                                            trackingTag: 'dev-latest',
                                        )
                                    }
                                }
                            }
                        }

                        // The context of Core's two is the repository's root, so that each can take a
                        // library of the top-level libs/. Its Dockerfile.dockerignore, beside its
                        // Dockerfile, keeps the context to what it copies: kaniko takes that before the
                        // root's.
                        stage('Build pilot-core image') {
                            steps {
                                container('kaniko') {
                                    script {
                                        helmCharts.kaniko2(
                                            dockerfile: 'apps/core/backend/Dockerfile',
                                            context: '.',
                                            destinations: ["registry:5000/pilot-core:dev-${currentBuild.number}"],
                                            trackingTag: 'dev-latest',
                                        )
                                    }
                                }
                            }
                        }

                        stage('Build pilot-core-ui image') {
                            steps {
                                container('kaniko') {
                                    script {
                                        helmCharts.kaniko2(
                                            dockerfile: 'apps/core/frontend/Dockerfile',
                                            context: '.',
                                            destinations: ["registry:5000/pilot-core-ui:dev-${currentBuild.number}"],
                                            trackingTag: 'dev-latest',
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        // Only once all of it is green: the dev store pulls pilot-sync:dev-latest at its next start,
        // so a red build leaves every dev-latest at the last green build's image.
        stage('Move dev-latest tags') {
            when {
                expression { ofMain && !skipped }
            }
            steps {
                container('k8s') {
                    sh """
                        set -eu
                        for image in pilot pilot-ui pilot-sync pilot-collector pilot-codeproxy pilot-core pilot-core-ui; do
                            crane --insecure tag "registry:5000/\$image:dev-${currentBuild.number}" dev-latest
                        done
                    """
                }
            }
        }

        // One commit on PilotDeploy's main pins both stages: Argo CD syncs pilot-dev from main, so
        // the commit rolls dev, and pilot-prd follows prd, which only PilotApp/Promote-PRD moves to a
        // commit of main, so the prd pins are written now for the promotion to release.
        stage('Write image pins') {
            when {
                expression { ofMain && !skipped }
            }
            steps {
                container('k8s') {
                    script {
                        String n = "${currentBuild.number}"
                        cicd.writeVersionPins(repo: 'pvginkel/PilotDeploy', pins: [
                            'config/dev/values.yaml': [
                                'images.pilot': ":dev-${n}",
                                'images.pilotUI': ":dev-${n}",
                                'images.collector': ":dev-${n}",
                                'images.codeproxy': ":dev-${n}",
                                'images.core': ":dev-${n}",
                                'images.coreUI': ":dev-${n}",
                            ],
                            'config/prd/values.yaml': [
                                'images.pilot': ":prd-${n}",
                                'images.pilotUI': ":prd-${n}",
                                'images.collector': ":prd-${n}",
                                'images.codeproxy': ":prd-${n}",
                                'images.core': ":prd-${n}",
                                'images.coreUI': ":prd-${n}",
                            ],
                        ])
                    }
                }
            }
        }
    }
}
