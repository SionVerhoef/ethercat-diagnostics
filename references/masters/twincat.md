# TwinCAT 3 as the master

Where each value of `../triage.md` is found in TwinCAT, and what TwinCAT does by itself
that changes how the values read. Menu names are from TwinCAT 3.1 (XAE); they can differ
slightly between builds.

**Partly verified.** Checked on one test bench under TwinCAT 3.1 build 4024.55, with cable
pulls as the only fault: the Online tab, the topology (*Previous Port* and the project
files), what a link loss shows, and where the AL status code does and does not appear.
Still from Beckhoff's documentation only, and marked where they occur: what the CRC column
adds up and the order of its values, whether TwinCAT clears the frame error registers, the
*Startup Checking* defaults, and the inputs and outputs of the `Tc2_EtherCAT` blocks.

## The three things to look at first

| Variable | Where | Healthy | Decode |
|---|---|---|---|
| `DevState` | Inputs of the EtherCAT device (the master) | 0 | `ecdiag.py twincat devstate <value>` |
| `State` | `InfoData` of each slave | 8 | `ecdiag.py twincat state <value>` |
| `WcState` | Inputs of each slave | 0 | 0 = data valid, 1 = data invalid |

- `State` is **not** the AL status register. The low byte is the state plus TwinCAT's own
  flags; the high byte describes the link. 0x0101 (257) is "INIT, not present": what a slave
  behind a pulled cable reads. Decode it with the tool; do not read it as an AL status.
- `WcState` = 1 means the datagram that carries this slave's data came back with a wrong
  working counter. The inputs keep their last values. Every slave in the same datagram shows
  1 together; TwinCAT groups slaves into datagrams by *sync unit*, and the slave's EtherCAT
  settings let you assign it to one of its own.
- The master also offers `FrmXWcState` (`Frm0WcState`, …): the same information for a whole
  frame.
- These variables update with the task. Link them into the PLC and log or latch them to
  catch a dropout that is over before anyone looks.

## The Online tab of the EtherCAT device

Lists every slave with its number, address, name, state and CRC count. Below the list: the
buttons *Init*, *Pre-Op*, *Safe-Op*, *Op*, *Clear CRC* and *Clear Frames*, and the master's
counters *Send Frames*, *Frames / sec*, *Lost Frames* and *Tx/Rx Errors*, each for cyclic
and queued frames. Requesting a state or clearing a count is the user's action, not this
skill's.

- **State** shows the state plus a marker. On the bench: `OP LNK_MIS B` on the slave whose
  port B had lost its link, `INIT NO_COMM` on every slave behind it. The documentation also
  describes `ERR` for a slave in error.
- **CRC.** One value per port that has a link: three on a junction with ports A, B and D in
  use, one on the last slave of a line. *Not verified*: which of the slave's counters it
  adds up, and in which order the values stand; a cable pull produced no count to tell.
  Until that is settled, a non-zero value in a cell with several values does not name a
  port: put the values in the `_crc` columns of the `localise` CSV in the letter order of
  the open ports, and say that the order was assumed. The column disappears when *Log CRC
  Counters* is off.
- **Changes** (when switched on, see below): two numbers, `state changes/not present`. The
  second rises by one each time the master loses the slave, on that slave and on every slave
  behind it, and not when the slave comes back. It reads `0/1` after start-up, and *Clear
  CRC* and *Clear Frames* do not reset it.
- **Register columns** (`Reg:0310` and so on, when switched on): see *Reading a register*.
- **Lost frames.** Frames that did not return or returned damaged. The first sign of a
  physical problem.
- **Tx/Rx errors.** Errors at the network card of the PC, not on the EtherCAT cable.

Columns are chosen in the EtherCAT device > **EtherCAT** tab > **Advanced Settings** >
**Diagnosis** > **Online View**: *Show Change Counters (State Changes / Not Present)* and a
list of registers. Changing them needs no activation.

### Master settings that change the counts

**Advanced Settings** > **State Machine** > **Master Settings**, group *Run-Time
Behaviour*: *Log Topology Changes*, *Log CRC Counters*, *Log Error Counters (only for
testing)* (off on the bench), *ReInit after Communication Error*, *Show Input Toggle
Information*. Switching *Log CRC Counters* needs no activation.

According to the documentation, with *Log CRC Counters* on (the default) TwinCAT reads the
slaves' frame error registers, adds them up in the CRC column and clears them in the slaves,
so they cannot stop at 255. A raw read of 0x0300 and following then shows 0 even on a
faulty network. *Not verified*: no frame error occurred on the bench. What was seen:

- The lost-link registers (0x0310, 0x0312) are **not** cleared that way: they kept their
  count with the setting on.
- **Clear CRC also sets the slaves' lost-link registers back to 0.** Ask for a reading
  before anyone clears anything, then a second one later, and use `--baseline`.

## A slave that drops out

