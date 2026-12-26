from unittest import TestCase
from unittest.mock import patch
from types import SimpleNamespace

from experiments.v_series.v01a import ventilation
from fpg_core.floor_plan_scoring import (
    NaturalVentilationScoringConfig,
)
from fpg_core.floor_plan_ventilation import VentilationConfig


class VentilationCacheTests(TestCase):
    def setUp(self):
        self.cache = {}
        self.record = {"run_id": 1}
        self.case = {"name": "Case 1"}
        self.plan = object()
        self.network = object()
        self.analysis = object()

    def run_evaluation(self, physical, scoring):
        with (
            patch.object(ventilation, "completed_opening_stage", return_value={"name": "Openings"}),
            patch.object(ventilation, "export_stage", return_value={"project_units_per_meter": 10}),
            patch.object(ventilation, "completed_floor_plan", return_value=self.plan),
            patch.object(ventilation, "prepare_airflow_network", return_value=SimpleNamespace(result=self.network)) as prepare,
            patch.object(ventilation, "analyze_prepared_airflow_network", return_value=SimpleNamespace(result=self.analysis)) as analyze,
            patch.object(ventilation, "score_natural_ventilation_analysis", side_effect=lambda *_: object()) as score,
        ):
            result = ventilation.evaluate_saved_plan(
                self.record, self.case, physical, scoring, self.cache
            )
        return result, prepare, analyze, score

    def test_scoring_change_reuses_network_and_physical_analysis(self):
        physical = VentilationConfig()
        _, prepare, analyze, _ = self.run_evaluation(physical, NaturalVentilationScoringConfig())
        self.assertEqual((prepare.call_count, analyze.call_count), (1, 1))

        changed_scoring = NaturalVentilationScoringConfig(reliability_threshold=0.75)
        _, prepare, analyze, score = self.run_evaluation(physical, changed_scoring)
        self.assertEqual((prepare.call_count, analyze.call_count, score.call_count), (0, 0, 1))

    def test_physical_change_reuses_network_but_reanalyzes(self):
        _, prepare, analyze, _ = self.run_evaluation(
            VentilationConfig(), NaturalVentilationScoringConfig()
        )
        self.assertEqual((prepare.call_count, analyze.call_count), (1, 1))

        _, prepare, analyze, _ = self.run_evaluation(
            VentilationConfig(reference_wind_speed_mps=3.0), NaturalVentilationScoringConfig()
        )
        self.assertEqual((prepare.call_count, analyze.call_count), (0, 1))

    def test_floor_plan_change_rebuilds_network_and_analysis(self):
        _, prepare, analyze, _ = self.run_evaluation(
            VentilationConfig(), NaturalVentilationScoringConfig()
        )
        self.assertEqual((prepare.call_count, analyze.call_count), (1, 1))

        other_case = {"name": "Case 2"}
        with (
            patch.object(ventilation, "completed_opening_stage", return_value={"name": "Openings"}),
            patch.object(ventilation, "export_stage", return_value={"project_units_per_meter": 10}),
            patch.object(ventilation, "completed_floor_plan", return_value=object()),
            patch.object(ventilation, "prepare_airflow_network", return_value=SimpleNamespace(result=object())) as prepare,
            patch.object(ventilation, "analyze_prepared_airflow_network", return_value=SimpleNamespace(result=object())) as analyze,
            patch.object(ventilation, "score_natural_ventilation_analysis", return_value=object()),
        ):
            ventilation.evaluate_saved_plan(
                self.record, other_case, VentilationConfig(),
                NaturalVentilationScoringConfig(), self.cache,
            )
        self.assertEqual((prepare.call_count, analyze.call_count), (1, 1))


if __name__ == "__main__":
    from unittest import main

    main()
