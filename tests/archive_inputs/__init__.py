# SHAMELESSLY VIBE-CODED — AI-generated with minimal human supervision. Review before trusting.
"""Build disposable pre-upgrade records. Never packaged with the service.

Some scenarios span both sides of the candidate switch. Their test helpers
select the writer by the actual open connection and always exercise the
real application services on the destination. Archive readers and logical
validation come from the migration modules, never from test replicas.
"""

from functools import wraps


def fixture_writer(service):
    """Use the historical fixture builder only against known old formats."""

    def decorate(builder):
        @wraps(builder)
        def write(db, *args, **kwargs):
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 16:
                return service(db, *args, **kwargs)
            assert 2 <= version <= 15, "Unexpected synthetic source schema"
            return builder(db, *args, **kwargs)

        return write

    return decorate
