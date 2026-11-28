import pytest
from sqlalchemy import select
from test_lab import (
    PLAN,
    Execution,
    RecordingAdapter,
    Solve,
    create_profile,
    initialized_runtime,
    payload,
    wait,
)

from fpg_lab.database.models import P01BIteration, P01BPreset
from fpg_lab.inputs import SystemConfigurationCreate
from fpg_lab.integrations.fpg_core.hint_map import validate_export
from fpg_lab.integrations.fpg_core.p01b_input import export_trial
from fpg_lab.services.common import SystemConfigurationService


def selected_profile(session, *, override=False):
    service = SystemConfigurationService(session)
    source = service.get_active().configuration_data
    stage = source["floor_plan_solver"]["refinement_a"]
    stage["solver"]["max_time_seconds"] = 17
    if override:
        from copy import deepcopy

        source["experiments"]["p01b_refinement"] = deepcopy(stage)
        source["experiments"]["p01b_refinement"]["solver"]["max_time_seconds"] = 18
    return service.create(
        SystemConfigurationCreate(name="selected P01 solver", configuration_data=source)
    )


def test_export_and_independent_iterations(tmp_path, monkeypatch):
    calls = []

    def solve(request, *, mode):
        calls.append(request)
        return Execution(Solve(PLAN))

    monkeypatch.setattr("fpg_lab.flows.p01b.generate_floor_plan", solve)
    with initialized_runtime(
        database_url=f"sqlite:///{tmp_path / 'lab.db'}", adapter_factory=RecordingAdapter
    ) as runtime:
        create_profile(runtime)
        source = wait(runtime, "p01a", runtime.start_experiment("p01a", payload("p01a")))
        document = export_trial(source["experiment"], source["trials"][0])
        older_trial = dict(source["trials"][0])
        older_trial["circulation_data"] = dict(older_trial["circulation_data"])
        older_trial["circulation_data"].pop("lab_generation_specification")
        with pytest.raises(ValueError, match="specification was not saved"):
            export_trial(source["experiment"], older_trial)
        spec = validate_export(document)
        assert {p["room_id"] for p in document["candidate"]["points"]} == {r.id for r in spec.rooms}
        with runtime.database.session_factory() as session:
            profile = selected_profile(session)
            profile_id, profile_hash = profile.id, profile.config_hash
            preset = P01BPreset(name="test", data=document)
            session.add(preset)
            session.commit()
            preset_id = preset.id
        experiment_id = runtime.start_experiment(
            "p01b",
            {
                "preset_id": preset_id,
                "system_configuration_id": profile_id,
                "initial_time_limit": 1,
                "random_seed": 19,
                "iterations": 2,
                "refinement_rounds": 2,
                "disable_hints": True,
            },
        )
        result = wait(runtime, "p01b", experiment_id)
        experiment = result["experiment"]
        assert experiment["status"] == "completed"
        assert experiment["system_configuration_id"] == profile_id
        assert experiment["system_configuration_hash"] == profile_hash
        assert (
            experiment["hint_points"]["effective_solver"]["refinement"]["solver"][
                "max_time_seconds"
            ]
            == 17
        )
        with runtime.database.session_factory() as session:
            session.delete(session.get(P01BPreset, preset_id))
            session.commit()
            rows = list(
                session.scalars(
                    select(P01BIteration)
                    .where(P01BIteration.experiment_id == experiment_id)
                    .order_by(P01BIteration.number)
                )
            )
            assert len(rows) == 2
            assert all(row.status == "completed" for row in rows), [row.error for row in rows]
            assert all(
                [s["name"] for s in row.stages]
                == ["Initial", "Refinement 1", "Refinement 2", "Post-process"]
                for row in rows
            )
            assert all(row.scoring["result"]["total_score"] == 90 for row in rows)
        assert len(calls) == 2 and all(not call.candidate_hints for call in calls)
        assert calls[0].config == calls[1].config
        assert calls[0].config.solver.random_seed == 19
        assert (
            experiment["hint_points"]["effective_solver"]["initial"]["solver"]["random_seed"] == 19
        )


