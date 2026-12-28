# Triage: the order to work in

Work from the master outwards and from hardware to configuration. Each step names what to
read and what it rules out. Where to read each value in TwinCAT:
`masters/twincat.md`.

First, one question decides the direction: **did this network run before?**

- **It ran, and now it drops out or stopped**: nothing in the configuration changed by
  itself. Suspect cables, connectors, supply, interference, a device, or master timing.
  Steps 1, 2, 4.
- **It never ran, or stopped after a change** (new device, replaced device, edited process
  data, new cycle time): suspect the configuration. Steps 2, 3, 5.

## 1. The master

- **Link.** No link at the master's network port: nothing else means anything yet. Cable to
  the first slave, the first slave's supply, the right network port.
- **Lost frames.** A frame that did not come back, or came back damaged. A count that
  climbs is the first sign of a physical problem. Go to step 4.
- **Transmit / receive errors at the network card.** These are losses in the PC, not on the
  cable: driver, network card, real-time settings.
- **Master state.** The master itself must be in OP and its cyclic task running. A stopped
  PLC or a breakpoint stops the outputs, and every slave with a watchdog drops to SAFEOP
  with 0x001B a moment later. That is the PLC, not the network.

## 2. Slave states

Every slave should be in OP (AL status 0x08). Decode anything else:

```bash
python3 scripts/ecdiag.py state 0x14
```

| State | Mailbox | Inputs | Outputs |
|---|---|---|---|
| INIT (1) | no | no | no |
| PREOP (2) | yes | no | no |
| SAFEOP (4) | yes | live | held safe |
| OP (8) | yes | live | live |
| BOOT (3) | firmware update only | no | no |

- Bit 4 (0x10) is the error bit: the slave refused a state the master asked for, or dropped
  back by itself. AL control (0x0120) holds what the master asked for.
- **Start with the first slave from the master that is not in OP.** If every slave from one
  position onwards is missing, the fault is the connection in front of the first missing
  one, or its supply.
- A slave in SAFEOP looks half alive: inputs update, outputs stay off. "My outputs do
  nothing" is very often this.
- A master that brings slaves back to OP by itself hides the event. Ask whether slaves
  *have been* out of OP, not only whether they are now (TwinCAT: change counters).
- A link that **stays** down raises no counter between two readings. The master's link
  flags for each port are the evidence (TwinCAT: the `State` words, `tc_state` in the
  `localise` CSV).

### Link, but no communication

The slave before the first missing one reports a physical link on that port but no
communication (TwinCAT: `State` bit 0x0200 with the port, e.g. 0x2208). The device behind
it is powered and plugged in but does not take part in EtherCAT. Frames are not damaged, so
counters stay at 0. Suspect, in this order: a device that has not finished booting or needs
a **restart after a protocol or firmware change**; a multi-protocol device running another
protocol; a cable into a socket or device that is not EtherCAT. An unexpected link on the
last slave of a line (TwinCAT 0x0800 with the port) means something is plugged in that the
configuration does not know.

A slave that stays in PREOP with an error in its start-up commands (TwinCAT 0x0042) and a
mailbox that times out, while identical neighbours with the same configuration run, points
at the **device**: have it restarted before anyone edits the configuration.

### The swap test

To tell a device fault from a position fault, the user swaps two identical devices: if the
fault moves with the device, it is the device; if it stays at the position, it is the
connection, the supply or the configuration of that position. Swapping only the cable tells
the cable from the rest. This is the user's action on the machine, never the skill's.

**After a swap, the devices may stay swapped.** Identical devices pass the identity check
in either order unless the master checks the serial number, so the master does not notice, and each configured axis or channel then
drives the other device's load. Before the machine runs again, ask for the serial numbers
(CoE `0x1018:04`) against the ones recorded for each position, or for the devices to be
put back.

## 3. Why the slave refused: the AL status code

```bash
python3 scripts/ecdiag.py al 0x0024
```

The tool says on which state change the slave raises the code. That tells the two classes
apart:

