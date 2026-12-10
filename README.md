# ethercat-diagnostics

An agent skill for diagnosing EtherCAT networks: slaves stuck below OP, AL status codes,
working counter errors, error counters, bad cables and sync problems, down to which slave
and which port.

> **Not affiliated with or endorsed by Beckhoff Automation GmbH & Co. KG or the EtherCAT
> Technology Group**, nor by any device manufacturer named here. Product and standard names
> are used only to describe what this skill works with.
>
> **Safety.** This skill produces engineering suggestions, not a validated diagnosis.
> Machines can crush, cut and kill. A network fault can leave outputs and drives in a state
> nobody expects. Never use its output for safety functions (FSoE, TwinSAFE, STO): those
> belong in a certified safety controller configured and validated per ISO 13849 /
> IEC 62061. Never disable a watchdog to keep a machine running. Check every finding on the
> real machine. Responsibility for the machine stays with whoever commissions it.

**Status: pre-release, heading for v0.1.** Usable; tried on one test bench and, read-only, on
one production machine.
What is verified and what is not: [Status](#status).

## What is in it

- `SKILL.md`: the rules an agent follows, and where to read next.
- `references/triage.md`: the order to work in, from the master outwards, and the common
  misdiagnoses.
- `references/hardware-counters.md`: the error counters, the path a frame takes, and how to
  locate a fault from them.
- `references/masters/twincat.md`: where each value is in TwinCAT 3, and what TwinCAT does
  by itself that changes how the values read.
- `scripts/ecdiag.py`: the tool below.
- `evals/questions.md`: questions for checking an assistant against the skill by hand.

TwinCAT is the only master covered in depth so far. The method, the registers and the tool
apply to any master; a page per master goes in `references/masters/`.

## Install

```bash
# Claude Code, in your project
git clone https://github.com/SionVerhoef/ethercat-diagnostics .claude/skills/ethercat-diagnostics
```

or as a submodule, so the version is pinned with your project:

```bash
git submodule add https://github.com/SionVerhoef/ethercat-diagnostics .claude/skills/ethercat-diagnostics
```

For every project on your machine, clone into `~/.claude/skills/ethercat-diagnostics`
instead. `SKILL.md` must sit directly in that folder. Claude loads the skill by itself when
a question is about an EtherCAT network that is not communicating properly.

The skill hands questions at its edges to sibling skills by name: **ethercat-esi**,
**cia402-motion**, **twincat-motion** and **twincat-st**. None is required.

## The tool

Needs nothing but Python 3.8 or newer (`py -3` on Windows). It reads the values and files
you give it and never talks to a network.

```bash
python3 scripts/ecdiag.py al 0x001B                # AL status code
python3 scripts/ecdiag.py state 0x14               # AL status: state and error bit
python3 scripts/ecdiag.py dl 0x5A33                # DL status: link per port
python3 scripts/ecdiag.py sdo 0x06090011           # CoE SDO abort code
python3 scripts/ecdiag.py emcy 0x8188 0x11         # CoE emergency: code class, error register
python3 scripts/ecdiag.py twincat state 0x0101     # TwinCAT slave State word
python3 scripts/ecdiag.py twincat devstate 0x0C01  # TwinCAT master DevState
python3 scripts/ecdiag.py twincat topology <folder>  # prev/prev_port for localise, from .xti files
python3 scripts/ecdiag.py localise counters.csv --baseline before.csv
```

- **Decoders** match a code exactly. A code that is not in the table is reported as
  unknown, or as vendor-specific from 0x8000, never with the meaning of the code next to
  it. The AL status code table records which of three independently written lists carry
  each code, because those lists do not fully agree.
- **`localise`** takes the per-port error counters of every slave as a CSV, optionally with
  how the slaves are cabled, walks the path a frame takes (ports in the order A, D, B, C)
  and names the cable segment with the first errors. With `--baseline` it uses the rise
  between two readings, so old counts do not point at the wrong cable. Format:
  `references/hardware-counters.md`.

## Status

**Verified**

- Register addresses, bit positions, counter behaviour and the frame order were checked
  against the ESC datasheet; the TwinCAT words against Beckhoff's documentation; the code
  tables against three independent lists. Sources: [ATTRIBUTIONS.md](ATTRIBUTIONS.md).
- The tool has unit tests, run in CI on Linux and Windows and on Python 3.8.

**Not verified**

- **Link losses only.** The localiser named the right connection from real counts after
  cable pulls on a TwinCAT bench (lost-link registers). On a production machine it missed
  links that stayed down; it now reads the master's State words for that (`tc_state`),
  tested on synthetic data shaped like that machine. Locating a frame error (CRC, invalid
  frame, RX error) is tested on constructed counter sets only.
- **TwinCAT partly.** `references/masters/twincat.md` was checked on one bench with
  TwinCAT 3.1 build 4024.55 and read-only on one production machine with build 4026.28;
  the points still from documentation, such as the port order of the Online view's CRC
  column, are marked there.
- **No measured effect on an assistant yet.** The eval questions are scored by hand and no
  run has been recorded.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

CI also runs `scripts/check_skill.py` on the frontmatter and `scripts/check_private.py` (no
real AMS NetId, IP or MAC address may be committed).

## Contributing

Read [CLAUDE.md](CLAUDE.md) first, human or agent. This repository is public, and anything
from a real machine (device names, NetIDs, topology exports, captures, counter dumps) is
treated as confidential: anonymise by substitution or leave it out.

## Licence

MIT — see [LICENSE](LICENSE). Sources and trademarks: [ATTRIBUTIONS.md](ATTRIBUTIONS.md).
