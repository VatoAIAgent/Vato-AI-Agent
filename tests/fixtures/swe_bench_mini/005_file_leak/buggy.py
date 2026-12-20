"""Math utility — known ZeroDivisionError bug."""


def safe_divide(a: float, b: float) -> float | None:
    """Return a / b, or None if b is zero.

    Bug: raises ZeroDivisionError when b == 0.
    """
    return a / b
