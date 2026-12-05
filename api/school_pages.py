"""JSON for the per-pincode school profiles (the data behind the old Flask /schools pages).

A profile describes the schools in a postal area; it is never a score. Ranges (10th, 50th and 90th
percentile across schools) are hidden when a pincode, or an indicator within it, has fewer than
metadata.min_schools_for_range schools: the builder then stores null and so does this API.
"""

import school_profiles as sp

LIST_INDICATORS = (
    "pupil_teacher_ratio",
    "students_per_classroom",
    "pct_postgraduate_teachers",
    "pct_computer_trained_teachers",
)
METADATA_FIELDS = (
    "source",
    "generated_at_utc",
    "schools_total",
    "schools_without_pincode",
    "pincode_count",
    "min_schools_for_range",
    "rules",
    "not_shown",
    "limitations",
)


def _number(value, digits):
    return None if value is None else round(value, digits)


def _stats(stats, digits):
    shown = stats["median"] is not None
    return dict(
        n=stats["n"],
        shown=shown,
        median=_number(stats["median"], digits) if shown else None,
        p10=_number(stats["p10"], digits) if shown else None,
        p90=_number(stats["p90"], digits) if shown else None,
    )


def _mix(counts, labels, total):
    return [
        dict(key=m["key"], label=m["label"], count=m["count"], pct=round(m["pct"], 1))
        for m in sp.mix(counts, labels, total)
    ]


def _private_pct(profile):
    return round(100 * profile["management"].get("private_unaided", 0) / profile["schools"], 1)


def _totals(profile):
    return dict(
        schools=profile["schools"],
        students=profile["students"],
        teachers=profile["teachers"],
        private_pct=_private_pct(profile),
    )


def metadata(data):
    return {k: data["metadata"].get(k) for k in METADATA_FIELDS}


def pincode_list(data):
    """Every pincode with its totals, management mix and the four headline indicators."""
    digits = {key: d for key, _, _, d in sp.INDICATORS}
    boundaries = sp.load_boundaries() or []
    mapped = {b["pincode"] for b in boundaries}

    def row(profile):
        return dict(
            **_totals(profile),
            management=_mix(profile["management"], sp.MANAGEMENT, profile["schools"]),
            indicators={
                k: _stats(profile["indicators"][k], digits[k]) for k in LIST_INDICATORS
            },
        )

    return dict(
        metadata=metadata(data),
        delhi=row(data["delhi"]),
        pincodes=[
            dict(pincode=p["pincode"], has_boundary=p["pincode"] in mapped, **row(p))
            for p in data["pincodes"]
        ],
    )


def pincode_detail(data, profile):
    """One pincode's full profile next to the Delhi-wide values."""
    delhi = data["delhi"]
    total = profile["schools"]
    return dict(
        pincode=profile["pincode"],
        has_boundary=sp.has_boundary(profile["pincode"]),
        **_totals(profile),
        management=_mix(profile["management"], sp.MANAGEMENT, total),
        stage=_mix(profile["stage"], sp.STAGE, total),
        board=_mix(profile["board"], sp.BOARD, total),
        medium=_mix(profile["medium"], sp.MEDIUM, total),
        indicators=[
            dict(
                key=key,
                label=label,
                unit=unit,
                here=_stats(profile["indicators"][key], digits),
                delhi=_stats(delhi["indicators"][key], digits),
            )
            for key, label, unit, digits in sp.INDICATORS
        ],
        shares=[
            dict(
                key=key,
                label=label,
                here=_share(profile["shares"][key]),
                delhi=_share(delhi["shares"][key]),
            )
            for key, label in sp.SHARES
        ],
        delhi=_totals(delhi),
        metadata=metadata(data),
    )


def _share(share):
    n = share["n"]
    return dict(n=n, yes=share["yes"], pct=round(100 * share["yes"] / n, 1) if n else None)