A connector pulled, a cable broken or a device without power is a **link loss, not a frame
error**. On the bench, eleven cable pulls left no invalid frame, RX error, forwarded error,
CRC count, lost frame or Tx/Rx error on any slave. An empty CRC column does not rule a
dropout out.

While the link is down:

- the slave on the upstream side shows `OP LNK_MIS <port>` in the *State* column;
- every slave behind the break shows `INIT NO_COMM`, `---` in its register columns, and
  `State` 0x0101 in its `InfoData`;
- the Output window (TwinCAT source) logs one warning for the whole range:
  `'<first> (<addr>) - <last> (<addr>)' Communication interrupted`.

When it comes back, TwinCAT brings the slaves back to OP by itself and logs one message per
slave: `'<slave> (<addr>)' Communication re-established`. The **Error List hides these
messages by default**; read the Output window.

**No AL status code** appears for a link loss: not in the logger, not in the 0x0134 column
(0 before and after). Do not ask for one; ask for the evidence that is there:

- The **not present** count of the `Changes` column: it rose on the slave behind the break
  and on every slave behind that, and nowhere else. The first slave in that group is behind
  the break. Give the counts as `not_present` to `ecdiag.py localise` with a `--baseline`.
- The **lost-link register** of the slave on the far side of the break (0x0310 for ports A
  and B): it counted every pull at its IN port. The EK1122 at the near side counted nothing
  on its own port. A count on one side only is normal and still names the connection.
  Whether other couplers and junctions count on their own side is not known.

## Topology: the Previous Port field

Each slave's **EtherCAT** tab has a **Previous Port** field: the box this slave's IN port is
connected to, and its port. It reads `<box name> - <letter>`, followed by the socket label
where the port has an RJ45 socket: `Junction 1 (EK1122) - B 'X2'`. That is `prev` and
`prev_port` of the `localise` CSV. The field is greyed out except where there is a choice,
such as a box on a junction port.

**Read the letter; do not assume port C.** On an EK1100 coupler the second network socket is
port C. On an EK1122 junction the socket X2 is port **B** and X1 is port **D**.

