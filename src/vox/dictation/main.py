#!/usr/bin/env python3
"""Main entry point for the dictation UI."""
import sys
from PySide6.QtWidgets import QApplication
from vox.dictation.ui.dictation_window import DictationWindow

def main():
    """Launch the dictation UI."""
    app = QApplication(sys.argv)
    window = DictationWindow()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()