def test_failed_refinement_keeps_initial_and_continues(tmp_path, monkeypatch):
    class FailingAdapter(RecordingAdapter):
        def refine_floor_plan(self, specification, floor_plan, *, profile, debug):
            raise RuntimeError("refinement broke")

    monkeypatch.setattr(
        "fpg_lab.flows.p01b.generate_floor_plan", lambda request, *, mode: Execution(Solve(PLAN))
    )
    with initialized_runtime(
        database_url=f"sqlite:///{tmp_path / 'lab.db'}", adapter_factory=FailingAdapter
    ) as runtime:
        create_profile(runtime)
        source = wait(runtime, "p01a", runtime.start_experiment("p01a", payload("p01a")))
        document = export_trial(source["experiment"], source["trials"][0])
        with runtime.database.session_factory() as session:
            preset = P01BPreset(name="test", data=document)
            session.add(preset)
            session.commit()
            preset_id = preset.id
        experiment_id = runtime.start_experiment(
            "p01b",
            {
                "preset_id": preset_id,
                "initial_time_limit": 1,
                "iterations": 2,
                "refinement_rounds": 1,
            },
        )
        result = wait(runtime, "p01b", experiment_id)
        assert result["experiment"]["failed_trial_count"] == 2
        with runtime.database.session_factory() as session:
            rows = list(
                session.scalars(
                    select(P01BIteration).where(P01BIteration.experiment_id == experiment_id)
                )
            )
            assert len(rows) == 2
            assert all(
                row.status == "failed" and row.error["stage"] == "refinement_1" for row in rows
            )
            assert all(row.stages[0]["data"]["result"]["floor_plan"] == PLAN for row in rows)


def test_real_initial_solver_with_and_without_hints(tmp_path):
    with initialized_runtime(
        database_url=f"sqlite:///{tmp_path / 'real.db'}", adapter_factory=RecordingAdapter
    ) as runtime:
        create_profile(runtime)
        source = wait(runtime, "p01a", runtime.start_experiment("p01a", payload("p01a")))
        document = export_trial(source["experiment"], source["trials"][0])
        with runtime.database.session_factory() as session:
            preset = P01BPreset(name="real", data=document)
            session.add(preset)
            session.commit()
            preset_id = preset.id
        for disabled in (False, True):
            experiment_id = runtime.start_experiment(
                "p01b",
                {"preset_id": preset_id, "initial_time_limit": 0.2, "disable_hints": disabled},
            )
            result = wait(runtime, "p01b", experiment_id)
            assert result["experiment"]["status"] == "completed"
            with runtime.database.session_factory() as session:
                row = session.scalar(
                    select(P01BIteration).where(P01BIteration.experiment_id == experiment_id)
                )
                assert row.stages[0]["name"] == "Initial"
                assert "result" in row.stages[0]["data"], row.error


def test_scoring_failure_retains_post_processed_plan(tmp_path, monkeypatch):
    class FailingScore(RecordingAdapter):
        def score_completed_floor_plan(self, floor_plan, specification, *, debug):
            raise RuntimeError("scoring unavailable")

    monkeypatch.setattr(
        "fpg_lab.flows.p01b.generate_floor_plan", lambda request, *, mode: Execution(Solve(PLAN))
    )
    with initialized_runtime(
        database_url=f"sqlite:///{tmp_path / 'score.db'}", adapter_factory=FailingScore
    ) as runtime:
        create_profile(runtime)
        source = wait(runtime, "p01a", runtime.start_experiment("p01a", payload("p01a")))
        document = export_trial(source["experiment"], source["trials"][0])
        with runtime.database.session_factory() as session:
            preset = P01BPreset(name="test", data=document)
            session.add(preset)
            session.commit()
            preset_id = preset.id
        experiment_id = runtime.start_experiment(
            "p01b", {"preset_id": preset_id, "initial_time_limit": 1, "refinement_rounds": 0}
        )
        wait(runtime, "p01b", experiment_id)
        with runtime.database.session_factory() as session:
            row = session.scalar(
                select(P01BIteration).where(P01BIteration.experiment_id == experiment_id)
            )
            assert row.error["stage"] == "scoring"
            assert [stage["name"] for stage in row.stages] == ["Initial", "Post-process"]
            assert row.stages[-1]["data"]["result"]["floor_plan"] == PLAN


