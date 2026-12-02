# Field test: one sitting at a TwinCAT bench

**Test bench only. Never a production machine.** Two steps pull a network cable on a running
EtherCAT network, one clears error counters and one activates a changed configuration. The
person at the PC does all of that, by hand, on a bench where nothing can move and no output
matters. The skill itself stays read-only: it never asks a user to do any of this on their
machine.

## What this is for

`references/masters/twincat.md` was written from documentation, not from a TwinCAT
installation, and marks what the documentation leaves open. This sitting answers those
points, and tests once, with a fault whose place is known, whether `ecdiag.py localise` can
be trusted.

| Open point | Answered in step |
|---|---|
| 1. What the Online view's CRC column counts, and the port order in one cell | 2, 3, 6 |
| 2. Raw reads of 0x0300 and following with *Log CRC Counters* on, and off | 3, 6 |
| 3. The real `Tc2_EtherCAT` block names | 9 |
| 4. The *Startup Checking* defaults | 8 |
| 5. Where the AL status code is shown | 5 |
| 6. How *Previous Port* reads for a network that is not one line | 1 |
| 7. How the same topology is stored in the project files (`PortABoxInfo`) | 7 |
| The induced fault: does `localise --baseline` name the segment | 3, 4, 6 |

A little over an hour in all; steps 0 to 6 take about 45 minutes. **If time runs short, do
steps 0 to 6 and stop**: they hold the fault test and points 1, 2, 5 and 6, which decide
whether `localise` can be trusted. Steps 7 to 9 need no running network and can be done
later, also on another PC with the same project.

## Rules

- **Record, do not fix.** Do not edit `SKILL.md`, `references/` or `scripts/`. If the tool or
  a page is wrong, that is the result; the fix follows from your results.
- **Results go in `research/field-test-results.md`**: copy `results-template.md` there and
  fill it in. `research/` is gitignored. Do not commit it; hand the file back.
- **Keep identities out of the results**, as `CLAUDE.md` asks: no AMS NetIds, IP or MAC
  addresses, host or user names, local paths, serial numbers, customer or machine names. Do
  not paste a `.xti` or `.tsproj`, and no screenshots: type or paste the lines asked for.
  Product names are fine (`EK1100`, `EL2008`). If a box has another name than the default,
  write it as `Coupler 1`, `Term 3 (EL1008)`, `Drive 1`.
- **Never guess a result.** A step that cannot run is `NOT RUN`, with the reason. Copy cell
  contents and messages exactly as shown, including commas, spaces and hex digits.
- **Menu names here are from the documentation** for TwinCAT 3.1 and may differ on your
  build. Where they do, write down the real name: that is a result too.

**Statuses**: `CONFIRMED` (as the page says), `DIFFERENT` (record what you saw), `PARTIAL`,
`NOT RUN` (say why).

## Before you start

| Need | For |
|---|---|
| A Windows PC with TwinCAT 3.1 XAE and a bench network it runs in Run mode | everything |
| A network that is **not one line**: a coupler with terminals whose second network socket feeds a second coupler with terminals. A junction or a drive with a branch is welcome as well | steps 1, 3, 6, 7 |
| At least one output terminal behind the second coupler, with nothing connected that matters | step 5 |
| Python 3.8 or later (`py -3`) and this repository on the PC | steps 4, 5, 6, 7 |
| A PLC project in the solution (an empty one will do) | step 9 |

A bench with only one coupler still answers everything except points 6 and 7: mark those
parts `PARTIAL`, and pull the cable between the PC and the coupler in steps 3 and 6.

Names used below, with a bench as described:

- **the test cable**: the network cable from the first coupler's second socket to the second
  coupler's IN socket
- **U**: the slave at the upstream end of the test cable (the first coupler)
- **D**: the slave at the downstream end (the second coupler)

## Steps

### 0. Set up (5 min)

1. Open the bench project in XAE, activate it and let the network reach OP.
2. Copy `results-template.md` to `research/field-test-results.md`.
3. Fill in the header: date, the commit of this repository (`git rev-parse --short HEAD`),
   the TwinCAT build (*Help > About*), and the list of slaves in the order of the I/O tree,
   with product names only.

### 1. Previous Port (point 6, 5 min)

Click each slave in the I/O tree, open its **EtherCAT** tab, read the **Previous Port**
field.

Record, per slave: the text of the field exactly as shown, and whether the field is greyed
out or can be changed. Do not change it. For U, also write down which physical socket the
test cable is in (the label printed on the device, for example `X2 OUT`).

Then open the EtherCAT device (the master) > **EtherCAT** tab > **Topology**. Record in one
or two sentences what the dialog shows: is the port letter of each connection visible there?

Why it matters: the `prev` and `prev_port` columns of the `localise` CSV are filled from this
field. The branched example in `references/hardware-counters.md` assumes the second coupler
hangs on port C of the first; write down the letter your system shows.

