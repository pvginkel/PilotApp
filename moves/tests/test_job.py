"""What `job.yaml` leaves no doubt about on a stage. That it runs the move is the other
tests', which take each container's command and settings from it (`tests/stage.py`)."""

import re

from tests.stage import JOB, MOVE, MOVES, TABLES

_POD = JOB["spec"]["template"]


def test_it_has_the_logins_of_the_two_databases_and_no_other() -> None:
    text = (MOVES / "job.yaml").read_text()

    assert set(re.findall(r"secretKeyRef:\n +name: (\S+)", text)) == {
        "pilot-db",
        "pilot-core-db",
    }
    assert [volume.keys() for volume in _POD["spec"]["volumes"]] == [
        {"name", "configMap"}
    ]
    assert "envFrom" not in text


def test_its_first_container_has_the_new_owners_login_alone() -> None:
    named = {
        each["valueFrom"]["secretKeyRef"]["name"]
        for each in TABLES["env"]
        if "valueFrom" in each
    }

    assert named == {"pilot-core-db"}


def test_it_runs_once_whatever_becomes_of_it() -> None:
    assert JOB["spec"]["backoffLimit"] == 0
    assert _POD["spec"]["restartPolicy"] == "Never"


def test_its_two_containers_are_of_the_image_and_the_server_that_it_is_made_for() -> (
    None
):
    images = [container["image"] for container in (TABLES, MOVE)]
    servers = [
        each["value"]
        for container in (TABLES, MOVE)
        for each in container["env"]
        if each["name"] == "DB_HOST"
    ]

    assert images == ["IMAGE", "IMAGE"]
    assert len(servers) == 2
    assert len(set(servers)) == 1


def test_its_pod_is_none_of_those_that_the_steps_look_for() -> None:
    labels = _POD["metadata"]["labels"]

    assert labels["app.kubernetes.io/name"] not in ("pilot", "pilot-core")