**Configuration rejected** (raised going PREOP to SAFEOP, or INIT to PREOP). The master sent
settings the device does not accept. In the order that resolves most cases:

1. Was the process data, a slot or module, or the device edited and the configuration not
   rebuilt and activated? Do that first.
2. Is the device fitted the one configured? Compare vendor, product code and revision (step
   5). A replacement with an older revision is the classic case.
3. Does the device description on the engineering PC match the device? What the device
   accepts is a question for the **ethercat-esi** skill.
4. Modular devices: do the configured modules match the ones fitted?
5. DC codes (0x0030, 0x0035–0x0037): is the cycle time one the device supports, and the DC
   mode one it documents?

**Runtime** (raised in OP, or going SAFEOP to OP). The slave was running, or nearly, and
lost something it needs:

1. Is the task that drives it running, every cycle, without exceeding its cycle time?
2. Are frames being lost, are port counters climbing upstream of this slave? Step 4. A
   cable fault upstream is often the root cause of a watchdog or sync error; the slave
   showing the code is then the victim, not the culprit.
3. Only then the slave's own settings: DC mode, shift times, watchdog.

**0x001B (process data watchdog)** deserves its own line because the wrong fix is popular.
The slave did not get fresh outputs within its watchdog time. Causes, most likely first: PLC
stopped or at a breakpoint; frames lost on the way; OP requested before cyclic outputs
started. Making the watchdog longer hides the fault and setting it to 0 removes the reaction
that makes outputs safe. Do neither.

Codes 0x8000 and above are the device vendor's. Only that device's manual explains them.

## 4. Counters: where on the cable

Use when frames are lost, the working counter is wrong, or slaves drop out now and then.
Collect the per-port error counters of every slave, write them into a CSV and run:

```bash
python3 scripts/ecdiag.py localise counters.csv --baseline before.csv
```

Method, CSV format and how to judge a count: `hardware-counters.md`.

If frames are lost but no slave counts anything, the loss is on the master side: network
card, driver, real-time behaviour of the PC, or the cable to the first slave when the first
slave does not count.

### The working counter

Every slave that handles a datagram adds to its working counter; the master compares the
result with what it expects. On a mismatch the master **discards the inputs of that whole
datagram**, and the application keeps the previous values.

- A wrong working counter says *that* something is wrong, not what. Causes: a slave is
  missing, was reset, is not in OP, or a frame was damaged.
- One failing slave invalidates every slave that shares its datagram. "All inputs of this
  station froze" does not mean all its slaves failed. Masters let you split slaves into
  groups (sync units) to keep one failure from taking the others' data with it.

## 5. Identity

A slave is identified by vendor ID, product code, revision and serial number.

| Object | Field |
|---|---|
| 0x1018:01 | Vendor ID |
| 0x1018:02 | Product code |
| 0x1018:03 | Revision |
| 0x1018:04 | Serial number |

- Vendor and product code must match the configuration. Whether revision and serial are
  checked is a master setting.
- A higher revision than configured usually works as a replacement; a lower one often does
  not, because the configuration may use something the older device lacks. That is the
  common convention, not a guarantee: the device documentation decides.
- A mismatch shows as a slave that stays in INIT or PREOP, or as an identity flag in the
  master (TwinCAT: State bit 0x0020). The master's log line says what it found and what is
  configured (TwinCAT: `masters/twincat.md`, *What the logger writes*).
- **With some drives the product code depends on the drive's operating mode.** A drive
  that boots in another mode than the one its configured device description is for
  identifies as a different device. So a product-code mismatch after a drive was reset,
  replaced or re-parameterised can mean "the drive is in another mode", not "the wrong
  device is fitted". The fix is the mode on the drive or the device description in the
  configuration, whichever is wrong; never switching the check off. The mode itself is a
  question for the drive vendor or the **cia402-motion** skill.
- CoE needs PREOP or higher. For a slave stuck in INIT, read the identity the master found
  when it scanned, or the master's log line. What a master reports as the slave's identity
  may be the configured one (TwinCAT over ADS is): only CoE `0x1018` or a scan reads the
  device.
