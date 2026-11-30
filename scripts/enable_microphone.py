#!/usr/bin/env python
"""Enable microphone recording for Project Vox.

This script updates the persistent settings to allow microphone recording,
bypassing the default privacy-disabled state. Run once, then launch the
admin console or the dictation app normally.

Usage:
    python scripts\enable_microphone.py

After running, you can immediately start dictation without needing to
open the Admin Console first.
"""
from vox.settings.manager import load_settings, save_settings


def main() -> None:
    print("Project Vox - Enable Microphone Recording")
    print("=" * 50)

    settings = load_settings()
    old_value = settings.privacy.microphone_recording_allowed
    settings.privacy.microphone_recording_allowed = True
    save_settings(settings)

    new_value = settings.privacy.microphone_recording_allowed
    print(f"Microphone recording setting: {old_value} -> {new_value}")
    print("Settings saved. You can now start dictation immediately.")
    print("Run 'python -m vox.admin.console' to adjust other privacy settings if needed.")


if __name__ == "__main__":
    main()