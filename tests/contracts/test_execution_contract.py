from __future__ import annotations

from fpg_core.domain import ExecutionMetadata, FeatureExecution


def test_shared_execution_contract_is_stable() -> None:
    assert ExecutionMetadata(include_details=False, duration_seconds=0).include_details is False
    assert ExecutionMetadata(include_details=True, duration_seconds=0).include_details is True

    metadata = ExecutionMetadata(include_details=True, duration_seconds=0.0)
    execution = FeatureExecution(
        result="ok", details={"trace": True}, metadata=metadata
    )

    assert execution.result == "ok"
    assert execution.details == {"trace": True}
    assert execution.metadata is metadata
