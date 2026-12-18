# Changelog

## Unreleased

- `ecdiag.py localise`: a `tc_state` column (TwinCAT `InfoData.State`). Names the
  connection in front of each group of slaves that is missing now, confirmed by the
  upstream slave's link flag (no link, or link without communication), and lists other
  link flags and slaves below OP. `not_present` is also read against the first slave's count, with
  or without a baseline, so a link that stays down is no longer reported as "No errors
  found". Found on a production machine where two equal readings hid 24 missing slaves.
- `ecdiag.py emcy <code> [<register>]`: the CiA 301 class of a CoE emergency code and the
  bits of the error register; refuses bare digits, which TwinCAT's logger prints in hex.
- `ecdiag.py twincat topology`: a device named `__FILENAME__` in its `.xti` takes the file
  name.
- `references/masters/twincat.md`, from a read-only session on a production machine under
  build 4026.28: reading the master over ADS (which reads, at which address, what never to
  send), an empty Online tab caused by a wrong device NetId, link without communication,
  the logger's lines, the product code checked by default, `CheckRevisionNoType` values
  (meaning still open), swapped identical devices, `PortPhys` stored in decimal, and the
  `Tc2_EtherCAT` blocks of library version 3.8.2.0, and member types confirmed on
  version 3.4.3.0.
- `references/triage.md`: link without communication, the swap test and checking serials
  afterwards, product codes that change with a drive's operating mode, CoE emergencies and
  the 0x10F3 diagnosis history.
- `SKILL.md`: an agent on the engineering PC may read the master over ADS, read commands
  only.
- `evals/questions.md`: eight cases and two traps from the production field test, synthetic.
- `evals/field-test/sitting-3.md`: a brief for the next bench sitting with only the open
  points: the topology reader against *Previous Port*, `localise` with real not-present
  counts, a lost link on the near side of other couplers, the *Startup Checking* mapping,
  the `Tc2_EtherCAT` block interfaces and the master's *Topology* dialog, with a results
  form.
- `ecdiag.py twincat topology <project folder>`: reads the TwinCAT project files and prints
  the `slave,name,prev,prev_port` rows for `localise`, from `PortABoxInfo`. Leaves out
  disabled boxes and boxes that are not slaves (EK1200, or `--not-slave`), refuses unknown
  ports, missing or disabled upstream boxes and boxes kept in files of their own, and
  prints the slave count and first and last name to check against the Online tab. Reads
  UTF-8 and UTF-16; standard library only; tests use synthetic XML.
- `references/masters/twincat.md` checked on a TwinCAT 3.1 build 4024.55 test bench: the
  Online tab's columns and buttons, *Previous Port* (read the letter: EK1122 X2 = B,
  X1 = D), the topology encoding in the project files (`PortABoxInfo`, `PortPhys`,
  disabled boxes), and a new section on a slave that drops out: no AL status code and no
  CRC count, evidence in the *not present* change counter and the far side's lost-link
  register. Also the eight-column limit, `---` = not read, the memory view's zero table on
  a failed read, *Clear CRC* resetting the lost-link registers, and the `Tc2_EtherCAT`
  block names of library version 3.3.13.0. CRC column port order, the startup checks and the block
  interfaces remain unverified and are marked.
- `ecdiag.py localise`: a `not_present` column per slave. With `--baseline`, the first
  slave in path order whose count rose, with every slave behind it rising at least as
  much, names the connection into it; otherwise a suspicion.
- `ecdiag.py localise`: a count missing from the baseline is no longer taken as a rise from
  0; it is used whole and listed in a note.
- `ecdiag.py localise`: when nothing is found, the note no longer claims TwinCAT clears the
  registers unless raw frame error registers were given, and, without link data, says that
  a clean link loss leaves no CRC count and asks for the lost-link and not-present counts.
  The lost-link advice says a count on one side of a connection is normal.
- `references/hardware-counters.md`: link loss leaves no frame error, the `not_present`
  column, and port letters on EK1100 and EK1122.
- `evals/field-test/`: the cable pull is a link-loss test; verdicts accept the *Lost link*
  and *Went missing together* sections; no AL status code expected; Output window instead
  of the Error List; register columns in two batches of eight; the build's place; boxes
  that are not slaves; the memory view's working counter; a path for a PC without a bus; an
  optional case for a real bad contact. `xti_ports.py` shows only `Port…`/`…BoxInfo`
  attributes, decodes `PortPhys` and marks disabled boxes.
- `evals/field-test/`: a brief for one sitting at a TwinCAT test bench that settles the open
  points of `references/masters/twincat.md` and checks `localise` against one induced
  fault, with a results template and a read-only helper that lists the port attributes in
  the project files.
- `scripts/ecdiag.py`: decoders for the AL status code, AL status, DL status, SDO abort
  codes and TwinCAT's slave `State` and master `DevState` words, and `localise`, which names
  the faulty cable segment from per-port error counters. Standard library only, with tests.
- SKILL.md rebuilt around the tool: overriding rules (read only, never guess a code, never
  disable a watchdog), the workflow, and hand-offs to the sibling skills. No longer marked
  as a draft.
- `references/`: `triage.md`, `hardware-counters.md` and `masters/twincat.md`. The tables
  that were in SKILL.md moved here or into the tool.
- Corrected against the ESC datasheet: a frame passes a slave's ports in the order 0, 3, 1,
  2; the lost-link counters are cleared separately from the frame error counters.
- README with install steps and what is and is not verified; `ATTRIBUTIONS.md`.
- CI runs the tests on Linux, Windows and Python 3.8.
- SKILL.md first draft: diagnosis workflow, AL states and common AL status codes, error and
  lost-link counters, cable-location rules, WKC, identity and DC checks.
- `evals/questions.md`: hand-scored eval set (lookups, fault location, hallucination traps).
- Repository scaffold: draft SKILL.md, contributor rules, CI frontmatter check.
