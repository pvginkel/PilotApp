"""That the build runs the backend's suite whole, by its two halves. That the two
of these names are the whole suite is that suite's own to show
(`apps/projects/backend/tests/test_halves.py`)."""

import re

from scripts.tests.support import ROOT


def test_the_build_runs_each_half_in_a_job_of_its_own() -> None:
    pipeline = (ROOT / "Jenkinsfile").read_text()

    jobs = dict(re.findall(r" testBackend\('(.+)', '(.+)'\)", pipeline))

    assert sorted(jobs.values()) == ["1/2", "2/2"]
