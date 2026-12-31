// Tests PilotApp and builds its images side by side, in parts. Each group of components in
// .kubecoder/project.yaml has one, by the word before the colon in their names, but the docs', and the
// root has one:
//   - Projects': Playwright's suite, the frontend's unit suite once Playwright's is over, and each half
//     of the backend's, every one in a Kubernetes Job of its own; in the pod the tests of the pilot-sync
//     sidecar, the editors' proxy and the collector; and the pilot, pilot-ui, pilot-sync,
//     pilot-collector and pilot-codeproxy images.
//   - Core's: its three suites in one Job, and the pilot-core and pilot-core-ui images.
//   - The MCP server's: its suite, which runs the backends of both apps, in a Job, and the pilot-tools
//     image.
//   - Core's libraries' and Projects': in the pod, the tests of the client package of each, those of
//     pilot-core-frame, Core's too, in a Job, and no image.
//   - Agents' libraries': the tests of pilot-agents-ui in a Job, and no image.
//   - The root's: in the pod, the tests of the repository's own scripts and those of pilot-dsl and
//     pilot-scenario, and in a Job each those of pilot-platform and pilot-ui, the other libraries in
//     libs/, and those of the moves of data in moves/.
//
// A part runs, whole, where something of it changed since the last green build, or a library that it
// uses, and the build's page says which ones did and why. Any other build than a push's runs them all.
// A push that changed only docs or environment configuration runs none: its build skips all there is
// after the checkout and ends green, and its page says since which build.
//
// Each image is pushed as dev-<n>. Once all that ran is green, the build tags the images of a part that
// did not run dev-<n> too, moves every image's dev-latest to dev-<n> and pins all but pilot-sync into
// PilotDeploy's main, which Argo CD syncs to pilot-dev.
//
// Only a build of main builds the images and does what comes after them. A job on another branch runs
// the tests alone: it counts its builds from 1, so its images would write over old dev-<n> of main's.
//
// Unless every test and every image is green, no image is tagged again, no dev-latest moves and no pin
// is written, so nothing of the build reaches a stage. One that fails later, as it writes its pins, has
// moved dev-latest. The prd pins take effect when PilotApp/Promote-PRD retags the eight images prd-<n>
// and advances prd. pilot-sync, the store environment's sync sidecar, runs in no pod of PilotDeploy's:
// the dev store runs registry:5000/pilot-sync:dev-latest.
//
// Controller config:
//   - Job: PilotApp/Build-Main
//   - SCM: pvginkel/PilotApp, branch main
//   - Script Path: Jenkinsfile

library identifier: 'JenkinsPipelineUtils', changelog: false

/**
 * The job's builds, newest first, from `build` back to the last green one that did its work, whose
 * images are those of a part that does not run. One that skipped its work has none, and its
 * description says so.
 */
@NonCPS
List<Map<String, Object>> buildsSinceImages(build) {
    List<Map<String, Object>> builds = [described(build)]
    def before = build.previousBuild
    while (before != null) {
        builds << described(before)
        boolean skipped = (before.description ?: '').startsWith('Skipped:')
        before = before.result == 'SUCCESS' && !skipped ? null : before.previousBuild
    }
    return builds
}

@NonCPS
Map<String, Object> described(build) {
    return [
        number: build.number,
        result: build.result,
        description: build.description,
        causes: build.buildCauses.collect { it._class },
    ]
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
            // Three processes (pytest-xdist) for the pod's 2.4 cores, at a peak of 2.5 GiB with the
            // database and with the Core that each runs for the tests that need somebody signed in.
            // pytest reads the variable itself, --half with it.
            PYTEST_ADDOPTS: "-n 3 --half ${half}",
        ],
        secrets: [],
    )
}

/**
 * Builds an image in the pod's kaniko container, by the arguments of the library's kaniko2.
 *
 * Every image is built in that one container, where kaniko copies the Dockerfile.dockerignore beside an
 * image's Dockerfile to /kaniko and leaves it. An image with none there would go by the one left, and not
 * by the .dockerignore of its own context.
 */
