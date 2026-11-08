"""Privacy package for Project Vox (Phase 13).

Data deletion, inventory, retention enforcement, and privacy defaults
verification. All data is local-first and user-controlled.
"""

from vox.privacy.manager import (
    DataInventory,
    DataInventoryEntry,
    PrivacyManager,
    privacy_manager,
)

__all__ = [
    "DataInventory",
    "DataInventoryEntry",
    "PrivacyManager",
    "privacy_manager",
]
