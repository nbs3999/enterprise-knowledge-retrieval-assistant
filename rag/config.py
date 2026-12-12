"""Central configuration: env loading, models, and tunable hyperparameters.

Tuned values (cutoffs) live in evaluation/tuned_params.json and are written by
`python -m evaluation.tune_cutoff`. Defaults below are placeholders used only until tuning has run.
"""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = ROOT / "state"
TUNED_PATH = ROOT / "evaluation" / "tuned_params.json"


def load_env() -> None:
    """Load KEY=VALUE pairs from .env into os.environ without overriding existing variables."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


load_env()

# Only Anthropic models are reachable with the provided OpenRouter key (org guardrail).
MODEL_CHEAP = os.environ.get("MODEL_CHEAP", "anthropic/claude-haiku-5.5")
MODEL_STRONG = os.environ.get("MODEL_STRONG", "anthropic/claude-sonnet-5.5")
MODEL_JUDGE = os.environ.get("MODEL_JUDGE", "anthropic/claude-haiku-5.5")

# Generation
TEMPERATURE = 0.1       # bounded, consistent support answers
MAX_TOKENS = 1200       # headroom: the cheap model spends ~150 reasoning tokens that count toward this limit
LLM_TIMEOUT_S = 30
RETRIEVER_TIMEOUT_S = 10

# Retrieval
# Per-version top-k (kept per-version so each can be tuned). Evidence: evaluation/sweep_results.jsonl.
# k=3 looked fine on document-level recall but missed the exact E503 section (chunk-level evidence recall 0.95,
# and the confidence gate then refused the headline E503 question). k=5 gives evidence recall 1.0 for V2.
TOP_K = {"v1": 5, "v2": 5, "v3": 5}   # V3 = 5 hybrid seeds + up to 3 graph-added passages
RRF_K = 60              # standard reciprocal-rank-fusion constant
CANDIDATES = 15         # per-retriever candidate pool before fusion
CONF_W_DENSE = 0.6      # confidence = 0.6 * cosine + 0.4 * query-term coverage
CONF_W_COVER = 0.4
TOP_SOURCE_SHARE = 0.4  # guaranteed share of the context character budget for the best chunk
CONTEXT_CHAR_BUDGET = 3000
CONTEXT_CHAR_BUDGET_V3 = 4800  # V3 carries up to 3 extra graph passages

# Router
COMPLEXITY_THRESHOLD = 2
SPEND_CEILING_USD = float(os.environ.get("SPEND_CEILING_USD", "0.50"))

DEFAULT_CUTOFFS = {"v1": 0.30, "v2": 0.30, "v3": 0.30}


def cutoffs() -> dict:
    """Return per-version "I don't know" cutoffs, from tuned params when available."""
    if TUNED_PATH.exists():
        try:
            return {**DEFAULT_CUTOFFS, **json.loads(TUNED_PATH.read_text(encoding="utf-8")).get("cutoffs", {})}
        except (json.JSONDecodeError, OSError):
            pass
    return dict(DEFAULT_CUTOFFS)
