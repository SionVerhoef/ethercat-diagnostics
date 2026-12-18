# Field test, sitting 3: the points still open

**Test bench only. Never a production machine.** Steps 2 and 3 pull a network cable on a
running EtherCAT network. The person at the PC does that by hand, on a bench where nothing
can move and no output matters. Nothing in this sitting clears a counter or activates a
configuration.

The first two sittings (see `README.md`) settled most of `references/masters/twincat.md`.
This one checks the two features built from their results against real data, and answers
what is still marked *not verified*.

| What | Step | Needs |
|---|---|---|
| `ecdiag.py twincat topology` against the *Previous Port* fields | 1 | XAE and the project |
| `localise` with real *not present* counts | 2 | the bench running |
| Does a coupler other than the EK1122 count a lost link on its own side? | 3 | the bench running, a suitable coupler |
| *Startup Checking*: what the dialogs show, and what `CheckRevisionNoType` means | 4 | XAE and the project |
| `Tc2_EtherCAT`: inputs and outputs of the CRC and topology blocks | 5 | XAE and a PLC project |
| The master's *Topology* dialog | 6 | XAE and the project |
| Optional: the CRC column's port order, with a real bad contact | 7 | an existing intermittent fault |

About an hour. **Steps 1, 4, 5 and 6 need no running network**: do them on any PC with XAE
and the project if the bench is busy. If time runs short, do steps 1 and 2 first: they
decide whether the two new features can be trusted.

## Rules

The rules of `README.md` apply unchanged. In short:

- **Record, do not fix.** Do not edit the repository. An error from the tool is a result.
- **Results go in `research/field-test-3-results.md`**: copy the *Results* section at the end
  of this file there. `research/` is gitignored; hand the file back, do not commit it.
- **No identities**: no NetIds, IP or MAC addresses, host, user, customer or machine names,
  serial numbers or local paths. No `.xti` content beyond what a step asks for, no
  screenshots. Product names are fine. Use the stand-in names of the earlier sittings
  (`Term 3 (EL1008)`, `Junction 1 (EK1122)`, `Drive 8`).
- **Never guess a result.** A step that cannot run is `NOT RUN`, with the reason. Copy cell
  contents and messages exactly.
- **Do not click *Clear CRC* or *Clear Frames*** during this sitting: *Clear CRC* also resets
  the lost-link registers that step 2 and 3 compare.

**Statuses**: `CONFIRMED`, `DIFFERENT` (record what you saw), `PARTIAL`, `NOT RUN` (say why).

## Before you start

1. Update this repository on the PC to a commit that has `ecdiag.py twincat topology`:
   `py -3 scripts\ecdiag.py twincat topology -h` must print a help text.
2. Record the date, the commit (`git rev-parse --short HEAD`) and the TwinCAT build (the
   toolbar, `Build 4024.xx`).
3. Say whether the bench is the one of the earlier sittings, unchanged. If not, list the
   slaves in I/O-tree order with product names only, and mark boxes that are not slaves.

Names used below, as in the earlier sittings:

- **the test cable**: the cable from the junction's X2 socket (port B) to the IN socket of
  the first drive on that branch
- **U**: the junction at the upstream end of the test cable
- **D**: the drive at the downstream end

## Steps

### 1. The topology reader (no bus, 10 min)

1. In XAE, *Save All*.
2. From the root of this repository:

   ```
   py -3 scripts\ecdiag.py twincat topology "<folder that holds the .tsproj>" > research\topology.csv
   ```

   If it stops with an error, record the message (names replaced) and go to item 5. If it
   asks for `--device`, give the EtherCAT device's name as shown in the I/O tree.
3. Open `research\topology.csv`. Compare the first comment line with the Online tab (or the
   I/O tree without a bus): the number of slaves, and the first and last name.
4. Compare each row's `prev` and `prev_port` with the *Previous Port* fields recorded in the
   first sitting (slave number = row in the Online tab). Re-read on the bench at least: the
   first slave after the EK1200, every slave on a junction port, and the slave after a
   disabled box, if there is one.
5. If a box that has no row in the Online tab was counted as a slave (the numbers after it
   are then one too high), run the command again with `--not-slave "<its name>"` and record
   its product.

`CONFIRMED` if the count, the first and last name and every `prev`/`prev_port` match. Record
every row that differs, with what the field shows. `topology.csv` itself stays in
`research/`.

### 2. `localise` with real *not present* counts (bus, 10 min)

1. EtherCAT device > **EtherCAT** tab > **Advanced Settings** > **Diagnosis** > **Online
   View**: tick *Show Change Counters (State Changes / Not Present)* and the registers
   `0310` and `0312`. Leave the other register columns off.
2. With every slave in OP, record the Online tab: per slave the `Changes` cell and the
   `0310` and `0312` cells, exactly as shown. This is reading **R4**.
3. At D's IN socket, pull the test cable out until the link LED goes dark, wait two seconds,
   push it back, wait until every slave is in OP. Do this **three times**.
4. Record the same columns again: reading **R5**.
5. Write `research\before.csv` and `research\after.csv`: start from `topology.csv` and add
   the columns `A_lost,B_lost,C_lost,D_lost,not_present`:
   - from `0310`: low byte `A_lost`, high byte `B_lost` (`0x0503` is A = 3, B = 5);
   - from `0312`: low byte `C_lost`, high byte `D_lost`;
   - `not_present` is the **second** number of the `Changes` cell (`0/4` is 4);
   - a `---` cell stays empty.
6. ```
   py -3 scripts\ecdiag.py localise research\after.csv --baseline research\before.csv
   ```

