# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""One weight or duration point per compatible exercise occurrence.

A time point is the longest completed native set. Skipped sets stay off
the numerical axis. Each exercise occurrence remains separately accessible.
"""

from datetime import date


def append_series(groups, parent, row):
    """Group by saved identity, unit, permanent basis and measurement axis."""
    from .history import _day_fraction

    caps = row["capabilities"]
    for bit, axis in ((1, "weight"), (4, "time")):
        if not caps & bit:
            continue
        key = (
            row["exercise_id"],
            row["unit"],
            row["weight_basis"],
            axis,
        )
        series = groups.setdefault(
            key,
            dict(
                name=row["name"],
                weight_basis=row["weight_basis"],
                kind=axis,
                combined=False,
                exercise_id=row["exercise_id"],
                points=[],
                records=[],
                highest=None,
                targets=set(),
                paired=False,
            ),
        )
        series["paired"] |= bool(caps & 1 and caps & 4)
        index = None
        if bit == 1:
            value = row["actual_weight_tenths_lb"]
        else:
            completed = [
                (i, s["actual_duration_seconds"])
                for i, s in enumerate(row["sets"])
                if s["status"] == "completed"
                and s["actual_duration_seconds"] is not None
            ]
            index, value = (
                max(completed, key=lambda pair: pair[1]) if completed else (None, None)
            )
        if value is None:
            skipped = all(
                s["status"] == "skipped" for s in row["sets"]
            )
            label = "Skipped" if skipped else "Not recorded"
        elif bit == 1:
            label = f"{value // 10}.{value % 10} lb"
        else:
            label = (
                f"Set {index + 1}: " if index is not None else ""
            ) + f"{value // 60}:{value % 60:02d}"
        context = f"{parent['routine_name']} · Exercise {row['position'] + 1}"
        target = row["target_duration_seconds"] if bit == 4 else None
        target_label = (
            f"{target // 60}:{target % 60:02d}" if target is not None else None
        )
        if target is not None:
            series["targets"].add(target)
        record = dict(
            date=parent["workout_date"],
            time=parent["workout_time"],
            label=label,
            context=context,
            target_label=target_label,
            workout_id=parent["id"],
            entry_id=row["id"],
        )
        series["records"].append(record)
        if value is not None:
            point = dict(
                record,
                raw=value,
                xday=date.fromisoformat(parent["workout_date"]).toordinal()
                + _day_fraction(parent["workout_time"]),
            )
            series["points"].append(point)
            if series["highest"] is None or value > series["highest"]["raw"]:
                series["highest"] = point
