"""Shared M-series adapters for recess, repair and evaluation overlays."""

from infrastructure.visualization.floor_plan import FloorPlanCanvas, floor_plan_payload


def result_payload(plan, document, case_name, scoring_details, message):
    if not plan or not scoring_details:
        return floor_plan_payload(plan, document, case_name, message)
    overlays = []
    payload = next(
        (item.get("visualization_payload")
         for item in scoring_details.get("evaluator_results", [])
         if item.get("evaluator_key") == "inward_recess"),
        None,
    )
    for i, recess in enumerate((payload or {}).get("recesses", []), start=1):
        region = recess["region"]
        overlays.append({
            "ring": recess["entrance"],
            "color": "#dcdcaa",
            "dashed": True,
            "label": f"Recess {i} entrance",
            "detail": f"Width {region['width']:.3g} u",
        })
        for index, section in enumerate((region, *recess["sections"])):
            codes = section["violation_codes"]
            if index and not codes:
                continue
            detail = (
                f"Depth {section['depth']:.3g} u · width {section['width']:.3g} u · "
                f"ratio {section['depth_to_width_ratio']:.3g}"
            )
            if codes:
                detail += " · " + ", ".join(
                    code.removeprefix("INWARD_RECESS_").replace("_", " ").capitalize()
                    for code in codes
                )
            for rings in section["polygons"]:
                for ring in rings:
                    overlays.append({
                        "ring": ring,
                        "color": "#f38ba8" if codes else "#dcdcaa",
                        "dashed": False,
                        "label": f"Recess {i}" + (f" · Section {index}" if index else ""),
                        "detail": detail,
                    })
    return floor_plan_payload(plan, document, case_name, message, overlays=overlays)


# Diagnostic colors are separate from the ordinary room-type palette.
FLEXIBILITY_COLORS = {
    "Low": "#c47a85",
    "Moderate": "#c6a15c",
    "High": "#65b389",
    "Disabled": "#87909b",
    "At limit": "#87909b",
    "No data": "#687480",
}


def flexibility_level(info):
    if info is None:
        return "No data"
    if not info.get("eligible"):
        if info.get("reason") == "room type disabled":
            return "Disabled"
        if info.get("reason"):
            return "No data"
        return "At limit"
    score = round(float(info.get("score", 0)) * 100)
    return "Low" if score < 25 else "Moderate" if score < 60 else "High"


def flexibility_label(info):
    level = flexibility_level(info)
    if level in ("Low", "Moderate", "High"):
        return f"{level} · {info['score'] * 100:.0f}/100"
    return level


def format_area(area, units=10):
    """Convert square project units to square metres."""
    return f"{area / (units * units):.2f} m²"


def ventilation_color(score):
    stops = ((0, (229, 115, 115)), (50, (244, 211, 94)), (100, (104, 196, 139)))
    lower, upper = (stops[0], stops[1]) if score <= 50 else (stops[1], stops[2])
    fraction = (max(0.0, min(100.0, score)) - lower[0]) / (upper[0] - lower[0])
    rgb = tuple(round(a + fraction * (b - a)) for a, b in zip(lower[1], upper[1], strict=True))
    return "#" + "".join(f"{value:02x}" for value in rgb)


class ResultCanvas(FloorPlanCanvas):
    def show_plan(self, plan, document, case_name, scoring_details, *, message):
        self.show_geometry(result_payload(plan, document, case_name, scoring_details, message))

    def show_openings(self, plan, document, case_name, *, message):
        payload = result_payload(plan, document, case_name, {}, message)
        payload["opening_mode"] = True
        self.show_geometry(payload)

    def show_evaluation(self, plan, document, case_name, *, overlays=(), heatmap=None,
                        coverage=None, room_scores=None, message=""):
        payload = result_payload(plan, document, case_name, {}, message)
        if plan:
            payload["opening_mode"] = True
            payload["overlays"] = list(overlays)
            payload["heatmap"] = heatmap
            for room in payload.get("rooms", []):
                score = (room_scores or {}).get(room["id"])
                if score is not None:
                    room["color"] = ventilation_color(score)
                    room["fill_alpha"] = "70"
                    room["evaluation_detail"] = f"Ventilation {score:.0f}/100"
                info = (coverage or {}).get(room["id"])
                if info is not None and score is None:
                    ratio = min(1.0, max(0.0, info["coverage_ratio"]))
                    transit = info["private_transit_ratio"]
                    room["color"] = "#e57385" if transit > 0 else (
                        "#e8ad60" if ratio >= .5 else "#78a9b8" if ratio >= .2 else "#8793a2"
                    )
                    room["evaluation_detail"] = (
                        f"Traffic coverage {ratio:.1%} · Private transit {transit:.1%}"
                    )
        self.show_geometry(payload)

    def show_repair(self, plan, document, case_name, overlays, flexibility, *,
                    show_flexibility=False):
        payload = result_payload(plan, document, case_name, {}, "No floor plan available")
        if plan:
            payload["overlays"] = overlays
            if show_flexibility:
                units = payload.get("units") or 10
                for room in payload.get("rooms", []):
                    info = flexibility.get(room["id"])
                    room["color"] = FLEXIBILITY_COLORS[flexibility_level(info)]
                    room["flexibility_label"] = flexibility_label(info)
                    if info is not None and "area_headroom" in info:
                        room["flexibility_detail"] = (
                            "Remaining area allowance "
                            + format_area(info["area_headroom"], units)
                        )
        self.show_geometry(payload)
