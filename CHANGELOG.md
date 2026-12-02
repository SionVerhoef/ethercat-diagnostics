# Changelog

## Unreleased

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
