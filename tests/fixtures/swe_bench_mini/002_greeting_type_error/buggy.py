"""Greeting utility — known type error bug."""


def greet(name) -> str:
    """Return a greeting string.

    Bug: raises TypeError when name is not a str.
    """
    return "Hello " + name
