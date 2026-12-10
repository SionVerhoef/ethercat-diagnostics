# Attributions

What this skill was built from, and what each source gave it.

## Bundled third-party content: none

Every file here is original prose, code or tables written for this skill. No third-party
file is redistributed, so no third-party notice is required. If that changes, the upstream
`LICENSE` goes next to the files and a row goes here, in the same commit. `CLAUDE.md` says
which licences may ship at all.

## Documentation and code consulted

The ETG specifications (ETG.1000 and others) are available to members only and were not
used. Register addresses, bit positions and code values are stated as facts, as the sources
below give them; every label and every piece of advice is written for this skill.

| Source | Licence | How it was used |
|---|---|---|
| Beckhoff, EtherCAT Slave Controller hardware data sheet, Section I (technology) and Section II (register description) | All rights reserved | Read. Port numbering, frame processing order, error counters and how errors are forwarded, DL status, AL status, watchdog and DC registers, restated. |
| Beckhoff, EtherCAT System Documentation | All rights reserved | Read. Which AL status codes exist and on which state change each is raised; TwinCAT behaviour (state restore, CRC counter logging, start-up checks, sync window monitoring, Previous Port), restated. |
| Beckhoff Information System, `Tc2_EtherCAT` library documentation | All rights reserved | Read. The bits of the slave state and link state words and of `DevState`, restated. |
| [SOEM](https://github.com/OpenEtherCATsociety/SOEM) (`ec_print.c`) | GPL-3.0 or commercial (read only) | Cross-check only: which AL status and SDO abort code numbers it lists. No code or text copied. |
| [ethercrab](https://github.com/ethercrab-rs/ethercrab) (`al_status_code.rs`, `abort_code.rs`) | MIT OR Apache-2.0 as declared (read only) | Cross-check only: which code numbers it lists. No code or text copied. |
| [CANopenNode](https://github.com/CANopenNode/CANopenNode) (`301/CO_Emergency.h`) | Apache-2.0 (read only) | The CiA 301 emergency error code classes and error register bits used by `ecdiag.py emcy`, restated as facts. CiA 301 itself was not read. No code or text copied. |

The AL status code table in `scripts/ecdiag.py` records, per code, which of the Beckhoff
manual, SOEM and ethercrab list it. They differ on a handful of codes.

## Trademarks

EtherCAT® is a registered trademark and patented technology, licensed by Beckhoff Automation
GmbH, Germany. TwinCAT®, TwinSAFE® and Beckhoff® are registered trademarks of and licensed
by Beckhoff Automation GmbH. CANopen® is a registered EU trademark of CAN in Automation e.V.
Other product and company names are trademarks of their owners.

All are used nominatively — to identify the technology this skill works with. None of these
organisations is affiliated with this project or endorses it. This project claims no
conformance to any of their specifications and uses none of their logos.
