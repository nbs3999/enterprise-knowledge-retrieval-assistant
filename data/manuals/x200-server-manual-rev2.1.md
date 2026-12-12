# X200 Rack Server — Installation and Troubleshooting Manual
Document: X200-MAN-REV2.1 | Revision 2.1 | Published 2025-06 | Status: CURRENT
(Synthetic document for evaluation. Supersedes Rev 1.0.)

## 1. Overview
The X200 is a 2U rack server with dual hot-swap power supplies (PSU-1, PSU-2), six fan modules
(FM-1 to FM-6) and a baseboard management controller (BMC). Ambient operating range: 10–35 °C.

## 2. Error codes

### 2.1 E501 — Over-temperature
Raised when the chassis sensor exceeds 45 °C. Check airflow, blanking panels and ambient temperature.

### 2.2 E503 — Service Unavailable (fan controller lockout)
E503 means the fan controller has entered thermal lockout after it stopped responding. Typical symptoms:
the server stays on but the BMC web console shows "Service Unavailable", and fan LEDs blink amber.

Procedure:
1. Check the status LED on each fan module FM-1 to FM-6. Note any module showing amber.
2. Reseat the fan module reported by `x200ctl diag --fans`. Wait 30 seconds, then re-check.
3. If E503 persists, update BMC firmware to version 3.4.0 or later. Versions 3.3.x and earlier
   can raise spurious E503 lockouts on fan controller FC-7 (see Release Notes 3.4.0).
4. If E503 recurs after three full power cycles, replace PSU-1 and re-test.

Do not replace the backplane for E503 alone. Backplane replacement is only indicated when the
diagnostic output reports a backplane fault (code BP-xx).

### 2.3 E510 — PSU redundancy lost
One PSU has failed or is unplugged. Replace the failed PSU; the server keeps running on the remaining unit.

## 3. Firmware update
Use the BMC web console → Maintenance → Firmware. Upload the signed image. Do not power off during the
update (about 6 minutes). Rollback to the previous image is available from the same page for 24 hours.

## 4. Factory reset of the BMC
Hold the BMC reset button for 10 seconds. The BMC returns to default credentials printed on the service tag.
Change the password at first login.

## 5. Warranty
See FAQ: Warranty and RMA.