### 2. The Online tab at rest (point 1, 6 min)

1. EtherCAT device > **EtherCAT** tab > **Advanced Settings** > **State Machine** >
   **Master Settings**. Record the name and the tick state of every option under run-time
   behaviour (expected: *Log CRC Counters* ticked). Change nothing yet.
2. In the same dialog, under **Diagnosis** > **Online View**: tick the registers `0130`,
   `0134`, `0300`, `0302`, `0304`, `0306`, `0308`, `030A`, `030C`, `0310`, `0312` (add an
   address by hand if it is not in the list) and **Show Change Counters**. Close with OK.
   Record whether XAE asks you to activate the configuration for this.
3. Open the EtherCAT device's **Online** tab. Record every column header, left to right, and
   every button and counter below the list, by name.
4. Click the button that clears the CRC counts (expected name: *Clear CRC*) and the one that
   clears the frame counters. Wait one minute with the network running.
5. Record the whole table: one line per slave with every column. This is reading **R0**.
   Record *Lost Frames* and *Tx/Rx Errors* as well.
6. For U, for D and for the last terminal of the network: open the slave's **Online** tab and
   record the **DLL Status** line of each port (A to D).

What to look at: how many numbers a CRC cell holds, how they are separated, and whether that
number matches the count of ports that have a link in item 6. If R0 is not all zero after a
minute, the bench has a fault of its own: record it and carry on, the baseline takes care
of it.

### 3. The induced fault, default settings (points 1 and 2, 8 min)

1. At D's IN socket, pull the test cable out until the link LED goes dark, wait two seconds,
   push it back in, and wait until every slave is back in OP. Do this **five times**.
2. Record the whole Online table again, every column: reading **R1**. Record *Lost Frames*
   and *Tx/Rx Errors*.

Do not clear anything afterwards.

What this answers:

- **Port order.** D's only disturbed port is its IN port, A. U's only disturbed port is the
  one named in D's *Previous Port* (step 1). The position of the non-zero number in D's and
  U's CRC cell is therefore the position of that port. Write the order you conclude, or
  "could not be decided" with the reason.
- **What the column counts.** Slaves behind D see damaged frames only second-hand. If their
  CRC cells stayed at zero, the column leaves forwarded errors out. Step 6 completes this.
- **Raw registers under TwinCAT.** The `0300` and following columns next to a non-zero CRC
  cell: zero, or not?

### 4. Does `localise` name the test cable? (5 min)

Write R0 and R1 as two CSV files next to the results, `before.csv` and `after.csv`, in the
format of `references/hardware-counters.md`. One row per slave in the order of the Online
tab, `prev` and `prev_port` from step 1, the CRC counts in `A_crc` to `D_crc` using the port
order from step 3. If the order could not be decided, assume the numbers stand in the order
A, B, C, D and say so in the results. Leave a cell empty for a port the cell does not show.

The shape, with made-up counts (your port letters may differ):

```csv
slave,name,prev,prev_port,A_crc,B_crc,C_crc
1,Coupler 1,master,,0,0,3
2,Term 2 (EL1008),1,B,0,0,
3,Term 3 (EL2008),2,B,0,,
4,Coupler 2,1,C,5,0,
5,Term 5 (EL2008),4,B,0,,
```

Then, from the root of this repository:

```
py -3 scripts\ecdiag.py localise after.csv --baseline before.csv
```

Record both files and the complete output. `CONFIRMED` if the *FAULT LOCATION* line names
the connection between U and D and nothing else; otherwise `DIFFERENT`.

### 5. Where the AL status code shows (point 5, 6 min)

1. Open the logger: the **Error List** and the **Output** window (*View* menu; in the Output
   window choose the TwinCAT source). Clear both.
2. Pull the test cable out at D and leave it out for ten seconds. While it is out, record
   from the EtherCAT device's Online tab: the *State* column and the `0130` and `0134`
   columns of U, of D and of one output terminal behind D. In the I/O tree, record the
   online value of **InfoData > State** of D.
3. Push the cable back in. Watch the Online tab while the slaves come back.
4. Record, once everything is in OP again:
   - every line the logger showed, in order, with box names replaced where needed and
     anything that looks like a NetId removed. Which lines carry an AL status code, as a
     number, as text, or both?
   - the `0130` and `0134` columns of D and of the output terminal: do they still show a
     code, or is it gone?
   - on the output terminal's own **Online** tab: *Current State*, *Requested State* and any
     error text. Is a code shown there?
   - the change-counter columns of every slave.
5. Decode what you recorded and note whether the tool's reading fits what happened:
   `py -3 scripts\ecdiag.py twincat state <InfoData State of D>` and, for each AL status code
   seen, `py -3 scripts\ecdiag.py al <code>`.

If no AL status code appeared anywhere, that is the result: say what was shown instead.

