from __future__ import annotations

from tests.flows.scenario import (
    build_buildable_land_config,
    build_land_request,
    build_usable_land_config,
)

from fpg_core.buildable_land import BuildableLandRequest, calculate_buildable_land
from fpg_core.usable_land import UsableLandRequest, find_usable_land


def test_land_flow_public_contracts_connect() -> None:
    buildable = calculate_buildable_land(
        BuildableLandRequest(
            request=build_land_request(),
        ),
        config=build_buildable_land_config(),
        include_details=True,
    )
    assert buildable.details is not None
    assert buildable.result.buildable_land.area > 0

    usable = find_usable_land(
        UsableLandRequest(
            buildable_land=buildable.result.buildable_land,
            land=buildable.result.normalized_land,
        ),
        config=build_usable_land_config(),
        include_details=True,
    )
    assert usable.details is not None
    assert usable.result.usable_land is not None
    assert usable.result.usable_land.area > 0
    assert usable.result.usable_land.area <= buildable.result.buildable_land.area