def test_p01c_scores_the_opening_plan_and_keeps_it_on_score_failure(tmp_path, monkeypatch):
    class OpeningsAdapter(RecordingAdapter):
        def generate_floor_plan_openings(self, floor_plan, *, debug):
            return Execution(Solve({**floor_plan, "openings": [{"id": "door"}]}))

        def score_completed_floor_plan(self, floor_plan, specification, *, debug):
            assert floor_plan["openings"] == [{"id": "door"}]
            raise RuntimeError("scoring unavailable")

    monkeypatch.setattr(
        "fpg_lab.flows.p01b.generate_floor_plan", lambda request, *, mode: Execution(Solve(PLAN))
    )
    with initialized_runtime(
        database_url=f"sqlite:///{tmp_path / 'p01c.db'}", adapter_factory=OpeningsAdapter
    ) as runtime:
        create_profile(runtime)
        source = wait(runtime, "p01a", runtime.start_experiment("p01a", payload("p01a")))
        document = export_trial(source["experiment"], source["trials"][0])
        with runtime.database.session_factory() as session:
            profile = selected_profile(session, override=True)
            profile_id = profile.id
            preset = P01BPreset(name="for-p01c", data=document)
            session.add(preset)
            session.commit()
            preset_id = preset.id
        experiment_id = runtime.start_experiment(
            "p01c",
            {
                "preset_id": preset_id,
                "initial_time_limit": 1,
                "system_configuration_id": profile_id,
            },
        )
        result = wait(runtime, "p01c", experiment_id)
        experiment = result["experiment"]
        assert experiment["failed_trial_count"] == 1
        assert experiment["system_configuration_id"] == profile_id
        assert (
            experiment["hint_points"]["effective_solver"]["refinement"]["solver"][
                "max_time_seconds"
            ]
            == 18
        )
        with runtime.database.session_factory() as session:
            row = session.scalar(
                select(P01BIteration).where(P01BIteration.experiment_id == experiment_id)
            )
            assert [stage["name"] for stage in row.stages] == [
                "Initial",
                "Post-process",
                "Openings",
            ]
            assert row.stages[-1]["data"]["result"]["floor_plan"]["openings"] == [{"id": "door"}]
            assert row.error["stage"] == "scoring"


