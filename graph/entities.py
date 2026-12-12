"""Closed entity catalog for the support-desk knowledge graph.

A closed catalog (rather than free-form LLM entity extraction) keeps node identities canonical, so the same
error code mentioned in a manual, a release note and a ticket becomes ONE node. That shared node is what makes
multi-hop retrieval possible.
"""
import re

# canonical id -> (kind, regex). Order does not matter; every pattern is searched.
CATALOG: dict[str, tuple[str, str]] = {
    # products
    "X200": ("Product", r"\bX200\b"),
    "R7": ("Product", r"\bR7\b(?!-)"),
    # error codes
    "E501": ("ErrorCode", r"\bE501\b"),
    "E503": ("ErrorCode", r"\bE503\b"),
    "E510": ("ErrorCode", r"\bE510\b"),
    "R7-DNS-02": ("ErrorCode", r"\bR7-DNS-02\b"),
    "R7-WAN-07": ("ErrorCode", r"\bR7-WAN-07\b"),
    "BP-xx": ("ErrorCode", r"\bBP-xx\b"),
    # components
    "Fan module": ("Component", r"\bfan modules?\b|\bFM-\d\b"),
    "Fan controller FC-7": ("Component", r"\bFC-7\b|\bfan controller\b"),
    "PSU-1": ("Component", r"\bPSU-1\b"),
    "PSU-2": ("Component", r"\bPSU-2\b"),
    "PSU": ("Component", r"\bPSUs?\b|\bpower supply\b"),
    "Backplane": ("Component", r"\bbackplane\b"),
    "BMC": ("Component", r"\bBMC\b"),
    "Blanking panels": ("Component", r"\bblanking panels?\b"),
    "WAN cable": ("Component", r"\bWAN cable\b|\bWAN port\b"),
    "Upstream DNS": ("Component", r"\bupstream DNS\b|\bDNS server\b"),
    "ISP profile": ("Component", r"\bISP profile\b"),
    "Wi-Fi band": ("Component", r"\b2\.4 GHz\b|\b5 GHz\b"),
    # firmware / procedures
    "Firmware 3.4.0": ("Firmware", r"\b3\.4\.0\b"),
    "Firmware 3.3.x": ("Firmware", r"\b3\.3\.x\b"),
    "Firmware rollback": ("Procedure", r"\brollback\b|\bRollback\b"),
    "Factory reset": ("Procedure", r"\bfactory reset\b|\breset button\b|\bRESET button\b"),
    "RMA": ("Procedure", r"\bRMA\b"),
    "Warranty": ("Policy", r"\bwarranty\b"),
}
_COMPILED = {k: (kind, re.compile(rx, re.IGNORECASE if k not in ("BP-xx",) else 0)) for k, (kind, rx) in CATALOG.items()}
TICKET_RE = re.compile(r"\bT-\d{5}\b")

PREDICATES = ["CAUSED_BY", "FIXED_BY", "NOT_FIXED_BY", "INVOLVES", "AFFECTS", "RESOLVED_BY", "LIMITED_BY"]


def find_entities(text: str) -> list[str]:
    """Canonical ids of every catalog entity (and ticket id) mentioned in `text`, in catalog order."""
    found = [cid for cid, (_k, rx) in _COMPILED.items() if rx.search(text)]
    found += sorted(set(TICKET_RE.findall(text)))
    return found


def kind_of(entity_id: str) -> str:
    if entity_id in CATALOG:
        return CATALOG[entity_id][0]
    return "Ticket" if TICKET_RE.fullmatch(entity_id) else "Unknown"
