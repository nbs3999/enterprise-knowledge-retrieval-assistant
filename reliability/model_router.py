"""Model router: choose between a cheap/fast model and a stronger model with an explainable policy.

Policy (complexity score, higher = harder / riskier):
  +1  long query (> 20 words)
  +1  multi-part query (more than one '?', or ';')
  +1  reasoning keywords (why, compare, difference, root cause, troubleshoot, steps)
  +2  retrieved evidence contains a CONFLICT (stale vs current documents) — risk of a wrong answer is higher
  +1  L2 user tier (escalated cases)
  +1  borderline retrieval confidence (within 0.10 above the "I don't know" cutoff)
Route:
  score >= COMPLEXITY_THRESHOLD  -> strong model
  otherwise                      -> cheap model
Cost ceiling: once cumulative spend reaches SPEND_CEILING_USD, everything is forced to the cheap model.
"""
import re
from dataclasses import dataclass

from rag import config

REASONING_RE = re.compile(r"\b(why|compare|comparison|difference|root cause|troubleshoot|steps|procedure)\b", re.I)


@dataclass
class RouteDecision:
    model: str
    tier: str            # "cheap" | "strong"
    score: int
    reasons: list[str]

    def explain(self) -> str:
        why = "; ".join(self.reasons) if self.reasons else "simple query"
        return f"{self.tier} model ({self.model}) — score {self.score}: {why}"


class ModelRouter:
    def __init__(self, cheap: str = config.MODEL_CHEAP, strong: str = config.MODEL_STRONG,
                 threshold: int = config.COMPLEXITY_THRESHOLD, spend_ceiling: float = config.SPEND_CEILING_USD):
        self.cheap, self.strong = cheap, strong
        self.threshold, self.spend_ceiling = threshold, spend_ceiling
        self.spent = 0.0

    def record_cost(self, usd: float) -> None:
        self.spent += usd

    def route(self, query: str, notes: list[str] | None = None, user_tier: str = "L1",
              confidence: float | None = None, cutoff: float | None = None) -> RouteDecision:
        notes = notes or []
        score, reasons = 0, []
        if len(query.split()) > 20:
            score += 1; reasons.append("long query")
        if query.count("?") > 1 or ";" in query:
            score += 1; reasons.append("multi-part query")
        if REASONING_RE.search(query):
            score += 1; reasons.append("reasoning keywords")
        if any(n.startswith("CONFLICT") for n in notes):
            score += 2; reasons.append("conflicting documents in evidence")
        if user_tier == "L2":
            score += 1; reasons.append("L2 escalation")
        if confidence is not None and cutoff is not None and confidence < cutoff + 0.10:
            score += 1; reasons.append("borderline retrieval confidence")

        if self.spent >= self.spend_ceiling:
            return RouteDecision(self.cheap, "cheap", score, reasons + [f"spend ceiling ${self.spend_ceiling:.2f} reached"])
        if score >= self.threshold:
            return RouteDecision(self.strong, "strong", score, reasons)
        return RouteDecision(self.cheap, "cheap", score, reasons)
