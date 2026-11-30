# TwinCAT 3 as the master

Where each value of `../triage.md` is found in TwinCAT, and what TwinCAT does by itself
that changes how the values read. Menu names are from TwinCAT 3.1 (XAE); they can differ
slightly between builds.

**Not verified on a live system.** This page was written from Beckhoff's documentation, not
from a TwinCAT installation. Points the documentation leaves open are marked.

## The three things to look at first

| Variable | Where | Healthy | Decode |
|---|---|---|---|
| `DevState` | Inputs of the EtherCAT device (the master) | 0 | `ecdiag.py twincat devstate <value>` |
| `State` | `InfoData` of each slave | 8 | `ecdiag.py twincat state <value>` |
| `WcState` | Inputs of each slave | 0 | 0 = data valid, 1 = data invalid |

- `State` is **not** the AL status register. The low byte is the state plus TwinCAT's own
  flags; the high byte describes the link. 0x0101 is "INIT, not present". Decode it with the
  tool; do not read it as an AL status.
- `WcState` = 1 means the datagram that carries this slave's data came back with a wrong
  working counter. The inputs keep their last values. Every slave in the same datagram shows
  1 together; TwinCAT groups slaves into datagrams by *sync unit*, and the slave's EtherCAT
  settings let you assign it to one of its own.
- The master also offers `FrmXWcState` (`Frm0WcState`, …): the same information for a whole
  frame.
- These variables update with the task. Link them into the PLC and log or latch them to
  catch a dropout that is over before anyone looks.

## The Online tab of the EtherCAT device

Lists every slave with its address, name, current state and an error count, and the
master's own counters.

- **State** shows the current state and a marker for an error, such as `SAFEOP ERR`. The
  slave's own *Online* tab shows the current state, the requested state and lets a user
  request states. Requesting a state is the user's action, not this skill's.
- **AL status code.** TwinCAT writes it to the logger (the error list / output window) when
  a state change fails or a slave drops out, as number and text. To read it at any time,
  read register 0x0134 (see *Reading a register* below). Decode the number with the tool
  rather than relying on the text.
- **CRC column.** A count of frame errors per port of each slave. The documentation does
  not say whether it is the invalid-frame counter alone or includes RX errors, nor in which
  order several ports are printed in one cell. Enter these counts in the `_crc` columns of
  the `localise` CSV, and confirm the port order on the system before trusting it.
- **Lost frames.** Frames that did not return or returned damaged. The first sign of a
  physical problem.
- **Tx/Rx errors.** Errors at the network card of the PC, not on the EtherCAT cable.

### TwinCAT clears the slaves' counters

By default the master setting **Log CRC Counters** is on. TwinCAT then reads the error
registers of the slaves itself, adds them up in the Online view, and **clears the registers
in the slaves** so they cannot stop at 255.

Consequences:

- A raw read of 0x0300 and following normally shows 0 under TwinCAT, even on a faulty
  network. Zero there proves nothing. Use the counts in the Online view.
- To see the registers themselves, the setting has to be switched off. That is a
  configuration change the user makes and activates deliberately.
- The Online view counts since the last start or the last clear. Clearing there is the
  user's action; ask for a reading before and after instead, and use `--baseline`.

## Topology: the Previous Port field

Each slave's **EtherCAT** tab has a **Previous Port** field: the name and port (A–D) of the
device this slave is connected to. That is exactly `prev` and `prev_port` of the `localise`
CSV. For a network with couplers that use their second network socket, junctions or
branches, ask the user for this field per slave, or for a view of the topology dialog.

The project files (`.xti`, `.tsproj`) hold the same information, but this skill does not
parse them yet.

## Reading a register

The slave's **Advanced Settings** has an ESC memory view that reads registers by address.
The Online view of the master can also show extra registers as columns, which is the
practical way to see one register for all slaves at once, for example 0x0130, 0x0134,
0x0110 or 0x092C.

Reading is safe. The same dialogs can write; do not ask the user to write a register as a
diagnostic step.

## What TwinCAT does by itself

- **Restores states.** With the default settings the master tries to bring a slave that
  dropped out back to its state. By the time someone looks, the slave is in OP again and
  the evidence is gone. The Online view can show **change counters** per slave (a setting
  under the master's advanced diagnosis settings): how often a slave left its state. Ask
  for those when the complaint is "it drops out sometimes".
- **Checks identity at start-up.** Which of vendor ID, product code, revision and serial
  number are compared is set in the master and per slave. Beckhoff's documentation gives
  two different defaults in two places, so do not assume: ask the user what the dialog
  shows. A failed check sets bit 0x0020 in the slave's `State`.
- **Monitors DC sync only when asked.** `DevState` bit 0x1000 ("DC not in sync") is only
  meaningful with sync window monitoring switched on in the master's DC settings.
- **Scans.** A scan compares the devices found with the configuration and marks
  differences, including a different revision. For "configured or fitted: which is wrong?",
  a scan compared against the configuration is the evidence to ask for.

## Diagnostics from the PLC

The `Tc2_EtherCAT` library has function blocks that read the same values from PLC code:
master state, the states of all slaves, per-slave error counts, abnormal state changes,
configured and scanned slaves, raw register reads, and SDO access. Take block names and
their inputs and outputs from the library installed on the system, not from memory: the
documentation is not consistent about every name.

Two facts that cause misdiagnosis:

- **The error number of an SDO read or write block is an ADS error code, not the SDO abort
  code.** The abort code has to be fetched separately, with the block the library provides
  for the last protocol error. Do not pass the ADS number to `ecdiag.py sdo`.
- Slaves are addressed over ADS through the master's own AMS Net ID, with the slave's
  EtherCAT address as the port.

Writing or reviewing such PLC code belongs to the **twincat-st** skill.

## What to ask a TwinCAT user for

In this order, and only as far as needed:

1. `DevState` of the master, and whether the lost-frame count rises.
2. The Online tab of the EtherCAT device: state and error counts of every slave. A
   screenshot or pasted text is fine.
3. For each slave not in OP: its `State` value and the AL status code.
4. For dropouts: two readings of the Online tab some minutes apart with the machine
   running, and the change counters.
5. For a network that is not a plain line: the *Previous Port* of each slave.
6. What changed last: device replaced, process data edited, cycle time, TwinCAT version.
