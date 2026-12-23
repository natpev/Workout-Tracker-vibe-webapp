# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""CSRF-protected Ego forms; signed submission identities and person-qualified transactions."""

from uuid import uuid4
from datetime import datetime
from zoneinfo import ZoneInfo
from flask import (
    Blueprint,
    current_app,
    request,
    render_template,
    redirect,
    url_for,
    flash,
)
from itsdangerous import URLSafeSerializer, BadSignature
from . import ego_lifts as e, catalog as c, workouts as w
from .storage import database_session
from .views import protect_forms
from .pagination import PAGE_SIZE, page_number
from . import progress_ranges as ranges
from .history_views import navigation_context
from .exercise_icons import pairs

bp = Blueprint("ego", __name__)
bp.before_request(protect_forms)


def connection(write=False):
    """Refuse older storage; never migrate from a page request."""
    return database_session(
        current_app.config["WORKOUT_DATA_ROOT"], write=write, minimum_version=14
    )


def signer():
    """Bind idempotency tokens to this installation, selected person and exercise."""
    return URLSafeSerializer(current_app.secret_key, salt="ego-lift-submission")


def local_time(value):
    """Display automatic UTC occurrence/audit instants in the configured IANA zone."""
    return (
        datetime.fromisoformat(value)
        .astimezone(ZoneInfo(current_app.config["WORKOUT_TIMEZONE"]))
        .strftime("%Y-%m-%d %H:%M")
    )


@bp.route("/people/<person_id>/ego-lifts/record/<exercise_id>", methods=["GET", "POST"])
def record_lift(person_id, exercise_id):
    """Only this signed recording form writes attempts; selection is a separate GET view."""
    error = None
    error_field = None
    status = 200
    values = request.form.to_dict() if request.method == "POST" else {}
    exercise = (
        request.form.get("exercise_id", "") if request.method == "POST" else exercise_id
    )
    if exercise != exercise_id:
        raise c.ValidationError(
            "The selected exercise changed; reload the recording form."
        )
    token = values.get("submission", "")
    if request.method == "POST":
        try:
            try:
                claim = signer().loads(token)
            except BadSignature:
                raise c.ValidationError(
                    "Reload this lift form before saving."
                ) from None
            if (
                not isinstance(claim, list)
                or len(claim) != 3
                or claim[:2] != [person_id, exercise]
            ):
                raise c.ValidationError(
                    "This lift form belongs to another person or exercise."
                )
            values["submission_id"] = claim[2]
            with connection(True) as db:
                e.save(db, person_id, exercise, values)
            flash("Ego Lift saved.", "success")
            return redirect(
                url_for("ego.record_lift", person_id=person_id, exercise_id=exercise),
                code=303,
            )
        except c.ValidationError as exc:
            error = str(exc)
            error_field = getattr(exc, "field", None)
            status = 400
    with connection() as db:
        person = c.person(db, person_id)
        selected = dict(c.definition(db, person_id, exercise)) if exercise else None
        defaults = (
            dict(c.exercise_defaults(db, person_id, exercise)) if exercise else None
        )
        if defaults:
            defaults["weight_basis"] = e.weight_basis(db, exercise)
        rows = e.history(db, person_id, exercise, limit=1)
        records = e.personal_records(db, person_id, exercise)

        artwork = pairs(db, [exercise])[exercise]
    if not token and exercise:
        token = signer().dumps([person_id, exercise, uuid4().hex])
    return (
        render_template(
            "ego_record.html",
            artwork=artwork,
            local_time=local_time,
            person=person,
            selected=selected,
            defaults=defaults,
            rows=rows,
            records=records,
            values=values,
            submission=token,
            error=error,
            error_field=error_field,
        ),
        status,
    )