A box that is not an EtherCAT slave, such as the EK1200 E-bus supply of an embedded PC, has
no EtherCAT tab and no row in the Online tab, but the box after it names it as *Previous
Port*. In the CSV, write `master` (or that box's own upstream slave) instead.

### The same topology in the project files

`ecdiag.py twincat topology <project folder>` reads them, changes nothing, and prints the
`slave,name,prev,prev_port` rows for the `localise` CSV, numbered in Online-tab order. It
leaves out disabled boxes and EK1200 boxes (mark any other box without an Online row with
`--not-slave "<name>"`), and stops with an error on anything it does not recognise instead
of guessing. Its first line gives the number of slaves and the first and last name: check
them against the Online tab, and check the *Previous Port* of one slave on a junction or a
second coupler port, before trusting the rows. A project with more than one EtherCAT device
needs `--device "<name>"`. The encoding below was confirmed on one build only.

What it reads, for reading by hand:

- Each EtherCAT device's boxes are in `_Config/IO/Device N (EtherCAT).xti` as nested `<Box>`
  elements, in the order of the I/O tree, which is the order of the Online tab. The box
  `Id`s are not in that order.
- `<EtherCAT … PortABoxInfo="#xPPIIIIII">`: the low 24 bits are the `Id` of the box this
  box's port A is connected to; the high byte is that box's port, `00` = A, `01` = B,
  `02` = C, `03` = D. `#x00ffffff` is the master. There is no `PortB…`, `PortC…` or
  `PortDBoxInfo`.
- `<EtherCAT … PortPhys="n">`: one hex digit per port, port A in the lowest: `1` = Ethernet
  (RJ45), `3` = E-bus, `0` = none. An EK1100 reads `0x131`, an EK1122 `0x1313`.
- A box with `Disabled="true"` stays in the file with an outdated `PortABoxInfo`, and the next
  box points past it. Skip disabled boxes.

## Reading a register

The Online tab shows registers as columns, by address and name: `0300 'CRC A'` to `0306
'CRC D'`, `0308 'Forw. CRC A/B'`, `030A 'Forw. CRC C/D'`, `030C 'Proc. CRC/PDI Err'`, `0310
'Link Lost A/B'`, `0312 'Link Lost C/D'`, `0130 'AL Status'`, `0134 'AL Status Code'`. It is
the practical way to see one register on every slave at once.

- A cell holds the 16-bit word in hex and decimal: `0x0503 (1283)`. For 0x0300–0x0306 the low
  byte is the invalid-frame count and the high byte the RX-error count; for 0x0308, 0x030A,
  0x0310 and 0x0312 the low byte is the first port of the pair and the high byte the second.
- The bench showed **at most eight register columns** at once. For a full set, read twice:
  0130, 0134, 0300, 0302, 0308, 030C, 0310, 0312 first; 0304, 0306, 030A for slaves with
  ports C or D.
- `---` means **not read**, not 0. Some slaves do not answer for every register: on one
  third-party drive 0304–030C and 0312 read `---`, on an EL1252 030C did.
- The slave's **Advanced Settings** > **ESC Access** > **Memory** reads registers by address.
  When the read fails it still shows a table of zeros; its *Working Counter* field is then 0.
  Check that field before trusting a zero.

Reading is safe. The same dialogs can write; do not ask the user to write a register as a
diagnostic step.

## What TwinCAT does by itself

- **Restores states.** With the default settings the master brings a slave that dropped out
  back to its state. By the time someone looks, the slave is in OP again and the evidence is
  gone, apart from the `Changes` column and the lost-link registers. Ask for those when the
  complaint is "it drops out sometimes".
- **Checks identity at start-up.** Which of vendor ID, product code, revision and serial
  number are compared is set in the master and per slave. Beckhoff's documentation gives two
  different defaults in two places, and the project file stores only the deviations
  (`CheckProductCode`, `CheckRevisionNoType` with a number whose meaning is not known). So do
  not assume: ask the user what the dialog shows. A failed check sets bit 0x0020 in the
  slave's `State`.
- **Monitors DC sync only when asked.** `DevState` bit 0x1000 ("DC not in sync") is only
  meaningful with sync window monitoring switched on in the master's DC settings.
- **Scans.** A scan compares the devices found with the configuration and marks
  differences, including a different revision. For "configured or fitted: which is wrong?",
  a scan compared against the configuration is the evidence to ask for.

## Diagnostics from the PLC

The `Tc2_EtherCAT` library reads the same values from PLC code. Names found in the
library, version 3.3.13.0:

| Job | Block |
|---|---|
| CRC errors of all slaves | `FB_EcGetAllSlaveCrcErrors` |
| CRC errors of one slave | `FB_EcGetSlaveCrcError`, `FB_EcGetSlaveCrcErrorEx` |
| States of all slaves, of one slave | `FB_EcGetAllSlaveStates`, `FB_EcGetSlaveState` |
| How often each slave left its state, or went missing | `FB_EcGetAllSlaveAbnormalStateChanges`, `FB_EcGetAllSlavePresentStateChanges` |
| Last protocol error (the SDO abort code) | `FB_EcGetLastProtErrInfo` (result `ST_EcLastProtErrInfo`) |
| Master state | `FB_EcGetMasterState`, `FB_EcGetMasterDevState` |
| Frame counters, and clearing them | `FB_EcMasterFrameStatistic`, `FB_EcMasterFrameStatisticClearCRC`, `…ClearFrames`, `…ClearTxRxErr` |
| Topology of one slave | `FB_EcGetSlaveTopologyInfo` |
| Configured and scanned slaves | `FB_EcGetConfSlaves`, `FB_EcGetScannedSlaves` |
| Raw register read | `FB_EcPhysicalReadCmd` |
| SDO abort code as text | `FB_EcCoESdoAbortCode` |

*Not verified*: the inputs and outputs of these blocks; the jobs in the table are read from
the names. The CRC results come in the structs
`ST_EcCrcError` and `ST_EcCrcErrorEx` with members `portA` to `portD`; their types, and
whether they follow the CRC column, are not checked. Take the interface from the library
installed on the system.

Two facts that cause misdiagnosis:

- **The error number of an SDO read or write block is an ADS error code, not the SDO abort
  code.** The abort code has to be fetched separately, with `FB_EcGetLastProtErrInfo`. Do not
  pass the ADS number to `ecdiag.py sdo`.
- Slaves are addressed over ADS through the master's own AMS Net ID, with the slave's
  EtherCAT address as the port.

Writing or reviewing such PLC code belongs to the **twincat-st** skill.

## What to ask a TwinCAT user for

In this order, and only as far as needed. **Before anyone clicks *Clear CRC* or *Clear
Frames*:** a reading first, because *Clear CRC* also resets the lost-link registers.

1. `DevState` of the master, and whether the lost-frame count rises.
2. The Online tab of the EtherCAT device: state and CRC count of every slave, as pasted
   text. The *State* column text matters: `LNK_MIS B` names the port that lost its link.
3. For each slave not in OP: its `State` value and the AL status code.
4. For dropouts: the `Changes` column and the 0x0310 and 0x0312 register columns, twice,
   some minutes apart with the machine running; and the lines of the Output window (TwinCAT
   source), not the Error List.
5. For a network that is not a plain line: the *Previous Port* of each slave.
6. What changed last: device replaced, process data edited, cycle time, TwinCAT build. The
   build is in the toolbar (`Build 4024.55`) and on the TwinCAT lines of *Help > About*, not
   on the "XAE Base" line, whose version 3.1.0.0 is not the build.
