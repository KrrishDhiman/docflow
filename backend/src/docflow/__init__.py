"""DocFlow AI Document Processing SaaS backend package."""

__all__ = ["__version__", "status"]

__version__ = "0.1.0"


def status() -> str:
    """Return a minimal readiness status string."""
    return "ok"