- Identical devices in swapped positions pass the check unless the serial number is
  checked. Only the serial number
  (`0x1018:04`) tells them apart.

## 6. Clocks

Only after steps 1–4 are clean.

- The reference clock is normally the first DC-capable slave from the master. Every other
  DC slave is steered to it.
- ESC register 0x092C holds the difference between a slave's clock and the reference: bits
  0–30 the magnitude in ns, bit 31 the sign. Small and steady is locked; large or growing is
  not. This skill gives no limit in numbers: what is acceptable depends on the application.
- PLL and sync errors (0x0032–0x0034, 0x001A) with clean counters point at master timing:
  jitter of the real-time task, power saving, an unsuitable network card, a PC that is not
  built for real time.
- 0x002C after a link interruption: DC has to be set up again, which normally takes the
  slave through INIT.

## Watchdog facts

| Register | Content |
|---|---|
| 0x0400 | Watchdog divider: number of 40 ns ticks, minus 2, per watchdog step. Default 2498, which is 100 µs |
| 0x0420 | Process data watchdog time, in steps. Default 1000, which with the default divider is 100 ms. 0 disables it |
| 0x0440 | Bit 0: 1 = process data watchdog running or disabled, 0 = expired |
| 0x0442 | How often the process data watchdog expired (stops at 255) |

A device may run its own watchdog in firmware; then its manual applies.

## Mailbox and SDO

```bash
python3 scripts/ecdiag.py sdo 0x06020000
```

- An **SDO abort** is a mailbox exchange that worked: the device answered, and the answer
  was "no", with a reason code.
- A **mailbox AL status code** (0x0041–0x004F) means the mailbox layer itself failed.
- A **master error code** (ADS in TwinCAT) is a third thing. Do not decode one as another.
- A **CoE emergency** is a message the device sends by itself: a 16-bit error code, the
  error register (0x1001) and five manufacturer bytes. `ecdiag.py emcy 0x8188 0x11` gives
  the class of the code and the register bits (CiA 301). What one code means within its
  class is the device profile's or the vendor's: the device manual.
- **Object 0x10F3**, where a device has it, holds the device's own diagnosis history, with
  timestamps: for a slave in PREOP or higher, ask for it. It is the device's account of
  what went wrong. Seen on one drive: subindex 1 the number of messages it keeps, 2 the
  newest message's subindex, messages from subindex 6. Each message held a 32-bit diagnosis
  code, 16-bit flags, a 16-bit text id, a 64-bit timestamp (ns since power-up) and
  parameters. A code `0xE800xxxx` carried the device's emergency code in the low word
  (inferred from one device, not checked against the specification). Turning a text id
  into text needs the device description; this skill does not decode it.

## Traps

1. Lengthening or disabling the watchdog to "fix" 0x001B.
2. Blaming the slave that shows the code when the cable in front of it is losing frames.
3. Picking the port with the highest count instead of the first in frame order.
4. Reading ports in label order. The frame goes A, D, B, C.
5. Treating any non-zero counter as a fault. A few counts at power-up, or when a
   neighbour is switched off, are normal. Clear, wait, read again.
6. Reading 255 as a count. The counters stop there: it means "at least 255".
7. Trusting a lost-link counter of 0. The counter is optional; not every slave has one.
8. Reading "all inputs frozen" as "all slaves failed". One slave spoils the datagram.
9. Looking only at the present state when the master restores states by itself.
10. Decoding a master's status word as a register. TwinCAT's slave State 0x0101 is "INIT and
    not present", not an AL status.
11. Decoding a vendor-specific AL status code (0x8000 and up) from a generic table.
12. Giving a slave an IP address, a baud rate or a termination resistor.
13. Reading "no rise between two readings" as "nothing is wrong". A link that stays down
    raises nothing; the master's link flags show it.
14. Reading a product-code mismatch as "wrong device fitted" when the drive may only be in
    another operating mode.
15. Ending a swap test without checking the devices are back where the configuration
    expects them.
