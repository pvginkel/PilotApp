"""What the build's `Jenkinsfile` tests, builds and pins, held against the suites of
`run-suite` and the images there are. What a build skips is `test_skip_build.py`'s."""

import ast
import re
from glob import glob

import pytest

from scripts.tests.support import ROOT
from tools.suite_runner import ALL_SUITES

PIPELINE = (ROOT / "Jenkinsfile").read_text()

IMAGES = {
    image: (dockerfile, context)
    for dockerfile, context, image in re.findall(
        r"dockerfile: '(.+)',\n +context: '(.+)',\n"
        r" +destinations: \[\"registry:5000/(.+):dev-\$\{currentBuild\.number\}\"\],",
        PIPELINE,
    )
}
"""The images that the build makes, each with its `Dockerfile` and its context."""

PINS = {
    "pilot": "pilot",
    "pilot-ui": "pilotUI",
    "pilot-collector": "collector",
    "pilot-codeproxy": "codeproxy",
    "pilot-core": "core",
    "pilot-core-ui": "coreUI",
}
"""The key under `images` that pins each in PilotDeploy's values. `pilot-sync` has
none: a store runs it by its tag."""


def test_the_jobs_run_every_suite_of_run_suite_once() -> None:
    suites = [
        suite
        for named in re.findall(r"suites: (\[.+\])", PIPELINE)
        for suite in ast.literal_eval(named)
    ]

    assert sorted(suites) == sorted(ALL_SUITES)


def test_only_the_frontends_two_jobs_of_todays_app_are_on_jenkins_nodes() -> None:
    placed = dict(re.findall(r"job: '(.+)',\n +nodes: '(.+)',", PIPELINE))

    # Playwright has the cores of those nodes, and the unit suite after it.
    assert placed == {
        "pilot-frontend-validation": "jenkins",
        "pilot-frontend-unit-validation": "jenkins",
        "pilot-core-validation": "other",
    }
    [halves] = re.findall(r"job: job,\n +nodes: '(.+)',", PIPELINE)
    assert halves == "other"


def test_every_image_is_built() -> None:
    dockerfiles = sorted(dockerfile for dockerfile, _ in IMAGES.values())

    assert len(IMAGES) == PIPELINE.count("helmCharts.kaniko2(")
    assert dockerfiles == sorted(
        str(found.relative_to(ROOT)) for found in ROOT.glob("apps/*/*/Dockerfile")
    )


@pytest.mark.parametrize("image", IMAGES)
def test_an_image_copies_what_its_context_has(image: str) -> None:
    dockerfile, context = IMAGES[image]
    copied = [
        source
        for sources in re.findall(
            r"^COPY (?!--from)(.+) \S+$", (ROOT / dockerfile).read_text(), re.MULTILINE
        )
        for source in sources.split()
    ]

    assert copied
    assert [
        source for source in copied if not glob(source, root_dir=ROOT / context)
    ] == []


def test_every_image_gets_its_dev_latest() -> None:
    [moved] = re.findall(r"for image in (.+); do", PIPELINE)

    assert moved.split() == list(IMAGES)


def test_every_image_but_the_sidecars_is_pinned_for_both_stages() -> None:
    assert IMAGES.keys() - PINS.keys() == {"pilot-sync"}

    stages = re.findall(
        r"'config/(\w+)/values\.yaml': \[\n((?: +'images\..+\n)+)", PIPELINE
    )
    assert {
        stage: re.findall(r"'images\.(\w+)': \"(.+)\",", pins) for stage, pins in stages
    } == {
        stage: [(key, f":{stage}-${{n}}") for key in PINS.values()]
        for stage in ("dev", "prd")
    }


def test_every_frontend_is_told_the_commit_it_is_built_from() -> None:
    frontends = [
        dockerfile.removesuffix("/Dockerfile")
        for dockerfile, _ in IMAGES.values()
        if dockerfile.endswith("/frontend/Dockerfile")
    ]

    # Where there is no .git and no such file, a build names no commit and is green.
    assert len(frontends) == 2
    checkout = PIPELINE.split("stage('Build codeproxy')")[0]
    assert [name for name in frontends if f"{name}/git-rev\n" not in checkout] == []
