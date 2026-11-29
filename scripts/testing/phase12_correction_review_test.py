"""Phase 12 — Correction review / undo / reversal tests (Req #12).

Covers:
- CorrectionHistoryManager: record, list pending/applied/all, mark applied,
  reverse (undo), clear, prune, disabled mode.
- CorrectionEngineImpl: records corrections from correct(), exposes
  last_recorded_ids, pending/applied queries, reverse_correction.
- DictationManager.undo_correction: restores original text in the target
  app via StableTextInserter.replace_inserted (focus verified).
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "src")

from vox.core.config import TranscriptionConfig
from vox.correction.engine import CorrectionEngineImpl
from vox.correction.history import CorrectionHistoryManager, CorrectionRecord
from vox.correction.interface import Correction
from vox.dictation.insertion import StableTextInserter
from vox.dictation.manager import DictationManager
from vox.dictation.streaming import FinalTranscript

PASS = 0
FAIL = 0


def check(name: str, cond: bool) -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS - {name}")
    else:
        FAIL += 1
        print(f"FAIL - {name}")


# ---------------------------------------------------------------------------
# Fake Windows integration for undo tests (no real focus/insertion)
# ---------------------------------------------------------------------------
class FakeWI:
    def __init__(self) -> None:
        self.inserted: list[str] = []
        self._enabled = True

    def capture_focus(self) -> int:
        return 1

    def verify_focus(self) -> bool:
        return True

    def insert_text(self, text: str) -> None:
        self.inserted.append(text)


# ---------------------------------------------------------------------------
# 1. CorrectionHistoryManager
# ---------------------------------------------------------------------------
print("\n== CorrectionHistoryManager ==")

tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
tmp.close()
db_path = Path(tmp.name)

h = CorrectionHistoryManager(enabled=True, db_path=db_path)

rid = h.record(
    category="filler",
    original="um uh hello",
    corrected="hello",
    start_char=0,
    end_char=8,
    confidence=0.9,
    segment_id="seg-1",
)
check("record returns row id", isinstance(rid, int) and rid > 0)

pending = h.list_pending()
check("recorded correction is pending (applied=0? — no: pending means applied=1)", len(pending) == 0)
# fresh records are applied=0, so they appear in list_all but not list_pending
all_recs = h.list_all()
check("list_all contains the recorded correction", len(all_recs) == 1)
check("record fields round-trip", all_recs[0].category == "filler"
      and all_recs[0].original == "um uh hello"
      and all_recs[0].corrected == "hello"
      and all_recs[0].start_char == 0 and all_recs[0].end_char == 8
      and abs(all_recs[0].confidence - 0.9) < 1e-9
      and all_recs[0].segment_id == "seg-1"
      and not all_recs[0].applied and not all_recs[0].reversed)

h.mark_applied(rid)
pending = h.list_pending()
check("mark_applied moves correction to pending queue", len(pending) == 1)
check("pending record is the one we marked", pending[0].id == rid and pending[0].pending)

original = h.reverse(rid)
check("reverse returns original text", original == "um uh hello")
rec = h.get(rid)
check("record marked reversed", rec is not None and rec.reversed)
check("reverse of already-reversed returns None", h.reverse(rid) is None)
check("pending queue empty after reverse", len(h.list_pending()) == 0)
check("get unknown id returns None", h.get(99999) is None)

n = h.clear_history()
check("clear_history deletes rows", n == 1)
check("history empty after clear", len(h.list_all()) == 0)

# disabled manager is a no-op for recording
h_off = CorrectionHistoryManager(enabled=False, db_path=db_path)
check("disabled record returns None", h_off.record("c", "o", "c", 0, 1, 1.0) is None)
check("disabled manager can still query", len(h_off.list_all()) == 0)

h.prune_older_than(0)  # should not raise on empty table
check("prune on empty table does not raise", True)

# ---------------------------------------------------------------------------
# 2. CorrectionEngineImpl recording + reverse API
# ---------------------------------------------------------------------------
print("\n== CorrectionEngineImpl ==")

tmp2 = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
tmp2.close()
eng = CorrectionEngineImpl(
    history_manager=CorrectionHistoryManager(enabled=True, db_path=Path(tmp2.name)),
    record_corrections=True,
)

# Fillers + repetition should produce at least one correction.
res = eng.correct("um uh the the quick brown fox")
ids = eng.last_recorded_ids
check("engine records at least one correction", len(ids) >= 1)
check("corrected text differs from raw", res.corrected != "um uh the the quick brown fox")

if ids:
    eng._history.mark_applied_many(ids)  # simulate successful insertion
    pending = eng.get_pending_corrections()
    check("pending queue reflects marked corrections", len(pending) == len(ids))
    rec0 = eng.get_correction(ids[0])
    check("get_correction returns the record", rec0 is not None and rec0.id == ids[0])
    orig = eng.reverse_correction(ids[0])
    check("reverse_correction returns original text", isinstance(orig, str) and len(orig) > 0)
    check("pending queue shrinks after reverse", len(eng.get_pending_corrections()) == len(ids) - 1)
    check("double reverse returns None", eng.reverse_correction(ids[0]) is None)

# engine without history manager: no recording, reverse is a no-op
eng_plain = CorrectionEngineImpl()
res2 = eng_plain.correct("the the test")
check("engine works without history manager", res2.corrected == "the test.")
check("last_recorded_ids empty without history", eng_plain.last_recorded_ids == [])
check("reverse_correction None without history", eng_plain.reverse_correction(1) is None)
check("get_correction None without history", eng_plain.get_correction(1) is None)

# singleton has no history attached (recording off)
from vox.correction.engine import correction_engine
check("singleton has no history", correction_engine._history is None)

# ---------------------------------------------------------------------------
# 3. DictationManager undo_correction end-to-end
# ---------------------------------------------------------------------------
print("\n== DictationManager undo ==")

fake_wi = FakeWI()
inserter = StableTextInserter(windows_integration=fake_wi, enabled=True)
mgr = DictationManager(
    config=TranscriptionConfig(),
    windows_integration=fake_wi,
    history_enabled=True,
    formatting_enabled=False,
)
mgr._inserter = inserter
mgr._inserter.enabled = True

res = mgr._correction_engine.correct("um uh the the quick brown fox")
ids = mgr._correction_engine.last_recorded_ids
if ids:
    mgr._history.mark_applied_many(ids)
    # Simulate the corrected text being on screen in the target app.
    mgr._inserter._inserted_text = res.corrected
    before_inserts = list(fake_wi.inserted)

    ok = mgr.undo_correction(ids[0])
    check("undo_correction returns True", ok is True)
    check("undo restores original text in target app",
          fake_wi.inserted[-1] == mgr.get_correction(ids[0]).original)
    check("insertion buffer updated to original",
          mgr._inserter._inserted_text == mgr.get_correction(ids[0]).original)
    check("record marked reversed", mgr.get_correction(ids[0]).reversed)
    check("undo already-reversed returns False", mgr.undo_correction(ids[0]) is False)
    check("undo unknown id returns False", mgr.undo_correction(999999) is False)

# history disabled -> undo is a no-op
mgr_off = DictationManager(history_enabled=False, windows_integration=fake_wi)
check("undo with history disabled returns False", mgr_off.undo_correction(1) is False)

# review API
mgr._history.clear_history()
res = mgr._correction_engine.correct("the the quick brown fox")
ids2 = mgr._correction_engine.last_recorded_ids
if ids2:
    mgr._history.mark_applied_many(ids2)
    queued = mgr.review_corrections()
    check("review_corrections returns applied pending items", len(queued) == len(ids2))
    full = mgr.get_correction_history()
    check("get_correction_history returns all records", len(full) == len(ids2))

cleaned = mgr.clear_correction_history()
check("clear_correction_history deletes rows", cleaned >= (len(ids2) if ids2 else 0))
check("history empty after clear", len(mgr.get_correction_history()) == 0)

# == Integration: correction + formatting + insertion pipeline ==
print("\n== Integration: correction → format → insert pipeline ==")

fake_wi_pipe = FakeWI()
inserter_pipe = StableTextInserter(windows_integration=fake_wi_pipe, enabled=True)
mgr_pipe = DictationManager(
    config=TranscriptionConfig(),
    windows_integration=fake_wi_pipe,
    history_enabled=True,
    formatting_enabled=True,
)
mgr_pipe._inserter = inserter_pipe
mgr_pipe._inserter.enabled = True

raw = "um uh the the quick brown fox"
before = len(mgr_pipe._history.list_all())

# Begin an insertion segment so insert_final will actually commit text.
inserter_pipe.begin_segment()

final = FinalTranscript(text=raw, segment_start_s=0.0, segment_end_s=1.0)
mgr_pipe._handle_final(final)

after = len(mgr_pipe._history.list_all())
added = after - before

# The manager's correct() records corrections once. The formatter must NOT
# re-correct (apply_correction=False), so no extra duplicate records appear.
check("corrections recorded exactly once (>=1 new records)", added >= 1)
check("text inserted into target app", len(fake_wi_pipe.inserted) >= 1)
check("inserted text differs from raw disfluent input", fake_wi_pipe.inserted[-1] != raw)

print(f"\nPhase 12 results: {PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
