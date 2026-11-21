"""A run the curator cancelled.

``RunCancelled`` is a ``BaseException``: the pipeline catches ``Exception`` in
many places to record a failed request or to fall back to the template
drafter, and a cancel must pass through all of them to the run itself."""

CANCELLED = "cancelled by the curator"


class RunCancelled(BaseException):
    """Raised at the next check point once the curator cancels a run."""
