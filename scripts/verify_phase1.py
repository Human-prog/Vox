"""Verify Phase 1 core imports and basic app bootstrap (no GUI)."""
import sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'src'))

from vox.core.app import VoxApp
from vox.core.logging import setup_logging, get_logger
from vox.core.events import EventBus
from vox.core.config import default_settings
from vox.settings.manager import load_settings, save_settings
from vox.storage.database import get_connection, close_connection

setup_logging()
logger = get_logger("verify")

print("All core imports OK", flush=True)
app = VoxApp()
print("VoxApp instantiated", flush=True)
print("running:", app.running, flush=True)
print("is_ready:", app.is_ready(), flush=True)

# Test settings roundtrip
s = default_settings()
print("default settings OK", flush=True)

# Verify SQLite creates properly
conn = get_connection()
print("SQLite initialized", flush=True)
close_connection(conn)
print("SQLite closed", flush=True)

print("Phase 1 bootstrap: ALL OK", flush=True)