### 6. The same fault with Log CRC Counters off (points 1 and 2, 12 min)

1. In the dialog of step 2, untick **Log CRC Counters**. Record whether XAE needs *Activate
   Configuration* for it, do what it needs, and let the network reach OP.
2. Record the whole Online table: reading **R2**. Is the CRC column still there, and does it
   still show numbers? Record the register columns exactly as shown, with all hex digits.
3. Repeat the fault of step 3: five times out and in at D's IN socket.
4. Record the whole table again: reading **R3**.
5. Write R2 and R3 as `raw-before.csv` and `raw-after.csv`, now with the raw columns. If a
   register column shows a 16-bit word: at `0300` (port A), `0302` (B), `0304` (C) and
   `0306` (D) the low byte is `_invalid` and the high byte `_rx`; at `0308` the low byte is
   `A_fwd` and the high byte `B_fwd`, at `030A` the same for C and D; at `0310` the low byte
   is `A_lost` and the high byte `B_lost`, at `0312` the same for C and D. If the columns
   look different, do not convert: record them and mark the step `PARTIAL`.

   ```csv
   slave,name,prev,prev_port,A_invalid,A_rx,A_fwd,B_invalid,B_rx,B_fwd,C_invalid,C_rx,C_fwd
   ```

6. `py -3 scripts\ecdiag.py localise raw-after.csv --baseline raw-before.csv`. Record both
   files and the complete output, with the same verdict as in step 4.
7. Click the clear button for the CRC counts once more. Record whether the register columns
   go back to zero.
8. Tick **Log CRC Counters** again, activate if needed, and check that the network is in OP.
   Record that the setting is back.

What this answers: whether the registers hold their counts with the setting off; which of
invalid frame, RX error and forwarded error rose on U, on D and behind D; and, set against
step 3, what the CRC column adds up.

### 7. The topology in the project files (point 7, 5 min)

*Save All* first. Then, from the root of this repository:

```
py -3 evals\field-test\xti_ports.py <folder that holds the .tsproj>
```

The script only reads. Per box it prints the file, the nesting depth, the box Id, the name
and the port attributes of the `EtherCAT` element; of every other attribute it prints the
name only.

Record the output, with box and file names replaced where they are not the defaults. Leave
the folder path out. If the script prints nothing useful, open the `.tsproj` (or the `.xti`
of a box) in an editor, search for `PortABoxInfo`, and record per box: its `Id`, its name,
and every attribute whose name contains `Port`.

Together with step 1 this shows how the *Previous Port* of each box is encoded.

### 8. Startup Checking defaults (point 4, 4 min)

Two dialogs. Change nothing.

1. EtherCAT device > **EtherCAT** tab > **Advanced Settings** > **State Machine** > **Slave
   Settings**: the group *Startup Checking*.
2. One terminal nobody has reconfigured > **EtherCAT** tab > **Advanced Settings** >
   **General** > **Behavior**: the group *Startup Checking*.

Record, for both: each check by name with its tick state (expected: vendor ID, product code,
revision number, serial number), and what any list next to the revision check is set to.
Record also how the slaves came into the project: by a scan, or added by hand. If a drive or
another device type shows other ticks than the terminal, record that device too.

### 9. The Tc2_EtherCAT block names (point 3, 8 min)

No code and no runtime needed.

1. In the PLC project: **References** > **Add library** > `Tc2_EtherCAT`. Open it in the
   Library Manager. Record the library version.
2. Find the blocks for the jobs below and record each exact name. For the two CRC blocks,
   record also the names and types of the inputs and outputs: is the result one number per
   slave or one per port, and in which order are the ports?

| Job | Name the documentation suggests |
|---|---|
| CRC errors of all slaves | `FB_EcGetAllSlaveCrcErrors` |
| CRC errors of one slave, per port | `FB_EcGetSlaveCrcError`, `FB_EcGetSlaveCrcErrorEx` |
| States of all slaves | `FB_EcGetAllSlaveStates` |
| State of one slave | `FB_EcGetSlaveState` |
| Abnormal state changes of all slaves | `FB_EcGetAllSlaveAbnormalStateChanges` |
| Last protocol error (the SDO abort code) | `FB_EcGetLastProtErrInfo` |
| Master state | `FB_EcGetMasterState` |
| Raw register read | `FB_EcPhysicalReadCmd` |

Tick each name that exists exactly so, correct the ones that differ, and add any block for
the same jobs that is not in the table. Remove the library again if the bench project should
stay as it was.

### 10. Wrap up (4 min)

1. Check the bench: *Log CRC Counters* ticked, the test cable seated, every slave in OP.
2. Fill every field of the results file, `NOT RUN` with its reason included.
3. Add what was wrong or unclear in this brief: menu names, steps that did not work.
4. Read the file once more for identities (Rules), then hand it back.
