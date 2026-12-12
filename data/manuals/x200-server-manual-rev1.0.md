# X200 Rack Server — Installation and Troubleshooting Manual
Document: X200-MAN-REV1.0 | Revision 1.0 | Published 2022-01 | Status: SUPERSEDED by Rev 2.1
(Synthetic document for evaluation. Kept to test stale-document handling.)

## 1. Overview
The X200 is a 2U rack server with dual hot-swap power supplies and six fan modules.

## 2. Error codes

### E503 — Service Unavailable
E503 indicates a failed backplane board.
Procedure:
1. Power the server down.
2. Replace the backplane board immediately.
3. Do not update BMC firmware while E503 is active.

## 3. Firmware
Firmware updates are performed from the BMC console. Do not update during an error state.
