# Field test results

Copy this file to `research/field-test-results.md` (gitignored) and fill it in. Steps:
`evals/field-test/README.md`.

No identities: no AMS NetIds, IP or MAC addresses, host or user names, local paths, serial
numbers, customer or machine names. No `.xti` or `.tsproj` files and no screenshots: only the
lines asked for, with box names as `Coupler 1`, `Term 3 (EL1008)`, `Drive 1`.

Status per step: `CONFIRMED`, `DIFFERENT`, `PARTIAL` or `NOT RUN` (with the reason).

## 0. Setup

| | |
|---|---|
| Date | |
| Commit of this repository (`git rev-parse --short HEAD`) | |
| TwinCAT build (toolbar, or a TwinCAT line in *Help > About*) | |
| Runtime on | local PC / bench IPC (model only) |
| Tested on a bench, nothing connected that can move | yes / no |

Slaves in the order of the I/O tree, product names only. Mark U and D (the two ends of the
test cable).

| No | Name | Product | U / D |
|---|---|---|---|
| 1 | | | |

## 1. Previous Port

Status:

| No | Name | *Previous Port*, exactly as shown | Greyed out? |
|---|---|---|---|
| 1 | | | |

- Socket of U that holds the test cable (label on the device):
- What the *Topology* dialog shows, and whether port letters are visible there:

## 2. The Online tab at rest

Status:

- Run-time options under *Master Settings*, each with its tick state:
- Did ticking Online View registers need an activation?
- Column headers of the Online tab, left to right:
- Buttons and counters below the list:
- A CRC cell exactly as shown, for a slave with one, two and three connected ports:

Reading R0 (one minute after clearing), every column:

```
```

- *Lost Frames* / *Tx/Rx Errors*:

DLL Status:

| Slave | Port A | Port B | Port C | Port D |
|---|---|---|---|---|
| U | | | | |
| D | | | | |
| Last terminal | | | | |

## 3. The induced fault, default settings

Status:

Reading R1 (after five times out and in at D), every column:

```
```

- *Lost Frames* / *Tx/Rx Errors*:
- CRC cell of U, before → after:
- CRC cell of D, before → after:
- **Port order in a CRC cell**, as concluded (or "could not be decided", and why):
- Does a cell show a number for every port, or only for connected ports?
- CRC cells of the slaves behind D: zero or not?
- Register columns `0300` and following next to a non-zero CRC cell: zero or not?

## 4. `localise` on the Online view counts

Status:

- Port order used for the CSV (found in step 3 / assumed A, B, C, D):

`before.csv`:

```csv
```

`after.csv`:

```csv
```

Complete output of `ecdiag.py localise after.csv --baseline before.csv`:

```
```

- Does the tool name the connection between U and D, and only that (*FAULT LOCATION*,
  *Lost link* or *Went missing together*)?

## 5. Where the AL status code shows

Status:

While the cable was out:

| Slave | *State* column | `0130` | `0134` |
|---|---|---|---|
| U | | | |
| D | | | |
| Output terminal behind D | | | |

- **InfoData > State** of D while out, and what `ecdiag.py twincat state` made of it:

After plugging in again:

Output window lines (TwinCAT source), in order (names replaced, NetIds removed):

```
```

- Which lines carry an AL status code, and as number, text or both?
- `0130` / `0134` of D and of the output terminal afterwards:
- Output terminal's own Online tab: *Current State*, *Requested State*, error text:
- Change-counter columns (header names and values per slave):
- Each AL status code seen, what `ecdiag.py al` said, and whether that fits:
- So the AL status code can be read in: logger / slave Online tab / register column (strike
  what does not apply, add what is missing)

## 6. The same fault with Log CRC Counters off

Status:

- Did unticking *Log CRC Counters* need *Activate Configuration*?
- Is the CRC column still shown, and does it still count?

Reading R2 (before), every column, hex digits as shown:

```
```

Reading R3 (after five times out and in at D):

```
```

- Which counters rose on U (port, and invalid / RX / forwarded / lost link):
- Which rose on D:
- Which rose behind D:
- So the CRC column of step 3 adds up: invalid frame only / invalid + RX / also forwarded /
  cannot say

`raw-before.csv`:

```csv
```

`raw-after.csv`:

```csv
```

Complete output of `ecdiag.py localise raw-after.csv --baseline raw-before.csv`:

```
```

- Does the tool name the connection between U and D, and only that (*FAULT LOCATION*,
  *Lost link* or *Went missing together*)?
- Did the clear button set the register columns back to zero, `0310`/`0312` included?
- *Log CRC Counters* ticked again and network in OP: yes / no

## 7. The topology in the project files

Status:

- Are the boxes stored in the `.tsproj` itself or in a file per box?

Output of `xti_ports.py` (names replaced where needed, no folder path):

```
```

## 8. Startup Checking defaults

Status:

- Slaves came into the project by: scan / added by hand

| Check, name as shown | Master > Slave Settings | A terminal > Behavior | Another device type, if different |
|---|---|---|---|
| Vendor ID | | | |
| Product code | | | |
| Revision number (and the list next to it) | | | |
| Serial number | | | |

## 9. The Tc2_EtherCAT block names

Status:

- `Tc2_EtherCAT` version:

| Job | Exact name in the library | As the brief suggests? |
|---|---|---|
| CRC errors of all slaves | | |
| CRC errors of one slave, per port | | |
| States of all slaves | | |
| State of one slave | | |
| Abnormal state changes of all slaves | | |
| Last protocol error | | |
| Master state | | |
| Raw register read | | |

- Inputs and outputs of the CRC blocks (names and types; per slave or per port; port order):
- Other blocks for the same jobs:

## 10. Wrap up

- Bench left as found (*Log CRC Counters* ticked, cable seated, all in OP): yes / no
- Wrong or unclear in the brief (menu names, steps that did not work):
- Anything else seen that the skill should know:
