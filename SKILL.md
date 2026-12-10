---
name: ethercat-diagnostics
description: "Checked facts and a decoder for diagnosing an EtherCAT network. Load before answering any question about a network or device that is not communicating properly: models invent register addresses and code meanings, and pick the wrong cable from the error counters. Covers slaves stuck in INIT, PREOP or SAFEOP, AL status and AL status codes, working counter (WKC, WcState) errors and lost frames, CRC, RX and lost-link error counters and locating the bad cable or connector from them, DL status and link problems, TwinCAT DevState and slave State words, SDO abort codes, sync manager watchdog and distributed clock (DC) sync errors. TwinCAT is the master covered in depth; the method and the tool apply to any master. Not for drive state machines and statuswords (cia402-motion), NC axis configuration (twincat-motion), PLC code (twincat-st), or reading and checking ESI/ENI device description files (ethercat-esi); never writes safety (FSoE, TwinSAFE) logic."
---

# ethercat-diagnostics

> **Reference material only. Not for safety functions.** Findings are suggestions for a
> qualified engineer to check on the machine, not a verified diagnosis.

## Goal

Find where and why an EtherCAT network is failing — which slave, which port, which
cause — from the diagnostics the master exposes.

**Scope and safety.** Output is a draft for a qualified engineer. Never generate or modify
logic that implements a safety function (FSoE, TwinSAFE); refer to the safety controller
instead. Never claim a fault is confirmed unless the user measured it on the machine.

## Rules that override everything else

1. **Never guess a register address, a bit or a code.** Decode every value with the tool. If
   it is not in the tool, not in `references/` and not in the user's data, say so and point
   to the device documentation. A code the tool calls unknown or vendor-specific stays
   unknown: never give it the meaning of a neighbouring code.
2. **Read only. Never change a running network.** This skill works from what the user
   pastes, exports or reads off a screen. Do not write registers, clear counters, request
   states, restart a master or activate a configuration; tell the user what to do and why.
   Every one of those can stop a machine. When you run on the engineering PC and can reach
   the master, you may **read** its diagnostics yourself instead of asking for pastes:
   TwinCAT over ADS, read commands only, with the reads listed in
   `references/masters/twincat.md`. Never an ADS write or read-write, a raw EtherCAT command
   or an SDO download.
3. **Never switch off or lengthen a watchdog to make an error go away**, and never suggest
   a sync manager watchdog of 0. The watchdog is what puts outputs in their safe state when
   communication stops. Find why the data stopped arriving.
4. **Name a slave and a port, not "check the network".** The answer a technician needs is
   "reseat the cable between slave 2 and slave 3".
5. **Locate from the counters with the tool, not by eye.** The fault is at the *first* port
   with errors along the path the frame takes, not at the port with the highest count, and
   a frame passes a slave's ports in the order A, D, B, C, not A, B, C, D.
6. **Hardware before configuration, when the network was running.** A slave that reports a
   watchdog or sync error (0x001B, 0x001A, 0x002C, 0x0032) after having run is often the
   victim of a cable fault upstream. Check lost frames and port counters before touching its
   settings. A slave that never reached OP after a change is the opposite: configuration
   first.
7. **Ask for the readings you need** (states, AL status code, counters, what changed)
   instead of listing everything that could be wrong.
8. **Say which master.** Where to read a value differs per master. TwinCAT is in
   `references/masters/twincat.md`. For another master, give the register or object and say
   that where to read it in that tool is not covered here.

## Tool

`scripts/ecdiag.py` needs only Python 3.8+ (`py -3` on Windows). It reads values and files;
it never talks to a network.

```bash
python3 scripts/ecdiag.py al 0x001B                # AL status code (register 0x0134)
python3 scripts/ecdiag.py state 0x14               # AL status (0x0130)
python3 scripts/ecdiag.py dl 0x5A33                # DL status (0x0110): link per port
python3 scripts/ecdiag.py sdo 0x06090011           # CoE SDO abort code
python3 scripts/ecdiag.py emcy 0x8188 0x11         # CoE emergency: code class, error register
python3 scripts/ecdiag.py twincat state 0x0101     # TwinCAT slave State (InfoData.State)
python3 scripts/ecdiag.py twincat devstate 0x0C01  # TwinCAT master DevState
python3 scripts/ecdiag.py twincat topology <folder>  # prev/prev_port for localise, from .xti files
python3 scripts/ecdiag.py localise counters.csv [--baseline before.csv]
```