Expected: under *Went missing together*, the connection between U port B and D port A,
`3 times`, with every slave behind D, and nothing else in that section; under *Lost link*,
the same connection. `CONFIRMED` if so. Record both files and the complete output.

**Optional, 5 min**: the same with the cable from the junction's X1 socket (port D) to the
first drive of the other branch, three pulls at that drive's IN socket, with readings R6 and
R7. Expected: the connection between U port **D** and that drive's port A.

### 3. A lost link on the near side, other couplers (bus, 10 min)

On the EK1122 only the far side counted a lost link. Do others? Only if the bench has, in
use, one of: an EK1100 whose second network socket (X2, port C) feeds another device; an
EK1521; a CU1128; another junction. **Do not rebuild the bench for this**: if none is in
use, mark the step `NOT RUN`.

1. Name the coupler (product only), the socket and its port letter from the downstream
   device's *Previous Port*.
2. Record `0310` and `0312` of the coupler and of the downstream device.
3. Pull the cable at the downstream device's IN socket three times, as in step 2.
4. Record the same cells again.

Which byte belongs to the coupler's port: port B is the high byte of `0310`, port C the low
byte of `0312`, port D the high byte of `0312`. Record whether the coupler's own port
counted, and whether the downstream device's port A did.

### 4. Startup Checking (no bus, 10 min)

Change nothing in either dialog.

1. Open the `.xti` files of the EtherCAT device in an editor (read only) and search for
   `CheckRevisionNoType` and `CheckProductCode`. Record each value found and the name of
   the box it belongs to; nothing else from the file.
2. EtherCAT device > **EtherCAT** tab > **Advanced Settings** > **State Machine** > **Slave
   Settings**, group *Startup Checking*: each check by name and tick state, and the setting
   of any list next to the revision check.
3. For one box of each `CheckRevisionNoType` value from item 1, and for one box without the
   attribute: **EtherCAT** tab > **Advanced Settings** > **General** > **Behavior**, group
   *Startup Checking*. Record the same.

Fill in the table in the results: each `CheckRevisionNoType` value next to what the dialog
shows for it. Record also how the slaves came into the project (scan or by hand), if known.

### 5. `Tc2_EtherCAT` inputs and outputs (no bus, 10 min)

In a PLC project: **References** > **Add library** > `Tc2_EtherCAT`, then the Library
Manager. Record the library version.

For each of `FB_EcGetAllSlaveCrcErrors`, `FB_EcGetSlaveCrcError`, `FB_EcGetSlaveCrcErrorEx`,
`FB_EcGetSlaveTopologyInfo` and `FB_EcGetAllSlavePresentStateChanges`: every input and
output, by name and type. For each struct they use (such as `ST_EcCrcError`,
`ST_EcCrcErrorEx` and the one the topology block returns): every member in order, with its
type.

Record names and types only. Where the library's own description says something about port
order or units, say it in one sentence of your own words; do not copy its text.

Remove the library again if the project should stay as it was.

### 6. The master's Topology dialog (no bus, 5 min)

EtherCAT device > **EtherCAT** tab > **Topology** (or where your build has it). Describe in a
few sentences: what it shows, whether the port letter of each connection is visible,
whether it shows anything online (link state, errors) when the bench runs, and how it marks a
disabled box and a box that is not a slave. No screenshot.

### 7. Optional: a real bad contact

Only if a bench or machine **already has** an intermittent frame error. Never damage a
cable or connector to make one. Follow *Optional: a real bad contact* in `README.md`, and
record which value in which CRC cell rises, next to the `0300` to `030C` columns of the same
slave.

### 8. Wrap up (3 min)

1. Every slave in OP, the test cables seated, *Log CRC Counters* still ticked.
2. Fill every field of the results, `NOT RUN` with its reason included.
3. Add what was wrong or unclear in this brief.
4. Read the file once more for identities, then hand it back.

## Results

Copy from here to `research/field-test-3-results.md`.

```markdown
# Field test, sitting 3: results

| | |
|---|---|
| Date | |
| Commit of this repository | |
| TwinCAT build | |
| Same bench as the earlier sittings, unchanged | yes / no (if no: slave list below) |

## 1. Topology reader

Status:

- Command and any error message (names replaced):
- First comment line of the output:
- Matches the Online tab (count, first, last): yes / no
- Rows that differ from *Previous Port* (slave, tool says, field says):
- Boxes given with `--not-slave`, product:

## 2. localise with real not-present counts

Status:

R4 and R5 (slave, Changes, 0310, 0312), or the two CSV files:

    (paste)

Complete output of `localise after.csv --baseline before.csv`:

    (paste)

- Optional X1 branch (R6, R7, output, status):

## 3. Lost link on the near side

Status:

- Coupler (product), socket, port letter:
- Before and after: coupler 0310/0312, downstream 0310/0312:
- Coupler's own port counted: yes / no. Downstream port A counted: yes / no.

## 4. Startup Checking

Status:

| Box (stand-in name) | CheckRevisionNoType | CheckProductCode | Dialog: checks ticked | Dialog: revision list setting |
|---|---|---|---|---|
| | | | | |

- Master's Slave Settings, Startup Checking:
- How the slaves came into the project:

## 5. Tc2_EtherCAT

Status:

- Library version:
- Per block: inputs and outputs (name : type):
- Per struct: members in order (name : type):
- Port order or units, in your own words:

## 6. Topology dialog

Status:

- Description:

## 7. Real bad contact (optional)

Status:

## Wrong or unclear in this brief
```
