from docflow import __version__, status


def test_smoke() -> None:
    assert __version__ == "0.1.0"
    assert status() == "ok"
