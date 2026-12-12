# R7 Enterprise Router — User Manual
Document: R7-MAN-REV3 | Published 2024-11 | Status: CURRENT
(Synthetic document for evaluation.)

## 1. Default settings
Default management IP: 192.168.1.1. Default admin username: admin. Admin password is printed on the label.

## 2. Factory reset
Hold the RESET button for 10 seconds with the router powered on. All settings return to defaults.

## 3. Error codes

### R7-DNS-02 — DNS resolution failure
The router cannot resolve names through its configured upstream DNS server.
1. Open Network → WAN → DNS.
2. Set the primary upstream DNS server to a reachable resolver (for example 10.0.0.53 on the corporate network).
3. Click Apply and run the built-in DNS test.

### R7-WAN-07 — No WAN link
Check the WAN cable, then confirm the ISP profile under Network → WAN → Profile.

## 4. Wi-Fi bands
The R7 supports 2.4 GHz and 5 GHz. Change the band under Wireless → Radio.
