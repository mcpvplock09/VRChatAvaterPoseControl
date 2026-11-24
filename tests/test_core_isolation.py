from __future__ import annotations

import sys


def test_core_never_imports_pyqt():
    before = {
        name
        for name in sys.modules
        if name == "PyQt6" or name.startswith("PyQt6.") or name == "PyQt5" or name == "PySide6"
    }
    import minito_oscpose.core

    after = {
        name
        for name in sys.modules
        if name == "PyQt6" or name.startswith("PyQt6.") or name == "PyQt5" or name == "PySide6"
    }
    assert after - before == set()

