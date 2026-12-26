# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""One all-time effective-history pass supplies person-specific exercise ordering.

Global identities stay distinct. Zero measurements count; NULL skips do not.
Callers may reuse completed snapshots for charts rather than rescanning per ID.
"""

from . import history as h


def ordering(db, person, completed=None):
    """Return ordered shared definitions, names and all-time performed IDs."""
    rows = [dict(row) for row in db.execute("SELECT * FROM exercises")]
    if completed is None:
        completed = h.all_completed(db, person)
    recorded = {
        row["exercise_id"]
        for _, entries in completed
        for row in entries
        if any(item["status"] == "completed" for item in row["sets"])
    }
    names = {row["id"]: row["name"] for row in rows}
    for _, entries in completed:
        for row in entries:
            names.setdefault(row["exercise_id"], row["name"])

    def key(identity):
        return (
            identity not in recorded,
            names[identity].casefold(),
            names[identity],
            identity,
        )

    rows.sort(key=lambda row: key(row["id"]))
    return (
        rows,
        {identity: names[identity] for identity in sorted(names, key=key)},
        recorded,
    )


def chart_order(db, person, filters, completed, names):
    """Sort current charts and retain empty exercise choices using captured modes."""
    series = h.chart_series(db, person, filters, completed=completed)
    present = {chart["exercise_id"] for chart in series}
    missing = set(names) - present
    if filters.get("exercise"):
        missing &= {filters["exercise"]}
    # Empty charts need only the captured modes, never all of the out-of-range
    # points. Retain one example per distinct mode for the shared chart builder.
    examples = {}
    if missing:
        for parent, entries in completed:
            for row in entries:
                if row["exercise_id"] not in missing:
                    continue
                key = (row["exercise_id"], row["capabilities"], row["unit"], row["weight_basis"])
                examples.setdefault(key, (parent, [row]))
    captured = set()
    if examples:
        for chart in h.chart_series(db, person, {}, completed=list(examples.values())):
            captured.add(chart["exercise_id"])
            series.append(dict(chart, points=[], records=[], highest=None))
    # Read missing definitions together, including the all-empty Library.
    missing -= captured
    if missing:
        for row in db.execute("SELECT exercise_id, capabilities, weight_basis FROM exercise_defaults"):
            identity = row["exercise_id"]
            if identity not in missing:
                continue
            caps = row["capabilities"]
            for bit, axis in ((1, "weight"), (4, "time")):
                if caps & bit:
                    series.append(dict(
                        exercise_id=identity,
                        name=names[identity],
                        kind=axis,
                        combined=(caps & 5) == 5,
                        weight_basis=row["weight_basis"],
                        points=[],
                        records=[],
                        highest=None,
                        targets=set(),
                    ))
    rank = {identity: index for index, identity in enumerate(names)}
    for chart in series:
        chart["name"] = names.get(chart["exercise_id"], chart["name"])
    series.sort(
        key=lambda chart: (
            rank.get(chart["exercise_id"], len(rank)),
            "weight_duration" if chart["combined"] else chart["kind"],
            chart.get("weight_basis", ""),
            0 if chart["kind"] == "weight" else 1,
        )
    )
    return series
