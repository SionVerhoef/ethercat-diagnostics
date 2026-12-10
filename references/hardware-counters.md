# Error counters and locating the fault

Every EtherCAT slave controller counts the errors it sees, per port. Read in the right
order, the counters point at one cable segment. This page gives the registers, the method,
and the input format of `ecdiag.py localise`.

## Ports

A slave has up to four ports, numbered 0–3. Older documents and TwinCAT call them A–D.

| Port | Letter | Usual role |
|---|---|---|
| 0 | A | IN: towards the master |
| 1 | B | OUT: the next slave in the line |
| 2 | C | a further outgoing port, on devices that have one |
| 3 | D | a further outgoing port, on devices that have one |

Which connector of a given device is which port is a device fact: the device documentation,
or the master's configuration, says. Do not assume it from the position of the socket.

## The path of a frame

A frame leaves the master, passes every slave, and comes back the same way. Inside one
slave it visits the ports in a fixed order: **in at 0, then out at 3, then 1, then 2, then
back out at 0** (A, D, B, C). A port with nothing connected is skipped. Whatever hangs off a
port is passed completely, there and back, before the frame goes on to the next port.

So each cable is checked twice: once by the slave at its far end when the frame travels
outwards (that slave's port 0), and once by the slave at its near end when the frame
returns (that slave's outgoing port).

## The counters

All are 8 bits and **stop at 255**; they do not wrap. Port number is `p`.

| Register | Counter | Counts |
|---|---|---|
| 0x0300 + 2p | Invalid frame | A damaged frame that this slave is the first to see |
| 0x0301 + 2p | RX error | A disturbed signal at the port, inside a frame or between frames |
| 0x0308 + p | Forwarded RX error | A frame that an earlier slave already marked as damaged |
| 0x030C | Processing unit error | A damaged frame passing the slave's processing unit |
| 0x0310 + p | Lost link | The link at the port dropped. Optional: not every slave has it |

- The first slave to see a damaged frame counts it as an invalid frame and marks the frame.
  **Every slave after it counts a forwarded error instead.** That is what makes location
  possible: invalid-frame and RX errors are always first-hand.
- One physical error can show in several counters of the same slave at once.
- Errors are only counted at a port that is open, that is, has a partner.
- **Clearing.** A write to any of 0x0300–0x030B clears all of them. The lost-link counters
  clear with a write to any of 0x0310–0x0313, and 0x030C with a write to itself. Clearing is
  a write to the network: the user does it, in their master's tool, not this skill.

## The method

1. Walk the path the frame takes, port by port.
2. **The first port on that path with a non-zero invalid-frame or RX-error counter is the
   fault location**: the connection that ends at that port. Not the port with the highest
   count.
3. Ports after it that show only forwarded errors are echoes. Ports after it with
   first-hand errors of their own are further faults.
4. Forwarded errors with no first-hand error anywhere before them mean the data is
   incomplete: a slave was not read, or was cleared.

A connection is the cable *and* the two connectors *and* the two ports. Check in this order:

1. Reseat both connectors.
2. Replace the cable. Self-made connectors are a common cause.
3. Routing: next to motor or power cables, through moving cable chains. Shield and earthing
   at both ends.
4. Supply of both devices.
5. Swap the devices.

Inside one terminal block there is no cable: the connection is the contacts between two
neighbouring terminals, and the check is seating and contamination.

**Cable or device?** Interference on a cable normally raises the invalid-frame and the
RX-error counter together. Only one of the two counting leans towards one of the devices.

**Lost link.** A rising lost-link counter means the link itself dropped: a loose connector,
a damaged cable, or the device at the other end losing power. If it rises when a drive or a
conveyor starts, suspect cable movement or interference there.

A link that drops cleanly leaves **no frame error**: on a test bench, cable pulls raised no
invalid-frame, RX or forwarded count anywhere. The evidence is the lost-link counter and the
master's record of which slaves went missing. Often only one end of the connection counts
the lost link (on that bench an EK1122 junction did not count on its own side), so a count
on one side still names the connection.

## When a count is a fault

- A few counts right after power-up, or when a neighbouring device is switched off or
  plugged in, are normal.
- Ethernet is allowed a rare bit error. A handful of counts over days is not a fault.
- **A count that rises within seconds or minutes while the machine runs is a fault.**

So one reading proves little. Clear the counters, run the machine for a while, in the
operating condition where the problem shows, and read again. Two readings without clearing
work as well: pass the earlier one as `--baseline`.

This skill gives no universal limit. A commissioning target that is used in practice is "no
increase over a shift"; what a plant accepts is its own decision.

## Input for `ecdiag.py localise`

One CSV row per slave, in the order the master lists them. Comma or semicolon. Lines
starting with `#` are comments.

| Column | Content |
|---|---|
| `slave` | Required, unique: position number or any short id |
| `name` | Optional; shown in the report |
| `prev` | Id of the slave whose port this slave's IN port is connected to. Blank = the row above. `master` = the master's network port |
| `prev_port` | Which port of `prev`: `B`, `C` or `D` (or `1`, `2`, `3`) |
| `A_invalid` … `D_invalid` | Invalid frame counter, 0x0300 + 2p |
| `A_rx` … `D_rx` | RX error counter, 0x0301 + 2p |
| `A_fwd` … `D_fwd` | Forwarded RX error counter, 0x0308 + p |
| `A_lost` … `D_lost` | Lost link counter, 0x0310 + p |
| `A_crc` … `D_crc` | A per-port error count shown by the master, when the raw registers are not available |
| `not_present` | Per slave: how often the master lost it. In TwinCAT the second number of the Online tab's `Changes` column |
| `tc_state` | Per slave: TwinCAT's `State` word (`InfoData.State`): `0x0101`, `16#0101` or decimal `257`; bare hex digits (`0101`) are refused. What the master sees now, including the link of each port. Not an AL status: do not put one here |

Leave a cell empty when the value was not read; empty is not zero. Use only the columns you
have.

**Topology.** Without `prev` the tool assumes one line, each slave cabled to the row above.
That is right for a plain line and wrong as soon as a device has two outgoing ports in use
(a coupler with a second network socket, a junction, a drive with a branch). Then fill in
`prev` and `prev_port` for every slave; in TwinCAT both are in the slave's *Previous Port*
field (`masters/twincat.md`), and `ecdiag.py twincat topology <project folder>` writes
them from the project files. Read the port letter, never assume it: on an EK1100 the second
network socket is port C, on an EK1122 the socket X2 is port B and X1 is port D.

A line, raw registers:

```csv
slave,name,A_invalid,A_rx,A_fwd,B_invalid,B_rx
1,Coupler,0,0,0,0,0
2,Input terminal,0,0,0,0,0
3,Drive X,37,37,0,0,0
4,Drive Y,0,0,35,0,0
```

Result: between slave 2 and slave 3 port A. Slave 4 only forwards.

A branched network, counts as the master shows them:

```csv
slave,name,prev,prev_port,A_crc,B_crc,C_crc
1,Coupler 1,master,,0,0,4
2,Terminal,1,B,0,,
3,Coupler 2,1,C,9,0,
4,Terminal,3,B,0,,
```

Result: between Coupler 1 port C and Coupler 2 port A, in both directions.

**Slaves that went missing.** With a `not_present` column in both readings, the first slave
in path order whose count rose, with every slave behind it rising at least as much, sits
behind the break: the tool names the connection into it. If the slaves behind it did not all
rise, it reports only a suspicion (the slave itself may have restarted or lost its supply).

**A link that stays down raises no count** between two readings, so a rise alone misses it.
The tool therefore also reads `not_present` against the first slave's count, taken as the
start-up value (TwinCAT counts the start-up once, so every slave reads 1 after an
activation, and nothing goes missing less often than the slave next to the master): a group
above it went missing since the last activation, perhaps still. Whether
it is missing *now* is in `tc_state`. With that column the tool names, for each group of
slaves that are not present, the connection in front of the first one, and confirms it when
the slave upstream reports no link (or a link without communication) on that port. It also
lists link flags that explain no group, such as an unexpected link on the last slave of a
line, and slaves below OP.

```csv
slave,name,prev,prev_port,not_present,tc_state
1,Coupler,master,,1,0x0008
2,Junction,1,B,1,0x8408
3,Drive 1,2,D,2,0x0101
4,Drive 2,3,B,2,0x0101
```

Result: missing now, between Junction port D and Drive 1 port A: the junction reports no
link on port D.

Not supported: cable redundancy (a second cable from the last slave back to the master) and
hot-connect groups that are absent.

## Building the CSV from what the user has

- **A pasted table or a screenshot of the master's slave list**: copy position, name and
  the per-port counts. If the master shows one number per port, use the `_crc` columns. If
  it prints several numbers in one cell, find out from the master's documentation which
  port each belongs to before filling them in; do not guess the order.
- **Raw register reads**: 0x0300–0x0307 is a 16-bit word per port, low byte invalid frame,
  high byte RX error. `0x2500` at 0x0300 is invalid = 0, rx = 37 on port A.
- **Counts from a PLC function block**: use the documented meaning of its outputs. If it
  delivers one number per port, that is a `_crc` column.
- Ask for the topology only if the network is not a plain line.
