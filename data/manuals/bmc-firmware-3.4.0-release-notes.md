# BMC Firmware 3.4.0 — Release Notes
Published 2025-05 | Applies to: X200 servers | Status: CURRENT
(Synthetic document for evaluation.)

## Fixes
- Fixed spurious E503 thermal lockouts caused by fan controller FC-7 reporting stale tach values.
  Affected units: X200 with BMC firmware 3.3.x or earlier. Upgrade to 3.4.0 resolves this.
- Fixed BMC web console timing out during firmware upload on slow networks.

## Known issues
- Firmware rollback is unavailable after a PSU firmware change. Update PSU firmware separately.

## Upgrade guidance
Upgrade to 3.4.0 before replacing hardware for E503. Replacing the backplane does not fix the FC-7 defect.
