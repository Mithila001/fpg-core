from types import SimpleNamespace
from unittest import TestCase

from experiments.v_series.v01a.ventilation_payload import _metric_status, _value


class VentilationPayloadTests(TestCase):
    def test_reliability_remains_aggregate(self):
        room = SimpleNamespace(eligible=True, complete=True, reliability_score=75.0)
        for direction in ("all", "front", "back"):
            self.assertEqual(_value("directional_reliability", room, None, direction), (75.0, False))
            self.assertEqual(_metric_status("directional_reliability", room, None, direction), "complete")

    def test_air_age_failure_is_metric_specific(self):
        metrics = SimpleNamespace(
            air_age_status=SimpleNamespace(value="failed"),
            metric_status=SimpleNamespace(value="complete"),
            age_based_ach=0.0,
        )
        aggregate = SimpleNamespace(directional_metrics=[
            SimpleNamespace(wind_direction=SimpleNamespace(value="front"), metrics=metrics)
        ])
        self.assertEqual(_value("age_based_ach", None, aggregate, "front"), (None, False))
        self.assertEqual(_metric_status("age_based_ach", None, aggregate, "front"), "failed")
        self.assertEqual(_metric_status("total_ach", None, aggregate, "front"), "complete")
