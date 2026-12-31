"""App settings: the ticket id pattern and the link settings (F91, F93), the store's sync,
deployment configuration."""

import re
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import ValidationError

from app.app_config import AppEnvironment, AppSettings, HaltSetting
from tests.support.fake_push_service import mint_vapid_key


class TestAppSettings:
    @pytest.mark.parametrize("ticket", ["MD-8", "KC-153", "P-1", "MY_APP-20"])
    def test_the_default_pattern_takes_the_trackers_ids(self, ticket: str) -> None:
        assert AppSettings().ticket_id_pattern.fullmatch(ticket)

    @pytest.mark.parametrize("ticket", ["md-8", "MD-08", "MD8", "8-MD", "MD-8 x"])
    def test_the_default_pattern_refuses_other_ids(self, ticket: str) -> None:
        assert not AppSettings().ticket_id_pattern.fullmatch(ticket)

    def test_load_reads_the_pattern_from_the_environment(self) -> None:
        settings = AppSettings.load(AppEnvironment(TICKET_ID_PATTERN=r"#[0-9]+"))

        assert settings.ticket_id_pattern.fullmatch("#12")
        assert not settings.ticket_id_pattern.fullmatch("MD-8")

    def test_load_refuses_a_pattern_that_does_not_compile(self) -> None:
        with pytest.raises(re.error):
            AppSettings.load(AppEnvironment(TICKET_ID_PATTERN="(MD"))

    def test_the_sync_refuses_every_call_by_default(self) -> None:
        settings = AppSettings()

        assert (settings.sync_token, settings.store_environment_id) == ("", "")
        assert settings.sync_put_max_bytes == 2 * 1024 * 1024
        assert settings.sync_heartbeat_seconds == 15.0

    def test_load_reads_the_sync_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(
                SYNC_TOKEN="example-token",
                STORE_ENVIRONMENT_ID="example-env-1",
                SYNC_PUT_MAX_BYTES=1024,
                SYNC_HEARTBEAT_SECONDS=2.5,
            )
        )

        assert (
            settings.sync_token,
            settings.store_environment_id,
            settings.sync_put_max_bytes,
            settings.sync_heartbeat_seconds,
        ) == ("example-token", "example-env-1", 1024, 2.5)

    def test_the_tracker_events_refuse_every_delivery_by_default(self) -> None:
        assert AppSettings().youtrack_webhook_token == ""

    def test_load_reads_youtracks_webhook_token_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(YOUTRACK_WEBHOOK_TOKEN="an-invented-webhook-token")
        )

        assert settings.youtrack_webhook_token == "an-invented-webhook-token"

    def test_the_collectors_routes_refuse_every_call_by_default(self) -> None:
        assert AppSettings().collector_token == ""

    def test_load_reads_the_collectors_bearer_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(COLLECTOR_TOKEN="an-invented-collector-token")
        )

        assert settings.collector_token == "an-invented-collector-token"

    def test_a_collector_walks_every_30_s_and_a_file_settles_in_ten_minutes(
        self,
    ) -> None:
        for settings in (AppSettings(), AppSettings.load(AppEnvironment())):
            assert (
                settings.collector_walk_interval_seconds,
                settings.collector_settling_seconds,
            ) == (30.0, 600.0)

    def test_load_reads_the_walks_two_settings_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(
                COLLECTOR_WALK_INTERVAL_SECONDS=300, COLLECTOR_SETTLING_SECONDS=0
            )
        )

        assert (
            settings.collector_walk_interval_seconds,
            settings.collector_settling_seconds,
        ) == (300.0, 0.0)

    def test_load_refuses_a_walk_interval_that_is_not_positive(self) -> None:
        with pytest.raises(ValidationError, match="COLLECTOR_WALK_INTERVAL_SECONDS"):
            AppEnvironment.model_validate({"COLLECTOR_WALK_INTERVAL_SECONDS": 0})

    def test_load_refuses_a_negative_settling_time(self) -> None:
        with pytest.raises(ValidationError, match="COLLECTOR_SETTLING_SECONDS"):
            AppEnvironment.model_validate({"COLLECTOR_SETTLING_SECONDS": -1})

    def test_load_refuses_a_put_limit_below_one_byte(self) -> None:
        with pytest.raises(ValueError):
            AppEnvironment(SYNC_PUT_MAX_BYTES=0)

    def test_load_refuses_a_heartbeat_that_is_not_positive(self) -> None:
        with pytest.raises(ValueError):
            AppEnvironment(SYNC_HEARTBEAT_SECONDS=0)

    def test_load_reads_the_controller_from_the_environment(
        self, tmp_path: Path
    ) -> None:
        ca_file = tmp_path / "ca.pem"
        ca_file.write_text("a CA's certificate")

        settings = AppSettings.load(
            AppEnvironment(
                CONTROLLER_URL="https://controller.example",
                CONTROLLER_TOKEN="a-token",
                CONTROLLER_CA_FILE=str(ca_file),
            )
        )

        assert settings.controller_url == "https://controller.example"
        assert settings.controller_token == "a-token"
        assert settings.controller_ca_file == ca_file

    def test_load_refuses_a_ca_file_that_is_not_there(self, tmp_path: Path) -> None:
        with pytest.raises(ValidationError, match="controller_ca_file"):
            AppSettings.load(
                AppEnvironment(
                    _env_file=None, CONTROLLER_CA_FILE=str(tmp_path / "missing.pem")
                )
            )

    def test_an_empty_controller_url_is_no_controller(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(
                CONTROLLER_URL="",
                CONTROLLER_TOKEN="",
                CONTROLLER_CA_FILE="",
            )
        )

        assert settings.controller_url is None
        assert settings.controller_token == ""
        assert settings.controller_ca_file is None

    def test_load_reads_where_core_is_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(_env_file=None, CORE_URL="http://core.example")
        )

        assert settings.core_url == "http://core.example"

    def test_load_reads_what_the_app_signs_in_to_core_with(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(
                _env_file=None, CORE_CLIENT_ID="projects", CORE_CLIENT_SECRET="a-secret"
            )
        )

        assert (settings.core_client_id, settings.core_client_secret) == (
            "projects",
            "a-secret",
        )

    @pytest.mark.parametrize(
        ("set_to", "enabled"), [({}, True), ({"SIGN_IN_ENABLED": "false"}, False)]
    )
    def test_people_sign_in_unless_that_is_turned_off(
        self, set_to: dict[str, str], enabled: bool
    ) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None, **set_to))

        assert settings.sign_in_enabled is enabled

    def test_an_empty_address_of_core_is_none(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None, CORE_URL=""))

        assert settings.core_url is None

    def test_load_reads_the_vapid_key_from_the_environment(self) -> None:
        pem = mint_vapid_key()

        settings = AppSettings.load(AppEnvironment(VAPID_PRIVATE_KEY=pem))

        assert settings.vapid_private_key == pem

    def test_an_empty_vapid_key_is_no_key(self) -> None:
        settings = AppSettings.load(AppEnvironment(VAPID_PRIVATE_KEY=""))

        assert settings.vapid_private_key is None

    def test_a_vapid_key_that_is_no_pem_is_refused(self) -> None:
        with pytest.raises(
            ValidationError, match="VAPID_PRIVATE_KEY must be an unencrypted"
        ):
            AppSettings.load(AppEnvironment(VAPID_PRIVATE_KEY="not a key"))

    def test_a_vapid_key_on_another_curve_is_refused(self) -> None:
        pem = (
            ec.generate_private_key(ec.SECP384R1())
            .private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            )
            .decode()
        )

        with pytest.raises(ValidationError, match="VAPID_PRIVATE_KEY must be a P-256"):
            AppSettings.load(AppEnvironment(VAPID_PRIVATE_KEY=pem))

    def test_the_scheduler_ticks_every_ten_seconds_by_default(self) -> None:
        assert (
            AppSettings.load(AppEnvironment(_env_file=None)).scheduler_tick_seconds
            == 10
        )

    def test_load_reads_the_scheduler_tick_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(_env_file=None, SCHEDULER_TICK_SECONDS=0.5)
        )

        assert settings.scheduler_tick_seconds == 0.5

    def test_load_refuses_a_tick_that_is_not_positive(self) -> None:
        with pytest.raises(ValidationError, match="SCHEDULER_TICK_SECONDS"):
            AppEnvironment(_env_file=None, SCHEDULER_TICK_SECONDS=0)

    def test_an_environment_stands_idle_thirty_minutes_by_default(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert settings.environment_stop_after_seconds == 1800

    def test_load_reads_the_environments_stop_after_from_the_environment(
        self,
    ) -> None:
        settings = AppSettings.load(
            AppEnvironment(_env_file=None, ENVIRONMENT_STOP_AFTER_SECONDS=90)
        )

        assert settings.environment_stop_after_seconds == 90

    def test_load_refuses_a_stop_after_that_is_not_positive(self) -> None:
        with pytest.raises(ValidationError, match="ENVIRONMENT_STOP_AFTER_SECONDS"):
            AppEnvironment(_env_file=None, ENVIRONMENT_STOP_AFTER_SECONDS=0)

    def test_the_idle_stop_is_off_by_default(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert settings.environment_idle_stop_after_seconds is None

    def test_load_reads_the_idle_stops_threshold_from_the_environment(
        self,
    ) -> None:
        settings = AppSettings.load(
            AppEnvironment(_env_file=None, ENVIRONMENT_IDLE_STOP_AFTER_SECONDS=7200)
        )

        assert settings.environment_idle_stop_after_seconds == 7200

    def test_load_refuses_an_idle_stop_threshold_that_is_not_positive(self) -> None:
        with pytest.raises(
            ValidationError, match="ENVIRONMENT_IDLE_STOP_AFTER_SECONDS"
        ):
            AppEnvironment(_env_file=None, ENVIRONMENT_IDLE_STOP_AFTER_SECONDS=0)

    def test_an_environment_stands_free_seven_days_by_default(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert settings.environment_delete_after_seconds == 604800

    def test_load_reads_the_environments_delete_after_from_the_environment(
        self,
    ) -> None:
        settings = AppSettings.load(
            AppEnvironment(_env_file=None, ENVIRONMENT_DELETE_AFTER_SECONDS=120)
        )

        assert settings.environment_delete_after_seconds == 120

    def test_load_refuses_a_delete_after_that_is_not_positive(self) -> None:
        with pytest.raises(ValidationError, match="ENVIRONMENT_DELETE_AFTER_SECONDS"):
            AppEnvironment(_env_file=None, ENVIRONMENT_DELETE_AFTER_SECONDS=0)

    def test_the_slot_is_three_work_items_across_every_project_and_in_each_by_default(
        self,
    ) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert (settings.work_parallelism_max, settings.project_parallelism_max) == (
            3,
            3,
        )

    def test_load_reads_the_slots_maxima_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(
                _env_file=None, WORK_PARALLELISM_MAX=5, PROJECT_PARALLELISM_MAX=2
            )
        )

        assert (settings.work_parallelism_max, settings.project_parallelism_max) == (
            5,
            2,
        )

    def test_an_unattended_draft_is_sent_three_of_creates_refusals_by_default(
        self,
    ) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert settings.create_refusals_max == 3

    def test_load_reads_the_refusals_bound_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(_env_file=None, CREATE_REFUSALS_MAX=5)
        )

        assert settings.create_refusals_max == 5

    def test_load_refuses_a_refusals_bound_that_is_not_positive(self) -> None:
        with pytest.raises(ValidationError, match="CREATE_REFUSALS_MAX"):
            AppEnvironment(_env_file=None, CREATE_REFUSALS_MAX=0)

    def test_the_per_project_maximum_unset_is_the_cross_project_one(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(_env_file=None, WORK_PARALLELISM_MAX=5)
        )

        assert settings.project_parallelism_max == 5

    @pytest.mark.parametrize(
        "name", ["WORK_PARALLELISM_MAX", "PROJECT_PARALLELISM_MAX"]
    )
    def test_load_refuses_a_maximum_below_one(self, name: str) -> None:
        with pytest.raises(ValidationError, match=name):
            AppEnvironment.model_validate({name: 0})

    def test_the_estimates_window_is_20_steps_and_its_running_steps_60_by_default(
        self,
    ) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert (settings.estimate_window_steps, settings.estimate_running_steps) == (
            20,
            60,
        )

    def test_load_reads_the_estimates_two_counts_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(
                _env_file=None, ESTIMATE_WINDOW_STEPS=10, ESTIMATE_RUNNING_STEPS=30
            )
        )

        assert (settings.estimate_window_steps, settings.estimate_running_steps) == (
            10,
            30,
        )

    @pytest.mark.parametrize(
        "name", ["ESTIMATE_WINDOW_STEPS", "ESTIMATE_RUNNING_STEPS"]
    )
    def test_load_refuses_a_count_of_the_estimates_below_one(self, name: str) -> None:
        with pytest.raises(ValidationError, match=name):
            AppEnvironment.model_validate({name: 0})

    def test_the_runs_slow_factor_is_1_6_by_default(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert settings.estimate_run_slow_factor == 1.6

    def test_load_reads_the_runs_slow_factor_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(_env_file=None, ESTIMATE_RUN_SLOW_FACTOR=1.8)
        )

        assert settings.estimate_run_slow_factor == 1.8

    def test_load_refuses_a_slow_factor_below_one(self) -> None:
        """A run's slow is never under its normal."""
        with pytest.raises(ValidationError, match="ESTIMATE_RUN_SLOW_FACTOR"):
            AppEnvironment.model_validate({"ESTIMATE_RUN_SLOW_FACTOR": 0.9})

    def test_the_usage_limits_and_halt_settings_are_the_ruled_ones_by_default(
        self,
    ) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert (
            settings.week_first_limit,
            settings.week_allowance,
            settings.week_second_limit,
            settings.five_hour_limit,
            settings.week_halt,
            settings.five_hour_halt,
        ) == (
            0.90,
            0.05,
            0.98,
            0.75,
            HaltSetting.COOPERATIVE_STOP,
            HaltSetting.COOPERATIVE_STOP,
        )

    def test_load_reads_the_usage_limits_and_halt_settings_from_the_environment(
        self,
    ) -> None:
        settings = AppSettings.load(
            AppEnvironment.model_validate(
                {
                    "WEEK_FIRST_LIMIT": "0.8",
                    "WEEK_ALLOWANCE": "0.1",
                    "WEEK_SECOND_LIMIT": "0.95",
                    "FIVE_HOUR_LIMIT": "0",
                    "WEEK_HALT": "hard_stop",
                    "FIVE_HOUR_HALT": "no_new_work",
                }
            )
        )

        assert (
            settings.week_first_limit,
            settings.week_allowance,
            settings.week_second_limit,
            settings.five_hour_limit,
            settings.week_halt,
            settings.five_hour_halt,
        ) == (0.8, 0.1, 0.95, 0.0, HaltSetting.HARD_STOP, HaltSetting.NO_NEW_WORK)

    @pytest.mark.parametrize(
        ("name", "value"),
        [
            ("WEEK_FIRST_LIMIT", 0),
            ("WEEK_FIRST_LIMIT", 1.01),
            ("WEEK_ALLOWANCE", 0),
            ("WEEK_SECOND_LIMIT", 1.5),
            ("FIVE_HOUR_LIMIT", -0.1),
            ("FIVE_HOUR_LIMIT", 1.01),
            ("WEEK_HALT", "pause"),
            ("FIVE_HOUR_HALT", ""),
        ],
    )
    def test_load_refuses_a_limit_out_of_range_or_an_unknown_halt_setting(
        self, name: str, value: object
    ) -> None:
        with pytest.raises(ValidationError, match=name):
            AppEnvironment.model_validate({name: value})

    def test_load_refuses_a_first_limit_over_the_second(self) -> None:
        with pytest.raises(ValidationError, match="WEEK_FIRST_LIMIT must not be over"):
            AppSettings.load(
                AppEnvironment.model_validate(
                    {"WEEK_FIRST_LIMIT": 0.99, "WEEK_SECOND_LIMIT": 0.98}
                )
            )

    def test_the_brain_runs_on_opus_at_xhigh_by_default(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert (settings.brain_model, settings.brain_reasoning_effort) == (
            "opus",
            "xhigh",
        )

    def test_load_reads_the_brains_model_and_effort_from_the_environment(
        self,
    ) -> None:
        settings = AppSettings.load(
            AppEnvironment(
                _env_file=None, BRAIN_MODEL="sonnet", BRAIN_REASONING_EFFORT="high"
            )
        )

        assert (settings.brain_model, settings.brain_reasoning_effort) == (
            "sonnet",
            "high",
        )

    @pytest.mark.parametrize("name", ["BRAIN_MODEL", "BRAIN_REASONING_EFFORT"])
    def test_load_refuses_an_empty_model_or_effort(self, name: str) -> None:
        with pytest.raises(ValidationError, match=name):
            AppEnvironment.model_validate({name: ""})

    def test_a_chat_closes_after_55_minutes_by_default(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert settings.chat_close_timeout_seconds == 55 * 60

    def test_load_reads_the_chats_close_timeout_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(_env_file=None, CHAT_CLOSE_TIMEOUT=600)
        )

        assert settings.chat_close_timeout_seconds == 600

    def test_the_chats_close_timeout_unset_is_the_cache_expiration_ttl(
        self,
    ) -> None:
        settings = AppSettings.load(
            AppEnvironment(_env_file=None, CACHE_EXPIRATION_TTL=1800)
        )

        assert settings.chat_close_timeout_seconds == 1800

    def test_a_waits_run_resumes_within_55_minutes_by_default(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert settings.cache_expiration_ttl_seconds == 55 * 60

    def test_load_reads_the_cache_expiration_ttl_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(_env_file=None, CACHE_EXPIRATION_TTL=1800)
        )

        assert settings.cache_expiration_ttl_seconds == 1800

    def test_a_waits_quiet_window_is_5_seconds_by_default(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert settings.wait_quiet_window_seconds == 5

    def test_load_reads_the_waits_quiet_window_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(_env_file=None, WAIT_QUIET_WINDOW_SECONDS=12)
        )

        assert settings.wait_quiet_window_seconds == 12

    def test_the_dashboards_zone_and_sitting_gap_have_their_defaults(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert settings.dashboard_zone == "Europe/Amsterdam"
        assert settings.dashboard_sitting_gap_seconds == 4 * 60 * 60

    def test_load_reads_the_dashboards_zone_and_sitting_gap_from_the_environment(
        self,
    ) -> None:
        settings = AppSettings.load(
            AppEnvironment(
                _env_file=None,
                DASHBOARD_ZONE="America/New_York",
                DASHBOARD_SITTING_GAP_SECONDS=1800,
            )
        )

        assert settings.dashboard_zone == "America/New_York"
        assert settings.dashboard_sitting_gap_seconds == 1800

    def test_the_engines_bounds_have_their_defaults(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert settings.dashboard_statement_timeout_seconds == 45
        assert settings.dashboard_statements_at_once == 2

    def test_load_reads_the_engines_bounds_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(
                _env_file=None,
                DASHBOARD_STATEMENT_TIMEOUT_SECONDS=5,
                DASHBOARD_STATEMENTS_AT_ONCE=3,
            )
        )

        assert settings.dashboard_statement_timeout_seconds == 5
        assert settings.dashboard_statements_at_once == 3

    def test_the_readings_have_no_collector_and_a_folder_of_their_own_by_default(
        self,
    ) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert settings.collector_url is None
        assert settings.dashboard_readings_dir is None
        assert settings.dashboard_readings_max_bytes == 256 * 1024 * 1024

    def test_load_reads_the_readings_collector_folder_and_size_from_the_environment(
        self,
    ) -> None:
        settings = AppSettings.load(
            AppEnvironment(
                _env_file=None,
                COLLECTOR_URL="http://collector:3503",
                DASHBOARD_READINGS_DIR="/scratch/readings",
                DASHBOARD_READINGS_MAX_BYTES=1024,
            )
        )

        assert settings.collector_url == "http://collector:3503"
        assert settings.dashboard_readings_dir == Path("/scratch/readings")
        assert settings.dashboard_readings_max_bytes == 1024

    @pytest.mark.parametrize("size", [0, -1])
    def test_load_refuses_no_room_for_the_readings(self, size: int) -> None:
        with pytest.raises(ValidationError, match="DASHBOARD_READINGS_MAX_BYTES"):
            AppEnvironment.model_validate({"DASHBOARD_READINGS_MAX_BYTES": size})

    @pytest.mark.parametrize("count", [1, 0, -1])
    def test_load_refuses_fewer_than_two_statements_at_once(self, count: int) -> None:
        with pytest.raises(ValidationError, match="DASHBOARD_STATEMENTS_AT_ONCE"):
            AppEnvironment.model_validate({"DASHBOARD_STATEMENTS_AT_ONCE": count})

    def test_load_refuses_a_zone_that_is_none(self) -> None:
        with pytest.raises(ValidationError, match="DASHBOARD_ZONE must be an IANA"):
            AppSettings.load(
                AppEnvironment(_env_file=None, DASHBOARD_ZONE="Europe/Atlantis")
            )

    def test_the_pool_guard_is_off_by_default(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert settings.pool_guard is False

    def test_load_reads_the_pool_guard_from_the_environment(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None, POOL_GUARD=True))

        assert settings.pool_guard is True

    def test_the_statement_cap_is_off_by_default(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert settings.statement_cap is False

    def test_load_reads_the_statement_cap_from_the_environment(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None, STATEMENT_CAP=True))

        assert settings.statement_cap is True

    def test_the_line_guard_is_off_by_default(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert settings.line_guard is False

    def test_load_reads_the_line_guard_from_the_environment(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None, LINE_GUARD=True))

        assert settings.line_guard is True

    @pytest.mark.parametrize(
        "name",
        [
            "CHAT_CLOSE_TIMEOUT",
            "CACHE_EXPIRATION_TTL",
            "WAIT_QUIET_WINDOW_SECONDS",
            "DASHBOARD_SITTING_GAP_SECONDS",
            "DASHBOARD_STATEMENT_TIMEOUT_SECONDS",
        ],
    )
    @pytest.mark.parametrize("seconds", [0, -1])
    def test_load_refuses_a_time_not_above_zero(self, name: str, seconds: int) -> None:
        with pytest.raises(ValidationError, match=name):
            AppEnvironment.model_validate({name: seconds})

    def test_the_outages_alarm_waits_five_minutes_by_default(self) -> None:
        settings = AppSettings.load(AppEnvironment(_env_file=None))

        assert settings.outage_alarm_after_seconds == 300

    def test_load_reads_the_outages_alarm_wait_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(_env_file=None, OUTAGE_ALARM_AFTER_SECONDS=0)
        )

        assert settings.outage_alarm_after_seconds == 0

    def test_load_refuses_a_negative_wait_for_the_outages_alarm(self) -> None:
        with pytest.raises(ValidationError, match="OUTAGE_ALARM_AFTER_SECONDS"):
            AppEnvironment.model_validate({"OUTAGE_ALARM_AFTER_SECONDS": -1})

    def test_the_controller_token_is_hidden_in_the_log(self) -> None:
        settings = AppSettings(
            controller_url="https://controller.example", controller_token="a-token"
        )

        dumped = settings.dump_for_logging()

        assert dumped["controller_url"] == repr("https://controller.example")
        assert dumped["controller_token"] == "***"

    def test_the_settings_are_logged_with_the_token_masked(self) -> None:
        settings = AppSettings(
            sync_token="example-token",
            store_environment_id="example-env-1",
            youtrack_webhook_token="an-invented-webhook-token",
            collector_token="an-invented-collector-token",
        )

        assert settings.dump_for_logging() == {
            "ticket_id_pattern": repr(re.compile(r"[A-Z][A-Z0-9_]*-[1-9][0-9]*")),
            "sync_token": "***",
            "store_environment_id": "'example-env-1'",
            "youtrack_webhook_token": "***",
            "collector_token": "***",
            "collector_walk_interval_seconds": repr(30.0),
            "collector_settling_seconds": repr(600.0),
            "sync_put_max_bytes": "2097152",
            "sync_heartbeat_seconds": "15.0",
            "ticket_url_template": "None",
            "environment_link_base_url": "None",
            "core_url": "None",
            "core_client_id": repr(""),
            "core_client_secret": "***",
            "sign_in_enabled": "True",
            "controller_url": "None",
            "controller_token": "***",
            "controller_ca_file": "None",
            "vapid_private_key": "***",
            "mcp_server_url": "None",
            "outage_alarm_after_seconds": repr(300.0),
            "scheduler_tick_seconds": repr(10.0),
            "environment_stop_after_seconds": repr(1800.0),
            "environment_delete_after_seconds": repr(604800.0),
            "environment_idle_stop_after_seconds": "None",
            "work_parallelism_max": "3",
            "project_parallelism_max": "3",
            "estimate_window_steps": "20",
            "estimate_running_steps": "60",
            "estimate_run_slow_factor": repr(1.6),
            "week_first_limit": "0.9",
            "week_allowance": "0.05",
            "week_second_limit": "0.98",
            "five_hour_limit": "0.75",
            "week_halt": repr(HaltSetting.COOPERATIVE_STOP),
            "five_hour_halt": repr(HaltSetting.COOPERATIVE_STOP),
            "brain_model": repr("opus"),
            "brain_reasoning_effort": repr("xhigh"),
            "chat_close_timeout_seconds": repr(3300.0),
            "create_refusals_max": "3",
            "cache_expiration_ttl_seconds": repr(3300.0),
            "wait_quiet_window_seconds": repr(5.0),
            "dashboard_zone": repr("Europe/Amsterdam"),
            "dashboard_sitting_gap_seconds": repr(14400.0),
            "dashboard_statement_timeout_seconds": repr(45.0),
            "dashboard_statements_at_once": "2",
            "collector_url": "None",
            "dashboard_readings_dir": "None",
            "dashboard_readings_max_bytes": "268435456",
            "pool_guard": "False",
            "statement_cap": "False",
            "line_guard": "False",
        }

    def test_the_link_settings_are_unset_by_default(self) -> None:
        settings = AppSettings.load(AppEnvironment())

        assert settings.ticket_url_template is None
        assert settings.environment_link_base_url is None

    def test_load_reads_the_link_settings_from_the_environment(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(
                TICKET_URL_TEMPLATE="https://tracker.example.com/issue/{id}",
                ENVIRONMENT_LINK_BASE_URL="https://kubecoder.example.com",
            )
        )

        assert settings.ticket_url_template == "https://tracker.example.com/issue/{id}"
        assert settings.environment_link_base_url == "https://kubecoder.example.com"

    def test_an_empty_link_setting_is_unset(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(TICKET_URL_TEMPLATE="", ENVIRONMENT_LINK_BASE_URL="")
        )

        assert settings.ticket_url_template is None
        assert settings.environment_link_base_url is None

    def test_the_base_loses_its_trailing_slash(self) -> None:
        settings = AppSettings(
            environment_link_base_url="http://kubecoder.example.com/"
        )

        assert settings.environment_link_base_url == "http://kubecoder.example.com"

    def test_a_template_without_the_id_is_refused(self) -> None:
        with pytest.raises(ValidationError, match="must hold {id}"):
            AppSettings.load(
                AppEnvironment(TICKET_URL_TEMPLATE="https://tracker.example.com/issue/")
            )

    @pytest.mark.parametrize(
        "base", ["kubecoder.example.com", "ftp://kubecoder.example.com"]
    )
    def test_a_base_that_is_no_http_address_is_refused(self, base: str) -> None:
        with pytest.raises(ValidationError, match="must be an http"):
            AppSettings.load(AppEnvironment(ENVIRONMENT_LINK_BASE_URL=base))

    def test_load_reads_the_mcp_servers_endpoint(self) -> None:
        settings = AppSettings.load(
            AppEnvironment(MCP_SERVER_URL="https://pilot-mcp.example.com/mcp")
        )

        assert settings.mcp_server_url == "https://pilot-mcp.example.com/mcp"

    def test_the_mcp_servers_endpoint_is_unset_by_default_and_when_empty(
        self,
    ) -> None:
        assert AppSettings.load(AppEnvironment()).mcp_server_url is None
        assert (
            AppSettings.load(AppEnvironment(MCP_SERVER_URL="")).mcp_server_url is None
        )

    @pytest.mark.parametrize(
        "url", ["pilot-mcp.example.com/mcp", "ftp://pilot-mcp.example.com/mcp"]
    )
    def test_an_mcp_endpoint_that_is_no_http_address_is_refused(self, url: str) -> None:
        with pytest.raises(ValidationError, match="MCP_SERVER_URL must be an http"):
            AppSettings.load(AppEnvironment(MCP_SERVER_URL=url))

    def test_the_settings_are_logged_as_they_stand(self) -> None:
        settings = AppSettings(ticket_url_template="https://tracker.example.com/{id}")

        assert settings.dump_for_logging() == {
            "ticket_id_pattern": repr(re.compile(r"[A-Z][A-Z0-9_]*-[1-9][0-9]*")),
            "sync_token": "***",
            "store_environment_id": repr(""),
            "youtrack_webhook_token": "***",
            "collector_token": "***",
            "collector_walk_interval_seconds": repr(30.0),
            "collector_settling_seconds": repr(600.0),
            "sync_put_max_bytes": "2097152",
            "sync_heartbeat_seconds": "15.0",
            "ticket_url_template": repr("https://tracker.example.com/{id}"),
            "environment_link_base_url": "None",
            "core_url": "None",
            "core_client_id": repr(""),
            "core_client_secret": "***",
            "sign_in_enabled": "True",
            "controller_url": "None",
            "controller_token": "***",
            "controller_ca_file": repr(None),
            "vapid_private_key": "***",
            "mcp_server_url": repr(None),
            "outage_alarm_after_seconds": repr(300.0),
            "scheduler_tick_seconds": repr(10.0),
            "environment_stop_after_seconds": repr(1800.0),
            "environment_delete_after_seconds": repr(604800.0),
            "environment_idle_stop_after_seconds": "None",
            "work_parallelism_max": "3",
            "project_parallelism_max": "3",
            "estimate_window_steps": "20",
            "estimate_running_steps": "60",
            "estimate_run_slow_factor": repr(1.6),
            "week_first_limit": "0.9",
            "week_allowance": "0.05",
            "week_second_limit": "0.98",
            "five_hour_limit": "0.75",
            "week_halt": repr(HaltSetting.COOPERATIVE_STOP),
            "five_hour_halt": repr(HaltSetting.COOPERATIVE_STOP),
            "brain_model": repr("opus"),
            "brain_reasoning_effort": repr("xhigh"),
            "chat_close_timeout_seconds": repr(3300.0),
            "create_refusals_max": "3",
            "cache_expiration_ttl_seconds": repr(3300.0),
            "wait_quiet_window_seconds": repr(5.0),
            "dashboard_zone": repr("Europe/Amsterdam"),
            "dashboard_sitting_gap_seconds": repr(14400.0),
            "dashboard_statement_timeout_seconds": repr(45.0),
            "dashboard_statements_at_once": "2",
            "collector_url": "None",
            "dashboard_readings_dir": "None",
            "dashboard_readings_max_bytes": "268435456",
            "pool_guard": "False",
            "statement_cap": "False",
            "line_guard": "False",
        }
