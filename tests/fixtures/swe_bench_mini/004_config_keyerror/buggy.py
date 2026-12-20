"""Config helper — known KeyError bug."""


def get_timeout(config: dict) -> int:
    """Return the timeout value from config.

    Bug: raises KeyError when 'timeout' key is missing.
    """
    return config["timeout"]