void buildImage(Map args) {
    sh 'rm -f /kaniko/Dockerfile.dockerignore'
    helmCharts.kaniko2(args)
}

// The parts but the root's, each with its images: a group of components in .kubecoder/project.yaml by its
// name, which for an app is its folder in apps/. A group that has no image has an empty list. An image is
// built from what is in its app's folder and in the libraries that the app uses, since only a change
// there has it built again (scripts/check-app-imports.py).
Map<String, List<String>> parts = [
    projects: ['pilot', 'pilot-ui', 'pilot-sync', 'pilot-collector', 'pilot-codeproxy'],
    core: ['pilot-core', 'pilot-core-ui'],
    mcp: ['pilot-tools'],
    'core-libs': [],
    'projects-libs': [],
    'agents-libs': [],
]
String images = parts.values().sum().join(' ')

// Set by the Checkout stage, read by the stages after it. `plan` is scripts/build-parts.py's: `parts`,
// those that run, a group or 'root' each, and none where the build skips its work; `again`, the
// images to tag again; and `of`, the number of the build that they are of.
Map<String, Object> plan = [:]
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
            // modern-app-toolchain, the validation Jobs' image, runs the collector's, the client
            // packages', the root's and those of two libraries.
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
                    List<Map<String, Object>> builds = buildsSinceImages(currentBuild)
                    List<String> missing = null
                    if (ofMain) {
                        container('k8s') {
                            missing = sh(returnStdout: true, script: """
                                for image in ${images}; do
                                    crane --insecure digest "registry:5000/\$image:dev-${builds.last().number}" >/dev/null ||
                                        echo "\$image"
                                done
                            """).tokenize()
                        }
                    }
                    String judged = "${env.WORKSPACE_TMP}/judged.json"
                    writeFile file: judged, encoding: 'UTF-8', text: groovy.json.JsonOutput.toJson([
                        commit: checkedOut.GIT_PREVIOUS_SUCCESSFUL_COMMIT,
                        builds: builds,
                        parts: parts,
                        missing: missing,
                    ])
                    // The judgment is a script so that the root's suite tests it.
                    container('modern-app-toolchain') {
                        plan = readJSON(
                            text: sh(script: "scripts/build-parts.py '${judged}'", returnStdout: true),
                            returnPojo: true,
                        )
                    }
                    currentBuild.description = ofMain || plan.parts.isEmpty() ? plan.said :
                        "Tests alone, no image and no pin: a build of ${checkedOut.GIT_BRANCH}. ${plan.said}"
                    echo currentBuild.description
                }
                // Each frontend's build names the commit it was made from, and neither the suite's tree
                // (modernApp.testSuites leaves out .git) nor the image's build context holds .git to
                // read it from (vite-build-commit.ts of today's app, vite.config.ts of Core's).
                sh '''
                    git rev-parse HEAD > apps/projects/frontend/git-rev
                    cp apps/projects/frontend/git-rev apps/core/frontend/git-rev
                '''
            }
        }

        // Every worker of the browser suite runs the editors' proxy and the fake editor, and its Job's
        // image has no Go to build them with: they go to it with the tree.
        stage('Build codeproxy') {
            when {
                expression { plan.parts.contains('projects') }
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
        // Each is of a part, by its `when`, or runs in every build that does any work. A part's all run or
        // none does: the unit suite's would wait for a Playwright's that never began.
        //
        // Nothing writes into the tree from here on, since modernApp.testSuites tars it as it starts
        // and tar fails on a directory that changes while it reads it. Where a stage goes:
        //   - One that makes something in the tree that a suite runs on comes before this one, and has
        //     that suite's `when`.
        //   - Another Job of tests is another stage here, its `job` a name of its own.
        //   - A component's tests are in a stage of its group's part, and those of one with no colon in
        //     its name, as a top-level library, in one of the root's. A library's are in none of the
        //     parts that use it.
        //   - A test in the pod is a stage here. It changes directory with a `cd`: dir('x') keeps
        //     its control files in x@tmp, in the tree.
        //   - An image is a stage of Build images, pushed as dev-<n> alone, and is in `parts`. Move
        //     dev-latest tags moves its dev-latest, and Write image pins writes its pin.
        stage('Test and build images') {
            when {
                expression { !plan.parts.isEmpty() }
            }
            parallel {
                // Playwright, on the Jenkins nodes, for the cores its four workers keep busy. Its CPU
                // request holds its share of them against the pod's own tests and image builds.
                stage('Test frontend') {
                    when {
                        expression { plan.parts.contains('projects') }
                    }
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
                                    // This Job, the backend's two, Core's, the MCP server's, pilot-platform's
                                    // and the moves' have a PostgreSQL each to create and drop their
                                    // databases on, at the default TEST_DATABASE_ADMIN_URL, Playwright's for
                                    // the backend and the Core it boots per worker. It starts with the suite,
                                    // so the suite runner waits for it (the backend's
                                    // scripts/wait-for-services.py), or the MCP server's suite,
                                    // pilot-platform's and the moves' themselves. Its major version is
                                    // production's, in all seven.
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
                    when {
                        expression { plan.parts.contains('projects') }
                    }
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
                    when {
                        expression { plan.parts.contains('projects') }
                    }
                    steps {
                        script {
                            testBackend('pilot-backend-validation', '1/2')
                        }
                    }
                }

                stage('Test backend (2 of 2)') {
                    when {
                        expression { plan.parts.contains('projects') }
                    }
                    steps {
                        script {
                            testBackend('pilot-backend-2-validation', '2/2')
                        }
                    }
                }

                // Core's backend's suite and its frontend's two, in one Job, since they are over in a few
                // minutes. It goes off the Jenkins nodes for the reason the backend's halves do. Beside one
                // of them on a node of three vCPUs it takes from the share that production's pods have
                // there, so its limit is one core, which is enough for it: the times that the unit suite
                // gives a test are sized for that (apps/core/frontend/vitest.config.ts).
                stage('Test core') {
                    when {
                        expression { plan.parts.contains('core') }
                    }
                    steps {
                        script {
                            modernApp.testSuites(
                                job: 'pilot-core-validation',
                                nodes: 'other',
                                cpu: [request: '100m', limit: '1'],
                                install: 'uv sync --locked --no-dev',
                                run: 'uv run --no-sync',
                                suites: ['core-backend', 'core-frontend-unit', 'core-frontend'],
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

                // The MCP server's suite runs a Core and a Projects, so the suite runner installs both backends.
                // The Job goes where Core's does. Its five processes, the PostgreSQL among them, mostly wait for
                // each other, so one core is enough for them all.
                stage('Test mcp') {
                    when {
                        expression { plan.parts.contains('mcp') }
                    }
                    steps {
                        script {
                            modernApp.testSuites(
                                job: 'pilot-mcp-validation',
                                nodes: 'other',
                                cpu: [request: '100m', limit: '1'],
                                install: 'uv sync --locked --no-dev',
                                run: 'uv run --no-sync',
                                suites: ['mcp-server'],
                                services: [
                                    [name: 'postgres', image: 'postgres:18-trixie', env: [
                                        POSTGRES_PASSWORD: 'postgres',
                                    ]],
                                ],
                                env: [:],
                                secrets: [],
                            )
                        }
                    }
                }

                // The sidecar's tests are no suite of a validation Job, whose image has no Go.
                stage('Test sidecar') {
                    when {
                        expression { plan.parts.contains('projects') }
                    }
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
                    when {
                        expression { plan.parts.contains('projects') }
                    }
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
                    when {
                        expression { plan.parts.contains('projects') }
                    }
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

                // Those of Core's client package need no service either, and leave the tree as the
                // collector's do.
                stage('Test core-client') {
                    when {
                        expression { plan.parts.contains('core-libs') }
                    }
                    steps {
                        container('modern-app-toolchain') {
                            withEnv(['UV_PROJECT_ENVIRONMENT=/tmp/core-client-venv', 'PYTHONDONTWRITEBYTECODE=1']) {
                                sh '''
                                    cd apps/core/libs/client
                                    uv sync --locked
                                    uv run --no-sync pytest -p no:cacheprovider
                                '''
                            }
                        }
                    }
                }

                // Nor do those of Projects' client package, whose calls the backend's suite has.
                stage('Test projects-client') {
                    when {
                        expression { plan.parts.contains('projects-libs') }
                    }
                    steps {
                        container('modern-app-toolchain') {
                            withEnv(['UV_PROJECT_ENVIRONMENT=/tmp/projects-client-venv', 'PYTHONDONTWRITEBYTECODE=1']) {
                                sh '''
                                    cd apps/projects/libs/client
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
                    when {
                        expression { plan.parts.contains('root') }
                    }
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

                // The tests of the block DSL need no service, so they are in the pod, and leave the tree as
                // the collector's do. They are of the root's part, as those of each library in libs/ are, and
                // a change of the library runs the part of each app that uses it too.
                stage('Test pilot-dsl') {
                    when {
                        expression { plan.parts.contains('root') }
                    }
                    steps {
                        container('modern-app-toolchain') {
                            withEnv(['UV_PROJECT_ENVIRONMENT=/tmp/pilot-dsl-venv', 'PYTHONDONTWRITEBYTECODE=1']) {
                                sh '''
                                    cd libs/python/pilot-dsl
                                    uv sync --locked
                                    uv run --no-sync pytest -p no:cacheprovider
                                '''
                            }
                        }
                    }
                }

                // Those of the invented scenario need no service either.
                stage('Test pilot-scenario') {
                    when {
                        expression { plan.parts.contains('root') }
                    }
                    steps {
                        container('modern-app-toolchain') {
                            withEnv(['UV_PROJECT_ENVIRONMENT=/tmp/pilot-scenario-venv', 'PYTHONDONTWRITEBYTECODE=1']) {
                                sh '''
                                    cd libs/python/pilot-scenario
                                    uv sync --locked
                                    uv run --no-sync pytest -p no:cacheprovider
                                '''
                            }
                        }
                    }
                }

                // Those of pilot-platform need a PostgreSQL, which the pod has none of, so they are in a Job,
                // off the Jenkins nodes and as small as Core's.
                stage('Test pilot-platform') {
                    when {
                        expression { plan.parts.contains('root') }
                    }
                    steps {
                        script {
                            modernApp.testSuites(
                                job: 'pilot-platform-validation',
                                nodes: 'other',
                                cpu: [request: '100m', limit: '1'],
                                install: 'uv sync --locked --no-dev',
                                run: 'uv run --no-sync',
                                suites: ['pilot-platform'],
                                services: [
                                    [name: 'postgres', image: 'postgres:18-trixie', env: [
                                        POSTGRES_PASSWORD: 'postgres',
                                    ]],
                                ],
                                env: [:],
                                secrets: [],
                            )
                        }
                    }
                }

                // The React library's tests need a browser, which the pod has none of, and no service. Beside
                // Playwright on the Jenkins nodes they would get too little CPU, as the frontend's unit tests
                // did. They can't wait for its end as those do, since only a build that runs the projects' part
                // has a Playwright's. So they are off those nodes, on one core, and the times that their
                // settings give a test are sized for a busy node (libs/react/pilot-ui/vitest.config.ts).
                stage('Test pilot-ui') {
                    when {
                        expression { plan.parts.contains('root') }
                    }
                    steps {
                        script {
                            modernApp.testSuites(
                                job: 'pilot-ui-validation',
                                nodes: 'other',
                                cpu: [request: '100m', limit: '1'],
                                install: 'uv sync --locked --no-dev',
                                run: 'uv run --no-sync',
                                suites: ['pilot-ui'],
                                services: [],
                                env: [
                                    BUILD_CACHE: 'true',
                                ],
                                secrets: [],
                            )
                        }
                    }
                }

                // The tests of Core's React library and of Agents' need a browser too, so each has a Job as
                // pilot-ui's.
                stage('Test pilot-core-frame') {
                    when {
                        expression { plan.parts.contains('core-libs') }
                    }
                    steps {
                        script {
                            modernApp.testSuites(
                                job: 'pilot-core-frame-validation',
                                nodes: 'other',
                                cpu: [request: '100m', limit: '1'],
                                install: 'uv sync --locked --no-dev',
                                run: 'uv run --no-sync',
                                suites: ['pilot-core-frame'],
                                services: [],
                                env: [
                                    BUILD_CACHE: 'true',
                                ],
                                secrets: [],
                            )
                        }
                    }
                }

                stage('Test pilot-agents-ui') {
                    when {
                        expression { plan.parts.contains('agents-libs') }
                    }
                    steps {
                        script {
                            modernApp.testSuites(
                                job: 'pilot-agents-ui-validation',
                                nodes: 'other',
                                cpu: [request: '100m', limit: '1'],
                                install: 'uv sync --locked --no-dev',
                                run: 'uv run --no-sync',
                                suites: ['pilot-agents-ui'],
                                services: [],
                                env: [
                                    BUILD_CACHE: 'true',
                                ],
                                secrets: [],
                            )
                        }
                    }
                }

                // The moves' tests run the migrations of both apps on a PostgreSQL, so they are in a Job too,
                // where the suite runner installs both backends. A change of an app alone doesn't run them:
                // docs/data-moves.md has them run on the commit that production is to get.
                stage('Test moves') {
                    when {
                        expression { plan.parts.contains('root') }
                    }
                    steps {
                        script {
                            modernApp.testSuites(
                                job: 'pilot-moves-validation',
                                nodes: 'other',
                                cpu: [request: '100m', limit: '1'],
                                install: 'uv sync --locked --no-dev',
                                run: 'uv run --no-sync',
                                suites: ['moves'],
                                services: [
                                    [name: 'postgres', image: 'postgres:18-trixie', env: [
                                        POSTGRES_PASSWORD: 'postgres',
                                    ]],
                                ],
                                env: [:],
                                secrets: [],
                            )
                        }
                    }
                }

                // The look for a committed transcript in every app's folder and in all the rest. It is of
                // no part, since any change can add one, and leaves no report, so that the build's has the
                // tests of the parts that ran alone. It has an environment of its own, beside Test root's.
                stage('Check for transcripts') {
                    steps {
                        container('modern-app-toolchain') {
                            withEnv(['UV_PROJECT_ENVIRONMENT=/tmp/transcripts-venv', 'PYTHONDONTWRITEBYTECODE=1']) {
                                sh '''
                                    uv sync --locked
                                    uv run --no-sync pytest -p no:cacheprovider scripts/tests/test_no_transcript_file.py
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
                        // The context is the repository's root: the backend takes Core's client
                        // package by path from apps/core/libs, its own app's from apps/projects/libs, and
                        // libraries from the top-level libs/.
                        // The Dockerfile.dockerignore beside its Dockerfile keeps the context to what
                        // the image copies.
                        stage('Build pilot image') {
                            when {
                                expression { plan.parts.contains('projects') }
                            }
                            steps {
                                container('kaniko') {
                                    script {
                                        buildImage(
                                            dockerfile: 'apps/projects/backend/Dockerfile',
                                            context: '.',
                                            destinations: ["registry:5000/pilot:dev-${currentBuild.number}"],
                                            trackingTag: 'dev-latest',
                                        )
                                    }
                                }
                            }
                        }

                        // The root here too: the frontend takes libraries by path, from the top-level libs/ and Agents'.
                        stage('Build pilot-ui image') {
                            when {
                                expression { plan.parts.contains('projects') }
                            }
                            steps {
                                container('kaniko') {
                                    script {
                                        buildImage(
                                            dockerfile: 'apps/projects/frontend/Dockerfile',
                                            context: '.',
                                            destinations: ["registry:5000/pilot-ui:dev-${currentBuild.number}"],
                                            trackingTag: 'dev-latest',
                                        )
                                    }
                                }
                            }
                        }

                        stage('Build pilot-sync image') {
                            when {
                                expression { plan.parts.contains('projects') }
                            }
                            steps {
                                container('kaniko') {
                                    script {
                                        buildImage(
                                            dockerfile: 'apps/projects/sidecar/Dockerfile',
                                            context: 'apps/projects/sidecar',
                                            destinations: ["registry:5000/pilot-sync:dev-${currentBuild.number}"],
                                            trackingTag: 'dev-latest',
                                        )
                                    }
                                }
                            }
                        }

                        // The root is the context of this one too: the collector takes one package by path
                        // from apps/projects/backend/packages and one from the top-level libs/.
                        stage('Build pilot-collector image') {
                            when {
                                expression { plan.parts.contains('projects') }
                            }
                            steps {
                                container('kaniko') {
                                    script {
                                        buildImage(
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
                            when {
                                expression { plan.parts.contains('projects') }
                            }
                            steps {
                                container('kaniko') {
                                    script {
                                        buildImage(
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
                        // library of the top-level libs/, with a Dockerfile.dockerignore too.
                        stage('Build pilot-core image') {
                            when {
                                expression { plan.parts.contains('core') }
                            }
                            steps {
                                container('kaniko') {
                                    script {
                                        buildImage(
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
                            when {
                                expression { plan.parts.contains('core') }
                            }
                            steps {
                                container('kaniko') {
                                    script {
                                        buildImage(
                                            dockerfile: 'apps/core/frontend/Dockerfile',
                                            context: '.',
                                            destinations: ["registry:5000/pilot-core-ui:dev-${currentBuild.number}"],
                                            trackingTag: 'dev-latest',
                                        )
                                    }
                                }
                            }
                        }

                        // The root once more: the MCP server takes the client packages of Core and of
                        // Projects by path from apps/core/libs and apps/projects/libs.
                        stage('Build pilot-tools image') {
                            when {
                                expression { plan.parts.contains('mcp') }
                            }
                            steps {
                                container('kaniko') {
                                    script {
                                        buildImage(
                                            dockerfile: 'apps/mcp/server/Dockerfile',
                                            context: '.',
                                            destinations: ["registry:5000/pilot-tools:dev-${currentBuild.number}"],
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

        // A part that did not run has its images of the last green build that did its work under this
        // build's number too, so that one number stands for all. No dev-latest and no pin is sure to be
        // that build's: one that failed or was aborted as it moved them has moved some, and a rollback
        // takes the pins back.
        stage('Tag unchanged images') {
            when {
                expression { !plan.again.isEmpty() }
            }
            steps {
                container('k8s') {
                    sh """
                        set -eu
                        for image in ${plan.again.join(' ')}; do
                            crane --insecure tag "registry:5000/\$image:dev-${plan.of}" dev-${currentBuild.number}
                        done
                    """
                }
            }
        }

        // Only once all of it is green: the dev store pulls pilot-sync:dev-latest at its next start,
        // so a red build leaves every dev-latest at the last green build's image.
        stage('Move dev-latest tags') {
            when {
                expression { ofMain && !plan.parts.isEmpty() }
            }
            steps {
                container('k8s') {
                    sh """
                        set -eu
                        for image in ${images}; do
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
                expression { ofMain && !plan.parts.isEmpty() }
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
                                'images.tools': ":dev-${n}",
                            ],
                            'config/prd/values.yaml': [
                                'images.pilot': ":prd-${n}",
                                'images.pilotUI': ":prd-${n}",
                                'images.collector': ":prd-${n}",
                                'images.codeproxy': ":prd-${n}",
                                'images.core': ":prd-${n}",
                                'images.coreUI': ":prd-${n}",
                                'images.tools': ":prd-${n}",
                            ],
                        ])
                    }
                }
            }
        }
    }
}