- Values: `0x..` and `16#..` are hex, digits alone are decimal. The output repeats the value
  in hex; check it is the one the user meant. `--json` on every command. Exit 1 means
  "unknown code" or "errors found", 2 means bad input.
- **`al`** gives the meaning, the state change on which the slave raises it, whether that
  makes it a configuration or a runtime problem, what to check, and which of three
  independent lists carry the code. The lists disagree on a few codes; the output says when
  a code rests on one list only.
- **`localise`** takes one CSV row per slave with its per-port counters, and optionally how
  the slaves are cabled. It walks the path the frame takes and names the cable segment.
  **You write the CSV** from whatever the user has: a pasted table, a screenshot, a PLC
  export. Format and method: `references/hardware-counters.md`. Give `--baseline` whenever
  the user has two readings: counts that did not rise are history, not a fault. Under
  TwinCAT add each slave's `State` word as `tc_state`: a link that stays down raises no
  counter, and only the state words show it.
- **`emcy`**: write the values in hex with `0x`. TwinCAT's logger prints them in hex
  without it, and the tool refuses bare digits rather than read them as decimal.

## Workflow

Work through `references/triage.md` in order; a later step's fix is wrong while an earlier
one is open. In short:

1. **Master.** Is the link up, are frames being lost, is the master itself reporting a
   fault? (TwinCAT: `DevState`, lost frames.)
2. **States.** Which slaves are not in OP, or carry the error bit? Start at the first one
   from the master.
3. **Why it refused.** Decode its AL status code. Configuration class: compare the
   configuration with the device. Runtime class: go to step 4 before blaming the slave.
4. **Counters.** If frames are lost, the working counter is wrong or slaves drop out now and
   then: collect the port error counters and run `localise`.
5. **Identity.** A slave stuck in INIT or PREOP after a swap: compare vendor, product code
   and revision (CoE 0x1018) with the configuration. Some drives change product code with
   their operating mode; identical devices swapped pass the check unless the serial is
   checked (0x1018:04).
6. **Clocks.** Sync errors with clean counters: master timing and DC settings.

## What EtherCAT is not

Generic fieldbus advice gets these wrong; correct them when they come up.

- EtherCAT runs on 100 Mbit/s full-duplex Ethernet. There is **no baud rate, word length or
  parity** setting, and no termination resistor.
- Slaves have **no IP address** (exception: Ethernet over EtherCAT, EoE). They are addressed
  by their position in the network or by a station address the master assigns.
- Clock sync uses **Distributed Clocks (DC)**, not PTP.
- EtherNet/IP is a different fieldbus.
- An unmanaged office switch does not belong between EtherCAT slaves.

## Where to read next

| Question | Read |
|---|---|
| Anything not communicating: the order to work in, and the traps | `references/triage.md` |
| Error counters, frame path, the CSV for `localise`, when a count is a fault | `references/hardware-counters.md` |
| Where each value is in TwinCAT, and what TwinCAT does on its own | `references/masters/twincat.md` |

## Hand-offs

- **What a device's ESI file says** (which PDOs can be mapped, revisions, sync modes): the
  **ethercat-esi** skill. Reached from mapping codes (0x001D, 0x001E, 0x0024, 0x0025) and
  identity questions. Without it, answer from the live data only and say the ESI was not
  checked.
- **A drive that is in OP with a valid working counter but will not enable or move**:
  **cia402-motion** (statusword, controlword, 0x603F) or **twincat-motion** (NC axis, MC_
  blocks). A drive that is *not* in OP stays here.
- **Writing or reviewing PLC code**, including diagnostics code: **twincat-st**.

None of these is required. Without one, say which skill would own the question and answer
the network part.
