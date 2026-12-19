"""Authenticated GET-only board surface; all storage access is read-only.

Shared backend for the legacy dashboard tab and the Desktop Plugin SDK pane.
The host mounts this router under /api/plugins/decision-ledger/ and provides
authentication; this module adds no mutation endpoint of any kind.
"""
from fastapi import APIRouter, HTTPException, Query
# Board APIs load by file path, independently of the tool module's namespace.
import importlib.util
import importlib
import sys
from pathlib import Path
_package = "_decision_ledger_board"
if _package not in sys.modules:
    _root = Path(__file__).resolve().parent.parent / "decision_ledger"
    _spec = importlib.util.spec_from_file_location(_package, _root / "__init__.py", submodule_search_locations=[str(_root)])
    _module = importlib.util.module_from_spec(_spec)
    sys.modules[_package] = _module
    _spec.loader.exec_module(_module)
ReceiptReader = importlib.import_module(_package + ".reader").ReceiptReader
LedgerError = importlib.import_module(_package + ".core").LedgerError
import sqlite3


def _ledger_path():
    """Same derivation as the tool and consoles: profile plugin-data dir."""
    try:
        from plugins.plugin_storage import plugin_data_dir
        return plugin_data_dir("decision-ledger") / "ledger.sqlite3"
    except Exception:
        from hermes_constants import get_hermes_home
        return get_hermes_home() / "plugin-data" / "decision-ledger" / "ledger.sqlite3"


router = APIRouter()

@router.get('/receipts')
def receipts(offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=100)):
    try:
        return ReceiptReader(_ledger_path()).page(offset, limit)
    except (LedgerError, sqlite3.Error, OSError) as error:
        raise HTTPException(status_code=409, detail='The ledger could not be read. No records were changed.') from error
