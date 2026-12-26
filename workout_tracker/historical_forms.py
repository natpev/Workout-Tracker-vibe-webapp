# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Structured historical-form validation, separate from atomic storage services.

Routes collect safe field messages before calling existing completion/correction
transactions. Raw submitted strings are kept for rendering; normalized time is
used only for validation/storage. This module never writes SQLite records.
"""
import re
from . import history as h,workouts as w,catalog as c


class FormErrors(c.ValidationError):
    """Carry field messages through a transaction rollback back to the same form."""
    def __init__(self,errors):
        """Retain field-to-message mapping without accepting HTML or technical traces."""
        self.errors=errors
        super().__init__('Please correct the indicated fields before saving.')


def normalized(values):
    """Accept phone-friendly 0930 as 09:30, leaving malformed input intact."""
    result=dict(values);clock=str(result.get('workout_time','')).strip()
    result['workout_time']=clock[:2]+':'+clock[2:] if re.fullmatch(r'[0-9]{4}',clock) else clock
    return result


def occurrence_errors(values,zone):
    """Associate invalid dates, clocks, future occurrence and DST choices with fields."""
    errors={}
    try:h.parse_date(w.field(values,'workout_date'))
    except c.ValidationError as error:errors['workout_date']=str(error)
    clock=str(values.get('workout_time',''))
    if clock and not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9](?::[0-5][0-9])?',clock):
        errors['workout_time']='Choose hour 00–23 and minute 00–59 (for example 09:30).'
    if not errors:
        try:h.occurrence(w.field(values,'workout_date'),w.field(values,'workout_time'),zone,w.field(values,'fold'))
        except c.ValidationError as error:
            field='fold' if 'ambiguous' in str(error).lower() or 'earlier' in str(error).lower() else 'workout_time' if clock else 'workout_date'
            errors[field]=str(error)
    return errors


def measurement_errors(rows, values):
    """Validate the same native sets as live entry, keeping raw field names."""
    from .measurements import parse

    errors = {}
    performed = False
    for index, row in enumerate(rows):
        try:
            parsed = parse(row, h.measurement_fields(row, values, index), complete=True)
            performed |= any(item["status"] == "completed" for item in parsed["sets"])
        except w.MeasurementError as error:
            for key, message in error.fields.items():
                if key.startswith(("reps_", "duration_", "set_", "status_")):
                    kind, set_index = key.split("_")
                    name = f"{kind}_{index}_{set_index}"
                else:
                    name = f"{key}_{index}"
                errors[name] = row["name"] + ": " + message
    if not errors and not performed and values.get("confirm_all_skipped") != "yes":
        errors["confirm_all_skipped"] = "Confirm saving an entirely skipped workout."
    return errors


def values_for_rows(parent, rows, correction, display_clock, fold=""):
    """Build GET-only initial values. POST redisplay always uses the raw form."""
    values = dict(
        workout_date=parent["workout_date"],
        workout_time=display_clock(parent.get("workout_time")),
        fold=fold,
        correction_revision=str(parent.get("correction_revision", 0)),
    )
    for index, row in enumerate(rows):
        if correction:
            weight = row["actual_weight_tenths_lb"]
            values[f"weight_{index}"] = "" if weight is None else f"{weight//10}.{weight%10}"
            values[f"increase_{index}"] = "1" if row["increase_next_time"] == 1 else ""
        for number in range(row["target_sets"]):
            item = row["sets"][number] if correction else {}
            suffix = f"_{index}_{number}"
            reps = item.get("actual_reps")
            duration = item.get("actual_duration_seconds")
            values["status" + suffix] = item.get("status", "incomplete")
            values["reps" + suffix] = "" if reps is None else str(reps)
            values["minutes" + suffix] = "" if duration is None else str(duration // 60)
            values["seconds" + suffix] = "" if duration is None else str(duration % 60)
    return values