def test_saved_profile_migration_preserves_run_snapshot(tmp_path):
    from copy import deepcopy

    from test_phase1_database import reviewed_database

    from fpg_lab.database.maintenance import migrate
    from fpg_lab.database.models import P01Experiment, SystemConfiguration
    from fpg_lab.integrations.fpg_core.config_codec import CoreConfigCodec
    from fpg_lab.runtime import LabRuntime

    legacy_database = reviewed_database(tmp_path / "migration.db")
    runtime = LabRuntime(database_url=legacy_database.database_url)
    try:
        codec = CoreConfigCodec()
        with runtime.database.session_factory() as session:
            config = session.get(SystemConfiguration, 42)
            old = deepcopy(config.configuration_data)
            old["experiments"]["e03a"] = codec.default_configuration().payload["experiments"]["e03a"]
            old["schema_version"] = 6
            config.schema_version = "6"
            old["preprocessing"]["hallway_min_width"] = 10
            old["openings"]["dimensions"]["door_width"] = 8
            for stage in old["floor_plan_solver"].values():
                if isinstance(stage, dict):
                    for constraint in stage.get("hard_constraints", []):
                        if constraint["key"] == "hallway_dimensions":
                            constraint["settings"]["minimum_width"] = 10
            old["experiments"]["p01b_refinement"] = deepcopy(
                old["floor_plan_solver"]["refinement_a"]
            )
            config.configuration_data = deepcopy(old)
            config.config_hash = codec.hash_payload(old)
            experiment = P01Experiment(
                flow_type="p01a",
                status="completed",
                floor_plan_request={},
                system_configuration_id=config.id,
                system_configuration_snapshot=deepcopy(old),
                system_configuration_hash="old",
                fpg_core_version="old",
            )
            session.add(experiment)
            session.commit()
            config_id, experiment_id = config.id, experiment.id
            primary = session.get(SystemConfiguration, 31)
            data = deepcopy(primary.configuration_data)
            data["experiments"]["e03a"] = codec.default_configuration().payload["experiments"]["e03a"]
            primary.configuration_data = data
            session.commit()
        with runtime.database.engine.begin() as connection:
            connection.exec_driver_sql("DROP TABLE fpg_p01_floor_plan_run")
            from fpg_lab.database.base import Base

            Base.metadata.tables["fpg_e02c_run"].create(connection)
            connection.exec_driver_sql("PRAGMA user_version = 9")
        with pytest.raises(ValueError, match="lab_db.* migrate"):
            runtime.start()
        report = migrate(runtime.database)
        assert report["applied"], report
        runtime.start()
        with runtime.database.session_factory() as session:
            migrated = session.get(SystemConfiguration, config_id)
            assert migrated.configuration_data["preprocessing"]["hallway_min_width"] == 10
            assert migrated.configuration_data["openings"]["dimensions"]["door_width"] == 8
            scoring = migrated.configuration_data["candidate_scoring"]
            assert {item["key"] for item in scoring["evaluator_rules"]} == {
                "zone_suitability",
                "exterior_clearance",
                "circulation_quality",
                "spatial_distribution",
                "functional_group_purity",
                "spatial_occupancy",
            }
            assert all(item["weight"] == 1.0 for item in scoring["evaluator_rules"])
            assert "p01c" not in migrated.configuration_data["experiments"]
            assert migrated.config_hash != "old"
            assert session.get(P01Experiment, experiment_id).system_configuration_snapshot == old
            migrated_data = deepcopy(migrated.configuration_data)
            migrated_hash = migrated.config_hash
        runtime.close()
        assert not migrate(runtime.database)["applied"]
        with runtime.database.session_factory() as session:
            migrated = session.get(SystemConfiguration, config_id)
            assert migrated.configuration_data == migrated_data
            assert migrated.config_hash == migrated_hash
    finally:
        legacy_database.dispose()
        runtime.close()


def test_p01c_opening_failure_stops_iteration(tmp_path, monkeypatch):
    class FailedOpenings(RecordingAdapter):
        def generate_floor_plan_openings(self, floor_plan, *, debug):
            raise RuntimeError("cannot place openings")

        def score_completed_floor_plan(self, floor_plan, specification, *, debug):
            raise AssertionError("scoring must not run after opening failure")

    monkeypatch.setattr(
        "fpg_lab.flows.p01b.generate_floor_plan", lambda request, *, mode: Execution(Solve(PLAN))
    )
    with initialized_runtime(
        database_url=f"sqlite:///{tmp_path / 'openings.db'}", adapter_factory=FailedOpenings
    ) as runtime:
        create_profile(runtime)
        source = wait(runtime, "p01a", runtime.start_experiment("p01a", payload("p01a")))
        document = export_trial(source["experiment"], source["trials"][0])
        with runtime.database.session_factory() as session:
            preset = P01BPreset(name="p01c-opening-failure", data=document)
            session.add(preset)
            session.commit()
            preset_id = preset.id
        experiment_id = runtime.start_experiment(
            "p01c", {"preset_id": preset_id, "initial_time_limit": 1}
        )
        wait(runtime, "p01c", experiment_id)
        with runtime.database.session_factory() as session:
            row = session.scalar(
                select(P01BIteration).where(P01BIteration.experiment_id == experiment_id)
            )
            assert row.status == "failed"
            assert row.error["stage"] == "openings"
            assert row.stages[-1]["name"] == "Openings"
            assert row.scoring is None
