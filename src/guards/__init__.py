"""A3 audit guards (AV Quant; Auditor FIX review 2026-12-06 applied)."""
from .manifest import GuardError
from .gate import guarded_append, GateError
from .gate import gate as run_gate
from .ledger import read_N, read_N_bar, log_procedure, procedure_spec_hash, tip_sha, require_procedure, ledger_grid_size, log_considered, official_breakdown, search_space_size
from .dsr import bar_yr, bar_daily, official_bar_yr, official_N, TEAM_FLOOR, NO_STATISTICAL_CLAIM
from .citation import check_citation, check_report, check_label, write_result, PROVISIONAL
from .types import is_restricted, RESTRICTED_TYPES
from .scoped_verify import scoped_verify
from . import append