@bp.route("/people/<person_id>/ego-lifts/<identity>", methods=["GET", "POST"])
def edit(person_id, identity):
    """Keep submitted values on error; require confirmation and a current revision."""
    with connection() as db:
        person = c.person(db, person_id)
        row = e.record(db, person_id, identity)
        context = filters(db, person_id)
        if context["exercise"] and context["exercise"] != row["exercise_id"]:
            raise c.ValidationError("This lift does not match the exercise filter.")
        back = dict(context, page=page_number(request.args.get("page")))
    values = (
        request.form.to_dict()
        if request.method == "POST"
        else dict(
            weight=f"{row['weight_tenths_lb'] // 10}.{row['weight_tenths_lb'] % 10}",
            repetitions=str(row["repetitions"]),
            revision=str(row["revision"]),
        )
    )
    error = None
    error_field = None
    status = 200
    if request.method == "POST":
        try:
            with connection(True) as db:
                e.correct(db, person_id, identity, values)
            flash(
                (
                    "Ego Lift removed."
                    if values.get("action") == "delete"
                    else "Ego Lift corrected."
                ),
                "success",
            )
            return redirect(
                url_for("ego.history", person_id=person_id, **back),
                code=303,
            )
        except c.ValidationError as exc:
            error = str(exc)
            error_field = getattr(exc, "field", None)
            status = 409 if isinstance(exc, w.RevisionConflict) else 400
    with connection() as db:
        audits = db.execute(
            "SELECT changed_at,revision FROM ego_lift_audit WHERE lift_id=? ORDER BY revision",
            (identity,),
        ).fetchall()
    return (
        render_template(
            "ego_edit.html",
            local_time=local_time,
            person=person,
            row=row,
            values=values,
            error=error,
            error_field=error_field,
            audits=audits,
            back=back,
        ),
        status,
    )


@bp.get("/people/<person_id>/ego-lifts")
def index(person_id):
    """Read-only selection preview; choosing an option never leaves this screen."""
    exercise = request.args.get("exercise", "")
    with connection() as db:
        person = c.person(db, person_id)
        library = c.definitions(db, person_id)
        selected = c.definition(db, person_id, exercise) if exercise else None
        rows = e.history(db, person_id, exercise, limit=5) if exercise else []

        artwork = pairs(db, [exercise])[exercise] if exercise else None
    return render_template(
        "ego_select.html",
        person=person,
        library=library,
        selected=selected,
        rows=rows,
        artwork=artwork,
        local_time=local_time,
    )


def filters(db, person_id):
    """Keep Progress and Ego IDs separate and validate before carrying or writing."""
    progress = navigation_context()
    if progress.get("progress_range", "3m") not in dict(ranges.RANGES):
        raise c.ValidationError("Choose a listed date range.")
    start, end = (progress.get(key, "") for key in ("progress_from", "progress_to"))
    if (
        not ranges.valid_date(start)
        or not ranges.valid_date(end)
        or (start and end and start > end)
    ):
        raise c.ValidationError("Choose a valid Progress date range.")
    exercise = request.args.get("exercise", "")
    from .history import canonical
    # The library is shared. Archived choices must have this person's history.
    for identity, tables in (
        (exercise, ("ego_lifts",)),
        (progress.get("progress_exercise"), ("workout_entries",) if canonical(db) else ("workout_entries", "historical_entries")),
    ):
        if (
            not identity
            or db.execute(
                "SELECT 1 FROM exercises WHERE id=? AND archived=0", (identity,)
            ).fetchone()
        ):
            continue
        if not any(
            db.execute(
                f"SELECT 1 FROM {table} WHERE exercise_id=? AND person_id=? LIMIT 1",
                (identity, person_id),
            ).fetchone()
            for table in tables
        ):
            raise c.ValidationError("Choose an available exercise.")
    return dict(progress, exercise=exercise)


@bp.get("/people/<person_id>/ego-history")
def history(person_id):
    """Select one page and preserve all-time records across page transitions."""
    page = page_number(request.args.get("page"))
    with connection() as db:
        person = c.person(db, person_id)
        context = filters(db, person_id)
        exercise = context["exercise"]
        rows = e.history(
            db, person_id, exercise, limit=PAGE_SIZE + 1, offset=(page - 1) * PAGE_SIZE
        )
        records = e.personal_records(db, person_id, exercise)
        choices = {item["id"]: item["name"] for item in c.definitions(db, person_id)}
        # Retain the last snapshot name of archived exercises on every page.
        for row in db.execute(
            """
            SELECT l.exercise_id,l.exercise_name FROM ego_lifts l
            JOIN exercises x ON x.id=l.exercise_id
            WHERE l.person_id=? AND l.deleted=0 AND x.archived=1
            ORDER BY l.occurred_at DESC,l.id DESC
        """,
            (person_id,),
        ):
            choices.setdefault(row["exercise_id"], row["exercise_name"])
        library = [
            dict(id=identity, name=name)
            for identity, name in sorted(
                choices.items(), key=lambda item: (item[1].casefold(), item[0])
            )
        ]
    return render_template(
        "ego_history.html",
        person=person,
        library=library,
        rows=rows[:PAGE_SIZE],
        selected_id=exercise,
        records=records,
        local_time=local_time,
        page=page,
        has_next=len(rows) > PAGE_SIZE,
        page_args=context,
        back=dict(context, page=page),
    )


@bp.context_processor
def progress_navigation():
    """Carry validated selections through the history tabs."""
    return dict(progress_context=navigation_context())
