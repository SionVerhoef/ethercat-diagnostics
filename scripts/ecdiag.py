#!/usr/bin/env python3
"""Decode EtherCAT diagnostic values and locate a bad cable from the error counters.

    ecdiag.py al 0x001B                 AL status code (ESC register 0x0134)
    ecdiag.py state 0x14                AL status (0x0130): state, error and warning bits
    ecdiag.py dl 0x5A30                 DL status (0x0110): link, loop, communication per port
    ecdiag.py sdo 0x06090011            CoE SDO abort code
    ecdiag.py emcy 0x8188 0x11          CoE emergency: code class, error register bits
    ecdiag.py twincat state 0x0101      TwinCAT per-slave 'State' word (InfoData.State)
    ecdiag.py twincat devstate 0x0C01   TwinCAT master 'DevState' word
    ecdiag.py twincat topology <folder> prev/prev_port rows for localise, from the
                                        project files (.xti, .tsproj); reads only
    ecdiag.py localise counters.csv     where the fault is, from per-port error counters
    ecdiag.py localise now.csv --baseline before.csv
    ecdiag.py al --list                 every AL status code this tool explains

Values: 0x001B and 16#001B are hex, digits alone are decimal (27), and a value with a
letter in it (1B) is hex. Two exceptions refuse what could be misread: 'emcy' takes
no bare decimal digits (TwinCAT's logger prints emergencies in hex without 0x), and
the tc_state column of localise no bare digits with a leading 0. The output always
repeats the value in hex, so a misread shows. Add --json to any command for
machine-readable output.

A code is matched exactly. One that is not in the table is reported as unknown, with
the range it falls in - never with the meaning of a neighbouring code.

Code numbers and bit positions are facts. Every label and every piece of advice is
this project's own wording; ATTRIBUTIONS.md lists what the numbers were checked
against. Master-specific decoders sit under the master's name ('twincat ...').

Standard library only, so it runs on an engineering PC with nothing but Python 3.8.
Output is ASCII so a legacy Windows console prints it unchanged.

Exit codes: 0 decoded / no errors found, 1 unknown code / errors found, 2 bad input.
"""
import argparse
import csv
import io
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

# --- AL status code (ESC 0x0134) ---------------------------------------------------
#
# Each row: label, when the slave raises it, kind, what to check, who lists it.
# 'who' says which of three independently written lists carry the code: B = Beckhoff
# EtherCAT system manual, S = SOEM, E = ethercrab. They do not agree on every code;
# a code only one of them lists is weaker evidence, and the output says so.
#
# kind:  config   the slave rejects a configuration when asked to change state
#        runtime  the slave drops back while running
#        request  the state request itself was not acceptable
#        device   the device or its memory, not the network configuration
#        mailbox  a mailbox protocol failed
#        info     not an error

_MAP = ('The process data configuration the master sent does not match what the device '
        'accepts. After a PDO or slot change, rebuild and activate the configuration. '
        'Compare the configured device and revision with the one fitted (CoE 0x1018). '
        'What the device accepts is in its ESI file: ask the ethercat-esi skill.')
_SYNC = ('Look for lost frames and climbing port error counters before the clock '
         'settings: a sync error in a running network is often the result of a cable '
         'fault upstream. Then master jitter (real-time settings, network card), then '
         'the DC settings of this slave.')
_DCCFG = ('The DC settings sent to the slave are not ones it supports. Check the DC '
          'operating mode selected for the slave and the cycle time of the task that '
          'drives it against the modes and cycle times the device documents.')
_NEEDS = ('The slave asks to be taken back to a lower state. Request that state, then '
          'bring it up again. If it repeats, read the device diagnosis for the cause.')
_MBX = ('The mailbox layer failed for this protocol. This is not an SDO abort (that is '
        'a mailbox exchange that worked and returned a refusal). Check that the device '
        'supports the protocol, the mailbox sizes configured for it, and whether the '
        'master polls the mailbox.')

AL_CODES = {
    0x0000: ('No error', 'any state', 'info',
             'Nothing is reported. If the slave is still below OP, the master did not '
             'request OP, or the reason is in the master (check its log).', 'BSE'),
    0x0001: ('Unspecified error', 'any state', 'device',
             'The device gives no reason here. Read its own diagnosis (CoE 0x10F3 where '
             'supported, or the vendor objects) and its manual.', 'BSE'),
    0x0002: ('No memory', 'any state', 'device',
             'The device ran out of memory, usually for the configuration it was sent. '
             'Reduce what is configured or check the firmware version.', 'BSE'),
    0x0003: ('Invalid device setup', 'not stated by the sources read', 'device',
             'The device considers its own setup invalid. See the device manual.', 'SE'),
    0x0004: ('Invalid revision', 'PREOP to SAFEOP', 'config',
             'The revision the master expects is not one the device accepts. Compare '
             'the configured revision with CoE 0x1018:03.', 'BS'),
    0x0006: ('Device information (SII/EEPROM) does not match the firmware',
             'not stated by the sources read', 'device',
             'EEPROM content and firmware belong to different versions. Vendor matter: '
             'update one of them as the vendor describes.', 'S'),
    0x0007: ('Firmware update failed, old firmware still running',
             'not stated by the sources read', 'device',
             'Repeat the update as the vendor describes.', 'S'),
    0x000E: ('Licence error', 'not stated by the sources read', 'device',
             'See the device manual.', 'S'),
    0x0011: ('Invalid requested state change', 'on a state request', 'request',
             'The master asked for a step the state machine does not allow from the '
             'current state, such as INIT straight to OP. Take the slave to INIT and up '
             'again one state at a time. If it shows after an error, acknowledge the '
             'error first.', 'BSE'),
    0x0012: ('Unknown requested state', 'on a state request', 'request',
             'The value written to AL control is not a state. A master or tool issue, '
             'not a wiring one.', 'BSE'),
    0x0013: ('Bootstrap state not supported', 'INIT to BOOT', 'request',
             'The device has no BOOT state, so no firmware update over FoE this way.',
             'BSE'),
    0x0014: ('No valid firmware', 'INIT to PREOP', 'device',
             'The application firmware is missing or damaged. Load firmware as the '
             'vendor describes.', 'BSE'),
    0x0015: ('Invalid mailbox configuration (bootstrap)', 'INIT to BOOT', 'config',
             'The bootstrap mailbox sync managers do not match the device.', 'BSE'),
    0x0016: ('Invalid mailbox configuration', 'INIT to PREOP', 'config',
             'The mailbox sync manager settings (address, length) do not match the '
             'device. Usually a wrong or outdated device description, or a different '
             'device fitted than configured. Compare CoE 0x1018 or the scan with the '
             'configuration.', 'BSE'),
    0x0017: ('Invalid sync manager configuration',
             'PREOP to SAFEOP or SAFEOP to OP', 'config', _MAP, 'BSE'),
    0x0018: ('No valid inputs available', 'in OP or SAFEOP to OP', 'runtime',
             'The device application is not delivering input data. Look at the device '
             'side: its own diagnosis, supply, connected hardware.', 'BSE'),
    0x0019: ('No valid outputs', 'in OP or SAFEOP to OP', 'runtime',
             'The slave is not receiving output data it can use. Check that the task '
             'that drives it is running and that its outputs are sent every cycle '
             'before OP is requested.', 'BSE'),
    0x001A: ('Synchronization error', 'in OP or SAFEOP to OP', 'runtime', _SYNC, 'BSE'),
    0x001B: ('Sync manager (process data) watchdog', 'in OP or SAFEOP', 'runtime',
             'The slave got no fresh outputs within its watchdog time. In order: is the '
             'PLC or task that drives it running (stopped, breakpoint, exceeded '
             'cycles)? Are frames being lost (master lost-frame counter, port error '
             'counters upstream of this slave)? Did OP get requested before cyclic '
             'outputs started? Do not raise the watchdog time to hide it, and never '
             'set it to 0: that removes the reaction that makes outputs safe when '
             'communication stops.', 'BSE'),
    0x001C: ('Invalid sync manager types', 'PREOP to SAFEOP', 'config', _MAP, 'BSE'),
    0x001D: ('Invalid output configuration', 'PREOP to SAFEOP', 'config', _MAP, 'BSE'),
    0x001E: ('Invalid input configuration', 'PREOP to SAFEOP', 'config', _MAP, 'BSE'),
    0x001F: ('Invalid watchdog configuration', 'PREOP to SAFEOP', 'config',
             'The slave refuses the watchdog settings it was sent, for example a '
             'disabled watchdog. Go back to the default watchdog settings.', 'BSE'),
    0x0020: ('Slave needs cold start', 'any state', 'device',
             'Power-cycle the device. If it comes back, read the device diagnosis.',
             'BSE'),
    0x0021: ('Slave needs INIT', 'any state above INIT', 'device', _NEEDS, 'BSE'),
    0x0022: ('Slave needs PREOP', 'in SAFEOP or OP', 'device', _NEEDS, 'BSE'),
    0x0023: ('Slave needs SAFEOP', 'in OP', 'device', _NEEDS, 'BSE'),
    0x0024: ('Invalid input mapping', 'PREOP to SAFEOP', 'config', _MAP, 'BSE'),
    0x0025: ('Invalid output mapping', 'PREOP to SAFEOP', 'config', _MAP, 'BSE'),
    0x0026: ('Inconsistent settings', 'PREOP to SAFEOP', 'config',
             'Settings that each look valid contradict each other, typically sync mode '
             'against the process data or cycle time chosen. ' + _MAP, 'BSE'),
    0x0027: ('Free run not supported', 'PREOP to SAFEOP', 'config',
             'The device does not run unsynchronised. Select one of the synchronised '
             'modes it documents.', 'BSE'),
    0x0028: ('Synchronised mode not supported', 'PREOP to SAFEOP', 'config',
             'The sync mode selected is not one the device supports. Select a mode it '
             'documents.', 'BSE'),
    0x0029: ('Free run needs 3-buffer mode', 'PREOP to SAFEOP', 'config',
             'A sync manager setting does not fit free-run operation. Use the sync '
             'manager settings from the device description unchanged.', 'BSE'),
    0x002A: ('Background watchdog', 'in SAFEOP or OP', 'device',
             'A watchdog inside the device application fired. Device matter: its '
             'diagnosis, firmware, load.', 'BSE'),
    0x002B: ('No valid inputs and outputs', 'in OP or SAFEOP to OP', 'runtime',
             'Neither direction has usable data. Check that cyclic exchange is running '
             'and that the device application is alive.', 'BSE'),
    0x002C: ('Fatal sync error', 'in OP', 'runtime',
             'The slave lost its sync signal while running, for example after a link '
             'interruption or a burst of frame errors. ' + _SYNC + ' Recovery usually '
             'needs the slave taken to INIT and up again so DC is set up afresh.',
             'BSE'),
    0x002D: ('No sync error (label disputed)', 'SAFEOP to OP', 'runtime',
             'The sources do not agree on this code: two call it "no sync error" '
             '(the sync signal did not arrive before the change to OP timed out), and '
             'the Beckhoff manual entry is unreadable. Treat it as a DC start-up '
             'problem and confirm in the device manual.', 'BSE'),
    0x002E: ('Disputed: listed by one source only', 'not stated by the sources read',
             'config',
             'Only one of the three lists has this code, as an input FMMU '
             'configuration error. Do not rely on that: check the device manual.', 'S'),
    0x0030: ('Invalid DC SYNC configuration',
             'PREOP to SAFEOP, or later', 'config', _DCCFG, 'BSE'),
    0x0031: ('Invalid DC latch configuration',
             'PREOP to SAFEOP, or later', 'config', _DCCFG, 'BSE'),
    0x0032: ('PLL error', 'in OP or SAFEOP to OP', 'runtime',
             'The slave cannot lock its clock to the reference. ' + _SYNC, 'BSE'),
    0x0033: ('DC sync I/O error', 'in OP or SAFEOP to OP', 'runtime',
             'Process data and sync signal do not arrive in the order the slave needs. '
             + _SYNC, 'BSE'),
    0x0034: ('DC sync timeout', 'in OP or SAFEOP to OP', 'runtime',
             'Too many sync events passed without the process data that belongs to '
             'them. ' + _SYNC, 'BSE'),
    0x0035: ('DC: invalid sync cycle time', 'PREOP to SAFEOP', 'config', _DCCFG, 'BSE'),
    0x0036: ('DC: invalid SYNC0 cycle time', 'PREOP to SAFEOP', 'config', _DCCFG, 'BSE'),
    0x0037: ('DC: invalid SYNC1 cycle time', 'PREOP to SAFEOP', 'config', _DCCFG, 'BSE'),
    0x0041: ('Mailbox error: AoE', 'any state with mailbox', 'mailbox', _MBX, 'BSE'),
    0x0042: ('Mailbox error: EoE', 'any state with mailbox', 'mailbox', _MBX, 'BSE'),
    0x0043: ('Mailbox error: CoE', 'any state with mailbox', 'mailbox', _MBX, 'BSE'),
    0x0044: ('Mailbox error: FoE', 'any state with mailbox', 'mailbox', _MBX, 'BSE'),
    0x0045: ('Mailbox error: SoE', 'any state with mailbox', 'mailbox', _MBX, 'BSE'),
    0x004F: ('Mailbox error: VoE (vendor-specific protocol)',
             'any state with mailbox', 'mailbox', _MBX, 'BSE'),
    0x0050: ('EEPROM: no access', 'any state', 'device',
             'The device cannot reach its EEPROM. If a tool was writing the EEPROM, '
             'let it finish and power-cycle. Otherwise a device fault.', 'BSE'),
    0x0051: ('EEPROM error', 'any state', 'device',
             'The EEPROM content is damaged or does not load. The device needs its '
             'EEPROM rewritten as the vendor describes, or replacing.', 'BSE'),
    0x0052: ('External hardware not ready', 'not stated by the sources read', 'device',
             'Something the device depends on is not ready. See the device manual.',
             'S'),
    0x0060: ('Slave restarted locally', 'any state; the slave ends in INIT', 'device',
             'The device restarted on its own: supply dip, reset, firmware restart. '
             'Check its supply first. The sources word this code differently.', 'BSE'),
    0x0061: ('Device identification value updated', 'in PREOP', 'info',
             'The device identification (ID switch or stored value) changed. Relevant '
             'with hot-connect groups and explicit device identification.', 'BSE'),
    0x0070: ('Module list does not match', 'not stated by the sources read', 'config',
             'On a modular device, the modules configured are not the modules fitted. '
             'Compare the slot configuration with the hardware.', 'S'),
    0x0080: ('Supply voltage too low', 'not stated by the sources read', 'device',
             'Measure the supply at the device under load.', 'S'),
    0x0081: ('Supply voltage too high', 'not stated by the sources read', 'device',
             'Measure the supply at the device.', 'S'),
    0x0082: ('Temperature too low', 'not stated by the sources read', 'device',
             'Check the ambient conditions against the device data.', 'S'),
    0x0083: ('Temperature too high', 'not stated by the sources read', 'device',
             'Check ambient temperature, ventilation and load.', 'S'),
    0x00F0: ('Application controller available', 'not an error', 'info',
             'Information from the device, not a fault.', 'BSE'),
}

_KIND = {
    'config': 'configuration rejected: the slave refuses a requested state change',
    'runtime': 'runtime: the slave dropped back, or could not stay in OP',
    'request': 'state request not acceptable',
    'device': 'the device itself',
    'mailbox': 'mailbox protocol',
    'info': 'information, not a fault',
}
_WHO = {'B': 'Beckhoff EtherCAT system manual', 'S': 'SOEM', 'E': 'ethercrab'}


def decode_al(code):
    out = {'register': 'AL status code (0x0134)', 'value': code, 'hex': '0x%04X' % code}
    if not 0 <= code <= 0xFFFF:
        raise ValueError('an AL status code is 16 bits (0x0000-0xFFFF)')
    row = AL_CODES.get(code)
    if row:
        label, when, kind, check, who = row
        out.update(known=True, meaning=label, raised=when, kind=_KIND[kind], check=check,
                   listed_by=[_WHO[c] for c in who])
        if len(who) == 1:
            out['caution'] = ('Only one of the three lists consulted has this code. '
                              'Confirm it in the device manual.')
    elif code >= 0x8000:
        out.update(known=False, meaning='Vendor-specific code (0x8000-0xFFFF)',
                   check='Its meaning is defined by the device vendor, not by EtherCAT. '
                         'Look it up in the manual of this device. Do not decode it '
                         'from a generic table or from another vendor\'s list.')
    else:
        out.update(known=False, meaning='Not in the table',
                   check='None of the lists consulted has this code. It is not the '
                         'same as the codes next to it. Check that the value was read '
                         'correctly (hex, register 0x0134), then the device manual.')
    return out


# --- AL status (ESC 0x0130) --------------------------------------------------------

STATES = {1: 'INIT', 2: 'PREOP', 3: 'BOOT', 4: 'SAFEOP', 8: 'OP'}
STATE_ALLOWS = {
    1: 'no mailbox, no process data',
    2: 'mailbox only, no process data',
    3: 'firmware update (FoE) only',
    4: 'mailbox; inputs are live, outputs are held in their safe state',
    8: 'mailbox, inputs and outputs',
}


def decode_state(value):
    if not 0 <= value <= 0xFFFF:
        raise ValueError('AL status is 16 bits')
    st = value & 0x0F
    out = {'register': 'AL status (0x0130)', 'value': value, 'hex': '0x%04X' % value,
           'state': STATES.get(st), 'error': bool(value & 0x10),
           'device_identification_loaded': bool(value & 0x20),
           'warning': bool(value & 0x40), 'known': st in STATES}
    if st in STATES:
        out['allows'] = STATE_ALLOWS[st]
    notes = []
    if st not in STATES:
        notes.append('Bits 0-3 = %d is not an EtherCAT state (1, 2, 3, 4, 8). Check '
                     'how the value was read.' % st)
    if value & 0x10:
        notes.append('Error bit set: the slave refused a requested state or dropped '
                     'back on its own. The reason is the AL status code, register '
                     '0x0134: decode it with "ecdiag.py al <code>".')
    if value & 0x40:
        notes.append('Warning bit set: the AL status code holds a warning.')
    if value & 0xFF80:
        notes.append('Bits 7-15 are reserved and should be 0. If this value came from '
                     'a master (TwinCAT "State"), it is the master\'s own word, not '
                     'this register: use "ecdiag.py twincat state".')
    out['notes'] = notes
    return out


# --- DL status (ESC 0x0110) --------------------------------------------------------

PORT_LETTER = 'ABCD'          # logical port 0-3 = A-D
FRAME_ORDER = (0, 3, 1, 2)    # the order a frame passes the ports of one slave


def decode_dl(value):
    if not 0 <= value <= 0xFFFF:
        raise ValueError('DL status is 16 bits (0x0110 low byte, 0x0111 high byte)')
    ports = []
    for p in range(4):
        ports.append({
            'port': p, 'letter': PORT_LETTER[p],
            'physical_link': bool(value >> (4 + p) & 1),
            'loop': 'closed' if value >> (8 + 2 * p) & 1 else 'open',
            'communication': bool(value >> (9 + 2 * p) & 1),
        })
    return {'register': 'DL status (0x0110)', 'value': value, 'hex': '0x%04X' % value,
            'known': True,
            'eeprom_loaded_pdi_operational': bool(value & 1),
            'pdi_watchdog_ok': bool(value & 2),
            'enhanced_link_detection': bool(value & 4),
            'ports': ports,
            'notes': ['A port in use reads: link, loop open, communication. An unused '
                      'or unfitted port reads: no link, loop closed. A port with a '
                      'cable plugged in that reads "no link" is a fault location.']}


# --- CoE SDO abort codes -----------------------------------------------------------

_SDO_PDO = ('The object or the mapping does not fit the PDO. What may be mapped is in '
            'the device description: ask the ethercat-esi skill.')
_SDO_RANGE = ('The value written is outside what the object accepts. Check unit, '
              'scaling and limits in the device documentation.')
_SDO_STATE = ('The device will not take this now. Many objects can be written only in '
              'PREOP, or only while an axis is disabled.')

SDO_ABORTS = {
    0x05030000: ('Toggle bit not alternated', 'A segmented transfer went out of step. '
                 'Retry; if it repeats, look for lost frames.'),
    0x05040000: ('SDO protocol timeout', 'The device did not answer in time. Is it in '
                 'a state with mailbox (PREOP or above)? Busy? Then lost frames.'),
    0x05040001: ('Command specifier not valid or unknown', 'A protocol error from the '
                 'master or tool, or a device that does not support that transfer '
                 'type.'),
    0x05040002: ('Invalid block size (block mode)', 'Block transfer problem. Retry '
                 'without block mode.'),
    0x05040003: ('Invalid sequence number (block mode)', 'Block transfer problem. '
                 'Retry without block mode.'),
    0x05040004: ('CRC error (block mode)', 'Block transfer problem. Retry without '
                 'block mode.'),
    0x05040005: ('Out of memory', 'The device cannot handle a transfer of this size.'),
    0x06010000: ('Unsupported access to an object', 'The object does not allow this '
                 'kind of access.'),
    0x06010001: ('Attempt to read a write-only object', 'The object cannot be read.'),
    0x06010002: ('Attempt to write a read-only object', 'The object cannot be '
                 'written. Some are writable only in certain states: see the device '
                 'documentation.'),
    0x06010003: ('Subindex cannot be written: subindex 0 must be 0 first', 'Write 0 '
                 'to subindex 0, write the entries, then write the count to '
                 'subindex 0. This is the normal sequence for PDO assignment and '
                 'mapping objects.'),
    0x06010004: ('Complete access not supported for this object', 'Write the '
                 'subindices one by one instead of the whole object.'),
    0x06010005: ('Object is longer than the mailbox', 'The transfer does not fit. Use '
                 'segmented transfer or single subindices.'),
    0x06010006: ('Object is mapped to an RxPDO, download blocked', 'The value is '
                 'being written cyclically by process data, so an SDO write is '
                 'refused. Change it through the PDO, or remove it from the mapping.'),
    0x06020000: ('Object does not exist', 'This index is not in the object dictionary '
                 'of this device. Check the index, and that the device fitted (type, '
                 'firmware, revision) is the one the configuration was written for. A '
                 'start-up list written for another revision is a common cause.'),
    0x06040041: ('Object cannot be mapped to a PDO', _SDO_PDO),
    0x06040042: ('Mapped objects exceed the PDO length', _SDO_PDO),
    0x06040043: ('General parameter incompatibility', 'The value conflicts with '
                 'other settings of the device.'),
    0x06040047: ('General internal incompatibility in the device', 'Device matter: '
                 'see its manual.'),
    0x06060000: ('Access failed because of a hardware error', 'Device matter: read '
                 'its diagnosis.'),
    0x06070010: ('Data type or length does not match', 'The number of bytes written '
                 'is not the size of the object. Check the data type.'),
    0x06070012: ('Data length too high', 'More bytes than the object holds. Check '
                 'the data type.'),
    0x06070013: ('Data length too low', 'Fewer bytes than the object holds. Check '
                 'the data type.'),
    0x06090011: ('Subindex does not exist', 'The index exists, this subindex does '
                 'not. Check the subindex against the device documentation for the '
                 'firmware and revision fitted.'),
    0x06090030: ('Value range exceeded', _SDO_RANGE),
    0x06090031: ('Value too high', _SDO_RANGE),
    0x06090032: ('Value too low', _SDO_RANGE),
    0x06090036: ('Maximum value is less than minimum value', 'A limit pair is being '
                 'written in an order or with values that cross. Check both.'),
    0x08000000: ('General error', 'The device gives no reason. Read its diagnosis.'),
    0x08000020: ('Data cannot be transferred or stored', _SDO_STATE),
    0x08000021: ('Data cannot be transferred or stored: local control',
                 'The device is under local control (panel, service tool, a local '
                 'mode). ' + _SDO_STATE),
    0x08000022: ('Data cannot be transferred or stored in the present device state',
                 _SDO_STATE),
    0x08000023: ('No object dictionary present', 'The device has no object '
                 'dictionary available, for example while it starts up.'),
}
_SDO_BLOCK = (0x05040002, 0x05040003, 0x05040004)


def decode_sdo(code):
    if not 0 <= code <= 0xFFFFFFFF:
        raise ValueError('an SDO abort code is 32 bits')
    out = {'register': 'CoE SDO abort code', 'value': code, 'hex': '0x%08X' % code}
    row = SDO_ABORTS.get(code)
    if row:
        out.update(known=True, meaning=row[0], check=row[1])
        if code in _SDO_BLOCK:
            out['caution'] = ('Block-mode code from the CANopen set; the two '
                              'open-source lists used as a cross-check do not carry it.')
    elif code == 0:
        out.update(known=True, meaning='No abort', check='0 is not an abort code.')
    else:
        out.update(known=False, meaning='Not in the table',
                   check='Not one of the standard abort codes this tool carries. '
                         'Check the value: in TwinCAT the error id of an SDO function '
                         'block is an ADS error code, not the abort code (see '
                         'references/masters/twincat.md). Then the device manual.')
    return out


# --- CoE emergency: error code class and error register ----------------------------
#
# The classes of the 16-bit emergency error code and the bits of the error register
# (object 0x1001) are CANopen's (CiA 301), as CANopenNode's CO_Emergency.h (Apache-2.0)
# lists them; restated, not copied. A class says what kind of fault; what one code
# within it means is defined by a device profile (drives: CiA 402) or the vendor.

EMCY_CLASSES = {
    0x0000: 'no error, or error reset',
    0x1000: 'generic error',
    0x2000: 'current', 0x2100: 'current, device input side',
    0x2200: 'current inside the device', 0x2300: 'current, device output side',
    0x3000: 'voltage', 0x3100: 'mains voltage', 0x3200: 'voltage inside the device',
    0x3300: 'output voltage',
    0x4000: 'temperature', 0x4100: 'ambient temperature', 0x4200: 'device temperature',
    0x5000: 'device hardware',
    0x6000: 'device software', 0x6100: 'internal software', 0x6200: 'user software',
    0x6300: 'data set',
    0x7000: 'additional modules',
    0x8000: 'monitoring', 0x8100: 'communication', 0x8200: 'protocol error',
    0x9000: 'external error',
    0xF000: 'additional functions',
    0xFF00: 'device specific',
}
EMCY_REGISTER = [
    (0x01, 'generic error'), (0x02, 'current'), (0x04, 'voltage'), (0x08, 'temperature'),
    (0x10, 'communication error'), (0x20, 'device profile specific'),
    (0x40, 'reserved bit set: it should always be 0'), (0x80, 'manufacturer specific'),
]


def decode_emcy(code, register=None):
    if not 0 <= code <= 0xFFFF:
        raise ValueError('an emergency error code is 16 bits')
    if register is not None and not 0 <= register <= 0xFF:
        raise ValueError('the error register is 8 bits')
    out = {'register': 'CoE emergency error code', 'value': code, 'hex': '0x%04X' % code,
           'notes': []}
    cls = EMCY_CLASSES.get(code & 0xFF00)
    if cls:
        out['meaning'] = 'Class: %s (CiA 301)' % cls
    elif 1 <= code >> 12 <= 9:
        # The first digit is CiA 301's main class; device profiles subdivide inside it
        # (drives: CiA 402 puts its following error under 0x86xx, monitoring).
        cls = EMCY_CLASSES[code & 0xF000]
        out['meaning'] = ('Class: %s (CiA 301); sub-class 0x%02Xxx is defined by a '
                          'device profile or the vendor' % (cls, code >> 8))
    else:
        out['meaning'] = ('not in the CiA 301 class table (0x%02Xxx): see the device '
                          'manual' % (code >> 8))
    out['known'] = cls is not None
    if cls and code & 0xFF:
        out['notes'].append('The class is generic. What 0x%04X itself means is defined by '
                            'the device profile (drives: CiA 402) or the vendor: look it up '
                            'in the device manual, and do not borrow the meaning of a '
                            'neighbouring code.' % code)
    if register is not None:
        out['error_register'] = '0x%02X' % register
        out['flags'] = [t for b, t in EMCY_REGISTER if register & b]
        if register == 0:
            out['notes'].append('Error register 0: no error flagged.')
    out['notes'].append('The five manufacturer bytes that follow are not decoded here: '
                        'their layout is the vendor\'s.')
    return out


# --- TwinCAT: per-slave State word and master DevState -----------------------------

TC_SLAVE_FLAGS = [
    (0x0010, 'slave signals an error (AL status error bit): read the AL status code'),
    (0x0020, 'identity mismatch: vendor ID, product code, revision or serial number is '
             'not what is configured'),
    (0x0040, 'error while sending the initialisation commands (start-up list)'),
    (0x0080, 'slave is disabled in the configuration'),
    (0x0100, 'slave not present: no communication with it'),
    (0x0200, 'a port has link but no communication'),
    (0x0400, 'link missing at a port where the configuration expects one'),
    (0x0800, 'link at a port where the configuration expects none'),
]
TC_DEVSTATE = [
    (0x0001, 'link error at the network port: no link to the first slave'),
    (0x0002, 'I/O locked after a link error: an I/O reset is needed'),
    (0x0004, 'link error at the redundancy port'),
    (0x0008, 'one frame missing (redundancy mode)'),
    (0x0010, 'out of send resources: an I/O reset is needed'),
    (0x0020, 'watchdog triggered'),
    (0x0040, 'Ethernet driver for the network card not found'),
    (0x0080, 'I/O reset active'),
    (0x0100, 'at least one slave in INIT'),
    (0x0200, 'at least one slave in PREOP'),
    (0x0400, 'at least one slave in SAFEOP'),
    (0x0800, 'at least one slave signals an error'),
    (0x1000, 'DC not in sync (only shown when sync window monitoring is switched on)'),
]


def decode_tc_state(value):
    if not 0 <= value <= 0xFFFF:
        raise ValueError('the TwinCAT State word is 16 bits')
    st = value & 0x0F
    flags = [text for bit, text in TC_SLAVE_FLAGS if value & bit]
    ports = [PORT_LETTER[i] for i in range(4) if value >> (12 + i) & 1]
    out = {'register': 'TwinCAT slave State (InfoData.State)', 'value': value,
           'hex': '0x%04X' % value, 'state': STATES.get(st), 'flags': flags,
           'ports': ports, 'known': st in STATES, 'healthy': value == 0x0008,
           'notes': []}
    if st not in STATES:
        out['notes'].append('Low four bits = %d is not an EtherCAT state.' % st)
    if ports:
        out['notes'].append('Port bits name the port the link flags refer to: %s '
                            '(A-D = logical port 0-3).' % ', '.join(ports))
    if value != 0x0008:
        out['notes'].append('Healthy is 0x0008: OP and nothing else set.')
    return out


def decode_tc_devstate(value):
    if not 0 <= value <= 0xFFFF:
        raise ValueError('DevState is 16 bits')
    flags = [text for bit, text in TC_DEVSTATE if value & bit]
    unknown = value & ~sum(bit for bit, _ in TC_DEVSTATE) & 0xFFFF
    notes = []
    if unknown:
        notes.append('Bits 0x%04X are not in this tool\'s table.' % unknown)
    if value & 0x0F00 and not value & 0x00FF:
        notes.append('Only slave-state bits are set: find the slaves below OP and read '
                     'each one\'s State and AL status code.')
    if value & 0x0001:
        notes.append('With a link error, every slave reads as not present. Fix the '
                     'link first; the slave states mean nothing until then.')
    return {'register': 'TwinCAT master DevState', 'value': value,
            'hex': '0x%04X' % value, 'flags': flags, 'known': not unknown,
            'healthy': value == 0, 'notes': notes}


# --- Fault localisation from per-port error counters -------------------------------
#
# Input: one CSV row per slave, in the order the master lists them.
#
#   slave       required, unique: position number or any short id
#   name        optional, shown in the report
#   prev        id of the slave this one's IN port (A) is cabled to; blank = the row
#               above; 'master' = the master's network port
#   prev_port   which port of 'prev' it hangs off: B, C or D (or 1, 2, 3)
#   A_invalid .. D_invalid   invalid frame counter of the port   (0x0300 + 2*port)
#   A_rx .. D_rx             RX error counter                    (0x0301 + 2*port)
#   A_fwd .. D_fwd           forwarded RX error counter          (0x0308 + port)
#   A_lost .. D_lost         lost link counter                   (0x0310 + port)
#   A_crc .. D_crc           a per-port error count shown by the master, when the
#                            raw registers are not available
#   not_present              per slave: how often the master lost it (TwinCAT: the
#                            second number of the Online tab's 'Changes' column)
#   tc_state                 per slave: TwinCAT's State word (InfoData.State), hex as
#                            0x0101. What the master sees now, including the link flags
#                            of each port: names a link that is down and stays down,
#                            which raises no counter between two readings
#
# Blank = not read. The method (ESC datasheet, section I, chapters 3.2 and 14): an
# error is counted in 'invalid'/'rx' only by the first slave that sees it; every slave
# after that counts it as 'forwarded'. A frame passes the ports of a slave in the
# order A, D, B, C. So the fault is at the first port, walking the path the frame
# takes, whose invalid/rx counter is not zero.
#
# A link that drops cleanly (connector pulled, device without power) leaves no frame
# error. It shows in the lost-link counter, often on one side of the connection only,
# and in the master's count of how often each slave went missing: a break takes every
# slave behind it away together. So the first slave, in path order, whose not_present
# count rose while every slave behind it rose at least as much, sits behind the break.

COUNTER_KINDS = ('invalid', 'rx', 'fwd', 'lost', 'crc')


class InputError(Exception):
    pass


def _port(text, what):
    t = text.strip().upper()
    if t in ('A', 'B', 'C', 'D'):
        return PORT_LETTER.index(t)
    if t in ('0', '1', '2', '3'):
        return int(t)
    raise InputError('%s: port must be A-D or 0-3, got %r' % (what, text))


def _count(text, what):
    t = text.strip()
    if not t:
        return None
    try:
        v = int(t, 16) if t.lower().startswith('0x') else int(t)
    except ValueError:
        raise InputError('%s: not a number: %r' % (what, text))
    if not 0 <= v <= 255:
        raise InputError('%s: %d is outside 0-255 (the counters are 8 bits)' % (what, v))
    return v


def _times(text, what):
    """A not-present count: any whole number, not limited to 8 bits."""
    t = text.strip()
    if not t:
        return None
    if not t.isdigit():
        raise InputError('%s: not_present must be a whole number, got %r' % (what, text))
    return int(t)


def _tc_word(text, what):
    """A TwinCAT State word: 0x.. or 16#.. for hex, digits alone (no leading 0) for
    decimal. 0101 is refused: people write State words in hex."""
    t = text.strip().lower()
    if not t:
        return None
    try:
        if t.startswith('0x'):
            v = int(t[2:], 16)
        elif t.startswith('16#'):
            v = int(t[3:], 16)
        elif t.isdigit() and (t == '0' or not t.startswith('0')):
            v = int(t)
        else:
            raise ValueError
    except ValueError:
        raise InputError('%s: tc_state %r: write hex as 0x0101, decimal without a '
                         'leading 0' % (what, text))
    if not 0 <= v <= 0xFFFF:
        raise InputError('%s: tc_state %r is more than 16 bits' % (what, text))
    return v


def read_counters(path):
    """Return the slaves of a counter file as a list of dicts, in file order."""
    try:
        with open(path, newline='', encoding='utf-8-sig') as f:
            lines = [ln for ln in f if ln.strip() and not ln.lstrip().startswith('#')]
    except OSError as e:
        raise InputError('cannot read %s: %s' % (path, e.strerror or e))
    if not lines:
        raise InputError('%s: no data' % path)
    delim = ';' if lines[0].count(';') > lines[0].count(',') else ','
    rows = list(csv.reader(lines, delimiter=delim))
    header = [h.strip().lower() for h in rows[0]]
    if 'slave' not in header:
        raise InputError('%s: the header needs a "slave" column' % path)
    known = {'slave', 'name', 'prev', 'prev_port', 'not_present', 'tc_state'}
    cols = {}
    for i, h in enumerate(header):
        m = re.match(r'^([abcd0-3])_(%s)$' % '|'.join(COUNTER_KINDS), h)
        if m:
            cols[i] = (_port(m.group(1), 'header'), m.group(2))
        elif h not in known:
            raise InputError('%s: unknown column %r. Counter columns are named like '
                             'A_invalid, B_rx, C_fwd, D_lost, A_crc; per slave '
                             'not_present and tc_state.' % (path, rows[0][i]))
    slaves, seen = [], set()
    for n, row in enumerate(rows[1:], 2):
        cell = dict(zip(header, (c.strip() for c in row)))
        sid = cell.get('slave', '')
        if not sid:
            raise InputError('%s row %d: empty "slave"' % (path, n))
        if sid in seen:
            raise InputError('%s row %d: slave %r appears twice' % (path, n, sid))
        seen.add(sid)
        counters = {}
        for i, (port, kind) in cols.items():
            v = _count(row[i] if i < len(row) else '', '%s row %d' % (path, n))
            if v is not None:
                counters[(port, kind)] = v
        pp = cell.get('prev_port', '')
        slaves.append({'id': sid, 'name': cell.get('name', ''), 'prev': cell.get('prev', ''),
                       'prev_port': _port(pp, '%s row %d prev_port' % (path, n)) if pp else None,
                       'counters': counters,
                       'not_present': _times(cell.get('not_present', ''),
                                             '%s row %d' % (path, n)),
                       'tc_state': _tc_word(cell.get('tc_state', ''),
                                            '%s row %d' % (path, n))})
    return slaves


def _label(s):
    return 'slave %s (%s)' % (s['id'], s['name']) if s['name'] else 'slave %s' % s['id']


def _build_path(slaves):
    """Order every port with a reading along the path a frame takes. Returns
    (events, assumed_line, warnings); an event is one port of one slave."""
    by_id = {s['id']: s for s in slaves}
    warnings = []
    assumed = all(not s['prev'] and s['prev_port'] is None for s in slaves)
    children = {s['id']: [] for s in slaves}
    root = None
    for i, s in enumerate(slaves):
        prev = s['prev']
        if prev.lower() == 'master' or (not prev and i == 0):
            if root is not None:
                raise InputError('two slaves are connected to the master (%s and %s). '
                                 'Cable redundancy and several masters are not supported.'
                                 % (root['id'], s['id']))
            root = s
            s['parent'] = None
            continue
        parent = by_id.get(prev) if prev else slaves[i - 1]
        if parent is None:
            raise InputError('slave %s: prev %r is not a slave in the file' % (s['id'], prev))
        if parent is s:
            raise InputError('slave %s is its own prev' % s['id'])
        if s['prev_port'] == 0:
            raise InputError('slave %s: prev_port A is the IN port of %s; a slave hangs '
                             'off port B, C or D' % (s['id'], parent['id']))
        s['parent'] = parent
        children[parent['id']].append(s)
    if root is None:
        raise InputError('no slave is connected to the master (a loop in "prev"?)')
    for sid, kids in children.items():
        ports = [k['prev_port'] for k in kids]
        known = [p for p in ports if p is not None]
        if len(set(known)) != len(known):
            raise InputError('two slaves hang off the same port of slave %s' % sid)
        if len(kids) > 3:
            raise InputError('slave %s has more than three slaves behind it' % sid)
        if None not in ports:
            kids.sort(key=lambda k: FRAME_ORDER.index(k['prev_port']))
        elif len(kids) > 1:
            warnings.append('Slave %s has %d slaves behind it and prev_port is missing '
                            'for some: their order is taken from the file.' % (sid, len(kids)))

    events, visited = [], set()

    def has(s, port):
        return any(p == port for p, _ in s['counters'])

    def walk(s):
        if s['id'] in visited:
            raise InputError('"prev" forms a loop at slave %s' % s['id'])
        visited.add(s['id'])
        parent = s['parent']
        events.append({'slave': s, 'port': 0, 'other': parent, 'other_port': s['prev_port'],
                       'master': parent is None, 'certain': True})
        used = set()
        unknown_kids = []
        for k in children[s['id']]:
            walk(k)
            if k['prev_port'] is not None:
                used.add(k['prev_port'])
                events.append({'slave': s, 'port': k['prev_port'], 'other': k,
                               'other_port': 0, 'master': False, 'certain': True})
            else:
                unknown_kids.append(k)
        for p in FRAME_ORDER[1:]:
            if p in used or not has(s, p):
                continue
            other = unknown_kids[0] if len(unknown_kids) == 1 else None
            events.append({'slave': s, 'port': p, 'other': other, 'other_port': 0,
                           'master': False, 'certain': False})

    walk(root)
    if len(visited) != len(slaves):
        missing = [s['id'] for s in slaves if s['id'] not in visited]
        raise InputError('not reachable from the master: slave %s' % ', '.join(missing))
    return events, assumed, warnings


def _segment(ev):
    s = ev['slave']
    here = '%s port %s' % (_label(s), PORT_LETTER[ev['port']])
    if ev['master']:
        return 'between the master\'s network port and %s' % here
    other = ev['other']
    if other is None:
        return 'at %s (the file does not say what is connected there)' % here
    if ev['port'] == 0:
        op = ev['other_port']
        there = _label(other) + (' port %s' % PORT_LETTER[op] if op is not None else '')
        return 'between %s and %s' % (there, here)
    text = 'between %s and %s port A' % (here, _label(other))
    if not ev['certain']:
        text += ' (if that is the port it is plugged into: prev_port was not given)'
    return text


def _behind(slaves, events):
    """Slaves in path order, and per slave id every slave behind it."""
    order = [ev['slave'] for ev in events if ev['port'] == 0]
    behind = {s['id']: [] for s in slaves}
    for s in order:
        p = s['parent']
        while p is not None:
            behind[p['id']].append(s)
            p = p['parent']
    return order, behind


TC_NOT_PRESENT, TC_NO_COMM, TC_LINK_MISSING, TC_LINK_EXTRA = 0x0100, 0x0200, 0x0400, 0x0800
TC_LINK_TEXT = {
    TC_LINK_MISSING: 'no link, where the configuration expects one',
    TC_NO_COMM: 'a physical link but no EtherCAT communication: the device at the other '
                'end has a link but does not take part in EtherCAT',
    TC_LINK_EXTRA: 'a link where the configuration expects none: something is plugged in '
                   'that the configuration does not know',
}
_NO_COMM_CAUSES = ('Not a frame error: frames are not damaged, nothing at the far end '
                   'answers them. Typical: a device still booting or needing a restart '
                   'after a protocol or firmware change, a multi-protocol device set to '
                   'another protocol, a cable into a socket or device that is not '
                   'EtherCAT.')


def _states(slaves, events):
    """What the master reports now, from the tc_state words: groups of slaves that are
    missing, link flags per port, and slaves below OP or with an error flag."""
    order, behind = _behind(slaves, events)

    def gone(s):
        return s['tc_state'] is not None and bool(s['tc_state'] & TC_NOT_PRESENT)

    def ports_of(st):
        return [i for i in range(4) if st >> (12 + i) & 1]

    def link_bits(st):
        return {b for b in TC_LINK_TEXT if st & b}

    def ambiguous(st):
        # Several ports and several link flags: the word does not say which is which.
        return len(ports_of(st)) > 1 and len(link_bits(st)) > 1

    def texts(bits):
        return [TC_LINK_TEXT[b] for b in sorted(TC_LINK_TEXT) if b in bits]

    def segment(s, port):
        if port == 0:
            ev = next(e for e in events if e['slave'] is s and e['port'] == 0)
            return _segment(ev)
        kids = [k for k in slaves if k.get('parent') is s]
        on_port = [k for k in kids if k['prev_port'] == port]
        if on_port:
            return 'between %s port %s and %s port A' % (_label(s), PORT_LETTER[port],
                                                        _label(on_port[0]))
        if any(k['prev_port'] is None for k in kids):
            return ('at %s port %s (prev_port not given: which slave hangs there was not '
                    'checked)' % (_label(s), PORT_LETTER[port]))
        return 'at %s port %s (nothing configured there in the file)' % (
            _label(s), PORT_LETTER[port])

    missing, explained, covered = [], set(), set()
    for s in order:
        if not gone(s):
            continue
        a, top = s['parent'], True
        while a is not None:          # a slave with no State between two gone ones
            if gone(a):               # still belongs to the upper group
                top = False
                break
            a = a['parent']
        if not top:
            continue
        ev = next(e for e in events if e['slave'] is s and e['port'] == 0)
        group = [s] + [b for b in behind[s['id']] if gone(b)]
        item = {'slave': s['id'], 'name': s['name'], 'segment': _segment(ev),
                'missing': len(group), 'slaves': [g['id'] for g in group]}
        p, pp = s['parent'], s['prev_port']
        st = p['tc_state'] if p is not None else None
        if p is None:
            item['cause'] = 'first'
            item['reason'] = ('The first slave is missing: read DevState for a link error '
                              'at the master\'s network port.')
        elif st is None:
            item['cause'] = 'unconfirmed'
            item['reason'] = ('The break is in front of %s, but the State of %s was not '
                              'given. Check that connection and the supply of %s.'
                              % (_label(s), _label(p), _label(s)))
        else:
            ports, bits = ports_of(st), link_bits(st)
            port = pp if pp is not None else (ports[0] if len(ports) == 1 else None)
            if port is not None:
                covered.add((p['id'], port))
            if bits and not ports:
                item['cause'] = 'unconfirmed'
                item['reason'] = ('The State of %s (0x%04X) flags a link problem but names '
                                  'no port. The break is most likely in front of %s: check '
                                  'that connection and its supply.' % (_label(p), st, _label(s)))
            elif ambiguous(st) and (port is None or port in ports):
                item['cause'] = 'ambiguous'
                item['reason'] = ('The State of %s (0x%04X) sets several link flags for '
                                  'ports %s: which flag belongs to which port cannot be '
                                  'told. The break is in front of %s either way: no link, '
                                  'or a link without communication.'
                                  % (_label(p), st, ', '.join(PORT_LETTER[i] for i in ports),
                                     _label(s)))
            elif port in ports and TC_LINK_MISSING in bits:
                item['cause'] = 'link-down'
                item['reason'] = ('%s reports no link on port %s (State 0x%04X): the cable '
                                  'or connectors of this connection, or the supply of %s.'
                                  % (_label(p), PORT_LETTER[port], st, _label(s)))
            elif port in ports and TC_NO_COMM in bits:
                item['cause'] = 'no-communication'
                item['reason'] = ('%s has a physical link on port %s but no communication '
                                  '(State 0x%04X). %s' % (_label(p), PORT_LETTER[port], st,
                                                          _NO_COMM_CAUSES))
            else:
                item['cause'] = 'unconfirmed'
                item['reason'] = ('The break is in front of %s, but the State of %s (0x%04X) '
                                  'flags no link problem on the port to it. Check that '
                                  'connection and the supply of %s.'
                                  % (_label(s), _label(p), st, _label(s)))
            if item['cause'] in ('link-down', 'no-communication'):
                explained.add((p['id'], port))
                if pp is None:
                    item['reason'] += (' prev_port was not given: that %s hangs off port %s '
                                       'was assumed, not checked.'
                                       % (_label(s), PORT_LETTER[port]))
        item['certain'] = item['cause'] in ('link-down', 'no-communication')
        present = [b for b in behind[s['id']] if b['tc_state'] is not None and not gone(b)]
        if present:
            item['certain'] = False
            item['reason'] += (' But %s, behind it, is present, which a break here would not '
                               'allow: check prev/prev_port and the readings.'
                               % _label(present[0]))
        missing.append(item)

    links = []
    for s in order:
        st = s['tc_state']
        if st is None or gone(s) or not link_bits(st):
            continue
        ports, bits = ports_of(st), link_bits(st)
        base = {'slave': s['id'], 'name': s['name'], 'hex': '0x%04X' % st}
        if not ports:
            links.append(dict(base, port=None, segment='at %s, port not named' % _label(s),
                              flags=texts(bits)))
        elif ambiguous(st):
            left = [i for i in ports if (s['id'], i) not in covered]
            if left:
                links.append(dict(base, port=', '.join(PORT_LETTER[i] for i in ports),
                                  segment='at %s ports %s' % (
                                      _label(s), ', '.join(PORT_LETTER[i] for i in ports)),
                                  flags=texts(bits),
                                  reason='Several ports and several flags: which flag '
                                         'belongs to which port cannot be told.'))
        else:
            for port in ports:
                if (s['id'], port) in explained:
                    continue
                item = dict(base, port=PORT_LETTER[port], segment=segment(s, port),
                            flags=texts(bits))
                if TC_NO_COMM in bits:
                    item['reason'] = _NO_COMM_CAUSES
                links.append(item)

    not_op = []
    for s in order:
        st = s['tc_state']
        if st is None or gone(s) or (st & 0x0F == 8 and not st & 0x00F0):
            continue
        d = decode_tc_state(st)
        not_op.append({'slave': s['id'], 'name': s['name'], 'hex': d['hex'],
                       'state': d['state'],
                       'flags': [f for b, f in TC_SLAVE_FLAGS if st & b and b < 0x0100]})
    return missing, links, not_op


def _dropouts(slaves, events, rise):
    """Slaves at the top of a group that went missing together, in path order. rise:
    per slave id, how often it went missing in the period looked at (the rise between
    two readings, or the count above the start-up value); None = not known."""
    order, behind = _behind(slaves, events)
    out = []
    for s in order:
        r = rise.get(s['id'])
        if not r:
            continue
        parent = s['parent']
        up = rise.get(parent['id']) if parent else 0
        if up is not None and up >= r:
            continue              # dropped out with the slave before it, nothing more
        ev = next(e for e in events if e['slave'] is s and e['port'] == 0)
        after = [rise.get(b['id']) for b in behind[s['id']]]
        item = {'slave': s['id'], 'name': s['name'], 'segment': _segment(ev),
                'count': r - (up or 0), 'behind': len(after), 'certain': True}
        if up:
            item['count_note'] = ('%d more often than the slave before it' % item['count'])
        if any(a is not None and a < r for a in after):
            item['certain'] = False
            item['reason'] = ('Only a suspicion: not every slave behind it went missing as '
                              'often, which a broken connection would have caused. The '
                              'slave itself may have restarted or lost its supply.')
        elif up is None:
            item['certain'] = False
            item['reason'] = ('The slave before it has no count, so the break may be '
                              'further upstream.')
        out.append(item)
    return out


def localise(slaves, baseline=None):
    events, assumed, warnings = _build_path(slaves)
    notes = list(warnings)
    base = {s['id']: s['counters'] for s in baseline} if baseline else None
    if base is not None:
        unknown = [s['id'] for s in slaves if s['id'] not in base]
        if unknown:
            notes.append('Not in the baseline, taken as starting from 0: slave %s.'
                         % ', '.join(unknown))
    saturated, cleared, unread = [], [], []

    def value(s, port, kind):
        now = s['counters'].get((port, kind))
        if now is None:
            return None
        where = '%s port %s %s' % (_label(s), PORT_LETTER[port], kind)
        if now == 255:
            saturated.append(where)
        if base is None:
            return now
        if s['id'] in base and (port, kind) not in base[s['id']]:
            if now:
                unread.append(where)
            return now
        before = base.get(s['id'], {}).get((port, kind), 0)
        if now < before:
            cleared.append(where)
            return now
        return now - before

    has_np = any(s['not_present'] is not None for s in slaves)
    dropouts, since_start, low = [], [], None
    if has_np:
        # TwinCAT counts the start-up once, so every slave reads the same low value
        # after an activation. More than that means it went missing since: perhaps
        # long ago, perhaps still. A link that stays down raises no count between two
        # readings, so this is read with and without a baseline. Nothing can go missing
        # less often than the slave next to the master, so its count is the start-up
        # value; a lower count elsewhere was reset or the slave was added later.
        root = next(ev['slave'] for ev in events if ev['master'])
        counts = [s['not_present'] for s in slaves if s['not_present'] is not None]
        low = root['not_present'] if root['not_present'] is not None else min(counts)
        below = [s for s in slaves if s['not_present'] is not None and s['not_present'] < low]
        excess = {s['id']: None if s['not_present'] is None or s in below
                  else s['not_present'] - low for s in slaves}
        since_start = _dropouts(slaves, events, excess)
        if below:
            notes.append('not_present lower than the first slave\'s (%d), so added, '
                         'replaced or reset since the start-up; not used: %s.'
                         % (low, '; '.join(_label(s) for s in below)))
    if has_np and base is not None:
        base_np = {s['id']: s['not_present'] for s in baseline}
        rise, np_unread = {}, []
        for s in slaves:
            now, before = s['not_present'], base_np.get(s['id'])
            if now is None:
                rise[s['id']] = None
            elif before is None:
                rise[s['id']] = None      # no rise known; the since-start count still is
                np_unread.append(_label(s))
            elif now < before:
                rise[s['id']] = now
                cleared.append('%s not_present' % _label(s))
            else:
                rise[s['id']] = now - before
        dropouts = _dropouts(slaves, events, rise)
        rose = {d['slave'] for d in dropouts}
        since_start = [d for d in since_start if d['slave'] not in rose]
        if np_unread:
            notes.append('not_present was not in the baseline, so no rise is known, only '
                         'the count since the start-up: %s.' % '; '.join(np_unread))
    if since_start:
        notes.append('not_present was read against the first slave\'s count, %d, taken as '
                     'the start-up value: a higher count means the slave went missing '
                     'since the configuration was last activated, not when, and not '
                     'whether it is still missing (tc_state says that).' % low)
    elif has_np and base is None:
        notes.append('No slave has a higher not_present count than the first one (%d): '
                     'nothing went missing since the start-up, unless the whole network '
                     'did. For dropouts that come and go, pass an earlier reading as '
                     '--baseline.' % low)

    has_state = any(s['tc_state'] is not None for s in slaves)
    missing, links, not_op = _states(slaves, events) if has_state else ([], [], [])
    by_id = {s['id']: s for s in slaves}
    for d in since_start:
        st = by_id[d['slave']]['tc_state']
        d['still_missing'] = None if st is None else bool(st & TC_NOT_PRESENT)

    kinds_seen = {k for s in slaves for _, k in s['counters']}
    findings, lost, forwarded = [], [], []
    for order, ev in enumerate(events):
        s, p = ev['slave'], ev['port']
        v = {k: value(s, p, k) for k in COUNTER_KINDS}
        initial = max((v[k] or 0) for k in ('invalid', 'rx'))
        crc = v['crc'] or 0
        item = {'order': order, 'slave': s['id'], 'name': s['name'], 'port': p,
                'letter': PORT_LETTER[p], 'segment': _segment(ev),
                'counters': {k: x for k, x in v.items() if x is not None}}
        if initial or crc:
            item['basis'] = 'initial' if initial else 'master-count'
            item['count'] = initial or crc
            if v['invalid'] is not None and v['rx'] is not None \
                    and bool(v['invalid']) != bool(v['rx']):
                item['hint'] = ('Only one of the two counters (invalid frame, RX '
                                'error) counted. Interference on a cable normally '
                                'raises both, so this leans towards one of the two '
                                'devices rather than the cable.')
            findings.append(item)
        if v['fwd']:
            forwarded.append(item)
        if v['lost']:
            lost.append(item)

    result = {'slaves': len(slaves), 'notes': notes,
              'topology': 'assumed' if assumed else 'given', 'baseline': base is not None,
              'fault': None, 'also': [], 'lost_link': lost, 'dropouts': dropouts,
              'since_start': since_start, 'missing': missing, 'links': links,
              'not_op': not_op, 'verdict': 'clean'}
    if assumed and len(slaves) > 1:
        notes.append('No prev/prev_port given: assumed one line, each slave cabled to '
                     'the row above. That is wrong for a network with junctions or '
                     'couplers with a second outgoing port; give prev and prev_port '
                     'there (see references/hardware-counters.md).')
    if findings:
        first = findings[0]
        result['fault'] = first
        result['verdict'] = 'fault'
        same = [f for f in findings[1:] if f['segment'] == first['segment']]
        rest = [f for f in findings[1:] if f['segment'] != first['segment']]
        if same:
            first['both_directions'] = True
        result['also'] = rest
        if rest:
            if all(f['basis'] == 'initial' for f in rest):
                notes.append('The other ports listed have first-detection errors of '
                             'their own: each is a separate fault, not an echo of the '
                             'first.')
            else:
                notes.append('For ports known only by a master-shown count, this tool '
                             'cannot tell a separate fault from the first one seen '
                             'again downstream. Fix the first, clear the counters, '
                             'measure again.')
    elif forwarded:
        result['verdict'] = 'forwarded-only'
        result['forwarded_first'] = forwarded[0]
        notes.append('Forwarded errors but no first-detection error anywhere before '
                     'them. The data is incomplete: a slave upstream was not read, its '
                     'counters were cleared, or it does not count. Read every slave '
                     'between the master and the first port with forwarded errors.')
    elif missing:
        result['verdict'] = 'missing'
    elif links:
        result['verdict'] = 'link'
    elif lost:
        result['verdict'] = 'lost-link'
    elif dropouts or since_start:
        result['verdict'] = 'dropout'
    elif not_op:
        result['verdict'] = 'not-op'
    if missing:
        # Slaves gone now outrank counts that may be old; the fault, if any, stays in
        # result['fault'] and is reported below the missing segment.
        result['verdict'] = 'missing'
    if 'fwd' not in kinds_seen and 'invalid' not in kinds_seen and 'rx' not in kinds_seen \
            and 'crc' in kinds_seen and findings:
        notes.append('Only master-shown counts were given. If the master shows first-'
                     'detection and forwarded errors as one number, the first port in '
                     'frame order is still the fault; later ports may only repeat it.')
    if saturated:
        notes.append('At 255 a counter stops: read "at least 255". Affected: %s.'
                     % '; '.join(saturated))
    if cleared:
        notes.append('Lower than in the baseline, so cleared in between; the new value '
                     'was used as is: %s.' % '; '.join(cleared))
    if unread:
        notes.append('Not read in the baseline, so the whole count was used, not the '
                     'rise: %s.' % '; '.join(unread))
    if (findings or forwarded or lost) and base is None:
        notes.append('One reading cannot tell a live fault from old counts: a few '
                     'errors at power-up, or when a neighbour is switched off, are '
                     'normal. Clear the counters, run the machine, read again, and '
                     'pass the earlier reading as --baseline.')
    if result['verdict'] == 'clean':
        text = 'No errors in the data given.'
        if kinds_seen & {'invalid', 'rx', 'fwd'}:
            text += (' Under TwinCAT, with Log CRC Counters on, the documentation says '
                     'the master collects and clears the frame error registers: use '
                     'the counts it shows (references/masters/twincat.md).')
        if 'lost' in kinds_seen:
            text += ' A lost link counter of 0 can also mean the slave does not have one.'
        notes.append(text)
        if 'lost' not in kinds_seen and not has_np and not has_state:
            notes.append('A link that drops cleanly (a connector pulled, a device '
                         'without power) leaves no frame error, so the CRC counts can '
                         'be 0 after real dropouts. For dropouts, give the lost-link '
                         'counters (0x0310, 0x0312) or TwinCAT\'s not-present counts '
                         '(the Changes column), read before anything is cleared.')
    return result


# --- TwinCAT: topology from the project files --------------------------------------
#
# Checked against one project under TwinCAT 3.1 build 4024.55, box by box against the
# Previous Port fields:
# - the boxes of an EtherCAT device are nested <Box> elements in the order of the I/O
#   tree, which is the order of the Online tab; the box Ids are not in that order
# - <EtherCAT PortABoxInfo="#xPPIIIIII">: the low 24 bits are the Id of the box that
#   port A is cabled to, the high byte is that box's port (00 = A .. 03 = D);
#   #x00ffffff is the master
# - a box with Disabled="true" stays in the file with an outdated PortABoxInfo
# - a box that is not a slave (the EK1200 E-bus supply of an embedded PC) has no row in
#   the Online tab but is still named as upstream by the box after it
# Anything else is refused, never guessed: a wrong prev blames the wrong cable.

MASTER_INFO = 0x00FFFFFF
NOT_A_SLAVE = re.compile(r'\bEK1200\b', re.I)


def _number(text, what):
    t = (text or '').strip().lower()
    try:
        if t.startswith(('#x', '0x')):
            return int(t[2:], 16)
        return int(t)
    except ValueError:
        raise InputError('%s: not a number: %r' % (what, text))


def _own(elem, tag):
    """First element called tag inside elem, not looking inside nested boxes."""
    todo = list(elem)
    while todo:
        e = todo.pop(0)
        if e.tag == tag:
            return e
        if e.tag != 'Box':
            todo.extend(e)
    return None


def _project_files(path):
    if os.path.isfile(path):
        return [path]
    if not os.path.isdir(path):
        raise InputError('no such file or folder: %s' % path)
    out = []
    for root, dirs, files in os.walk(path):
        dirs.sort()
        out += [os.path.join(root, f) for f in sorted(files)
                if f.lower().endswith(('.xti', '.tsproj'))]
    return out


def _ethercat_devices(path):
    found = []
    for fn in _project_files(path):
        try:
            with open(fn, 'rb') as f:
                root = ET.fromstring(f.read())
        except OSError as e:
            raise InputError('cannot read %s: %s' % (fn, e.strerror or e))
        except ET.ParseError as e:
            raise InputError('%s: not readable as XML (%s)' % (fn, e))
        for e in root.iter():
            if isinstance(e.tag, str) and '}' in e.tag:
                e.tag = e.tag.split('}', 1)[1]    # drop an XML namespace, if any
        for dev in root.iter('Device'):
            boxes = list(dev.iter('Box'))
            if any(_own(b, 'EtherCAT') is not None for b in boxes):
                elem = _own(dev, 'Name')
                name = (elem.text or '').strip() if elem is not None else os.path.basename(fn)
                if name in ('', '__FILENAME__'):
                    # A device kept in its own .xti stores this placeholder: the
                    # device's name is the file's name.
                    name = os.path.splitext(os.path.basename(fn))[0]
                found.append((name, boxes))
    return found


def read_topology(path, device=None, not_slaves=()):
    """prev/prev_port per slave of one EtherCAT device, from TwinCAT project files."""
    found = _ethercat_devices(path)
    if not found:
        raise InputError('no EtherCAT device with boxes in %s. Give the folder that holds '
                         'the .tsproj; boxes kept in files of their own are not read.' % path)
    names = [n for n, _ in found]
    if device is not None:
        found = [d for d in found if d[0] == device]
        if not found:
            raise InputError('no EtherCAT device named %r; found: %s'
                             % (device, '; '.join(names)))
    if len(found) > 1:
        raise InputError('more than one EtherCAT device: %s. Choose one with --device.'
                         % '; '.join(names))
    dev_name, elems = found[0]

    boxes, order = {}, []
    for b in elems:
        nm = _own(b, 'Name')
        name = (nm.text or '').strip() if nm is not None else ''
        bid = _number(b.get('Id'), 'box %r: Id' % name)
        if bid in boxes:
            raise InputError('box Id %d appears twice (%r and %r)'
                             % (bid, boxes[bid]['name'], name))
        ecat = _own(b, 'EtherCAT')
        attrs = list(ecat.attrib.values()) if ecat is not None else []
        rec = {'id': bid, 'name': name,
               'disabled': (b.get('Disabled') or '').lower() == 'true',
               'slave': not (name in not_slaves or NOT_A_SLAVE.search(name)
                             or any(NOT_A_SLAVE.search(v) for v in attrs)),
               'info': ecat.get('PortABoxInfo') if ecat is not None else None}
        if ecat is None and rec['slave'] and not rec['disabled']:
            if b.get('File'):
                raise InputError('box %r is kept in a file of its own (%s): not read by '
                                 'this tool' % (name, b.get('File')))
            raise InputError('box %r has no <EtherCAT> element' % name)
        boxes[bid] = rec
        order.append(rec)

    def upstream(rec, seen):
        if rec['info'] is None:
            raise InputError('box %r has no PortABoxInfo' % rec['name'])
        v = _number(rec['info'], 'box %r: PortABoxInfo' % rec['name'])
        if v == MASTER_INFO:
            return None, None
        port, uid = v >> 24, v & 0xFFFFFF
        if port > 3:
            raise InputError('box %r: PortABoxInfo %s names port %d; only 0-3 (A-D) are '
                             'known' % (rec['name'], rec['info'], port))
        up = boxes.get(uid)
        if up is None:
            raise InputError('box %r: PortABoxInfo %s names box Id %d, which is not in '
                             'device %r' % (rec['name'], rec['info'], uid, dev_name))
        if up['disabled']:
            raise InputError('box %r is cabled to %r, which is disabled'
                             % (rec['name'], up['name']))
        if not up['slave']:
            if up['id'] in seen:
                raise InputError('PortABoxInfo forms a loop at box %r' % up['name'])
            return upstream(up, seen | {up['id']})
        if port == 0:
            raise InputError('box %r: PortABoxInfo %s names port A of %r, which is an IN '
                             'port' % (rec['name'], rec['info'], up['name']))
        return up, port

    slaves = [r for r in order if r['slave'] and not r['disabled']]
    if not slaves:
        raise InputError('device %r has no enabled slave' % dev_name)
    for i, r in enumerate(slaves, 1):
        r['no'] = i
    rows = []
    for r in slaves:
        up, port = upstream(r, {r['id']})
        rows.append({'slave': r['no'], 'name': r['name'],
                     'prev': 'master' if up is None else up['no'],
                     'prev_port': '' if up is None else PORT_LETTER[port]})
    return {'device': dev_name, 'rows': rows,
            'disabled': [r['name'] for r in order if r['disabled']],
            'not_slaves': [r['name'] for r in order if not r['slave'] and not r['disabled']]}


def print_topology(t):
    def ascii_(text):
        return text.encode('ascii', 'replace').decode('ascii')
    rows = t['rows']
    print('# TwinCAT topology of %s: %d slaves, first %s, last %s.'
          % (ascii_(t['device']), len(rows), ascii_(rows[0]['name']), ascii_(rows[-1]['name'])))
    print('# Check against the Online tab: the same number of rows, the same first and last')
    print('# name, and the Previous Port of one slave on a junction or a second coupler port.')
    if t['disabled']:
        print('# Left out, disabled: %s' % ascii_('; '.join(t['disabled'])))
    if t['not_slaves']:
        print('# Left out, not a slave (its slaves are cabled to its upstream): %s'
              % ascii_('; '.join(t['not_slaves'])))
    if any(ascii_(r['name']) != r['name'] for r in rows):
        print('# Characters outside ASCII in names are shown as "?".')
    print('# Add the counter columns (A_crc, A_lost, not_present, ...) for localise.')
    out = io.StringIO()
    w = csv.writer(out, lineterminator='\n')
    w.writerow(['slave', 'name', 'prev', 'prev_port'])
    for r in rows:
        w.writerow([r['slave'], ascii_(r['name']), r['prev'], r['prev_port']])
    sys.stdout.write(out.getvalue())


# --- Output ------------------------------------------------------------------------

def _wrap(text, indent='  ', width=88):
    words, line, out = text.split(), indent, []
    for w in words:
        if len(line) + len(w) + 1 > width and line.strip():
            out.append(line.rstrip())
            line = indent
        line += w + ' '
    out.append(line.rstrip())
    return '\n'.join(out)


def print_decoded(d):
    print('%s = %s' % (d['register'], d['hex']))
    if 'state' in d:
        print('  State: %s' % (d['state'] or 'not a valid state'))
        if d.get('allows'):
            print('  In this state: %s' % d['allows'])
    if 'error' in d:
        print('  Error bit: %s' % ('SET' if d['error'] else 'not set'))
        if d['warning']:
            print('  Warning bit: SET')
    if 'meaning' in d:
        print('  Meaning: %s' % d['meaning'])
    if 'error_register' in d:
        print('  Error register (0x1001): %s' % d['error_register'])
    if 'raised' in d:
        print('  Raised:  %s' % d['raised'])
        print('  Kind:    %s' % d['kind'])
    if 'ports' in d and d['ports'] and isinstance(d['ports'][0], dict):
        print('  EEPROM loaded / PDI operational: %s' % ('yes' if d['eeprom_loaded_pdi_operational'] else 'NO'))
        print('  PDI watchdog: %s' % ('ok' if d['pdi_watchdog_ok'] else 'expired'))
        for p in d['ports']:
            print('  Port %d (%s): %-7s loop %-6s %s' % (
                p['port'], p['letter'], 'link,' if p['physical_link'] else 'no link,',
                p['loop'] + ',', 'communication' if p['communication'] else 'no communication'))
    if 'flags' in d:
        if d.get('healthy'):
            print('  Healthy: nothing set.' if 'state' not in d else '  Healthy.')
        for f in d['flags']:
            print(_wrap('- ' + f, indent='  '))
    if 'check' in d:
        print(_wrap('Check: ' + d['check']))
    if 'listed_by' in d:
        print('  Listed by: %s' % ', '.join(d['listed_by']))
    if 'caution' in d:
        print(_wrap('Caution: ' + d['caution']))
    for n in d.get('notes', []):
        print(_wrap('Note: ' + n))


def _counter_text(c):
    return ', '.join('%s=%d' % (k, c[k]) for k in COUNTER_KINDS if k in c)


def print_localised(r):
    word = 'rise since the baseline' if r['baseline'] else 'counts'
    print('%d slaves, topology %s, %s.' % (r['slaves'], r['topology'],
                                         'two readings compared' if r['baseline'] else 'one reading'))
    f = r['fault']
    if r['missing']:
        m = r['missing'][0]
        print('\nSLAVES MISSING NOW: %s' % m['segment'])
    if f:
        print('\nFAULT LOCATION: %s' % f['segment'])
        print(_wrap('First port in frame order with errors: slave %s port %s (%s: %s).'
                    % (f['slave'], f['letter'], word, _counter_text(f['counters']))))
        if f.get('both_directions'):
            print(_wrap('The port at the other end of the same connection has errors '
                        'too: both directions are affected.'))
        if f.get('hint'):
            print(_wrap(f['hint']))
        print(_wrap('Check in this order: reseat both connectors; replace the cable; '
                    'routing next to motor or power cables, shield and earthing at '
                    'both ends; supply of both devices; then swap the devices. Inside '
                    'one terminal block the "cable" is the contacts between the two '
                    'terminals.'))
    elif r.get('forwarded_first'):
        ff = r['forwarded_first']
        print('\nNO LOCATION: forwarded errors only, first at slave %s port %s.'
              % (ff['slave'], ff['letter']))
    elif not r['missing']:
        print('\nNo errors found.' if r['verdict'] == 'clean' else '\nNo frame errors. See below.')
    if r['missing']:
        print('\nMissing now (tc_state: not present), in path order:')
        for m in r['missing']:
            n = m['missing']
            which = 'slave %s' % m['slave'] if n == 1 else 'slave %s and %d behind it' % (
                m['slave'], n - 1)
            print(_wrap('- %s: %d slave%s missing, %s' % (
                m['segment'], n, '' if n == 1 else 's', which), indent='  '))
            print(_wrap(m['reason'], indent='    '))
        print(_wrap('A slave that is missing raises no counter between two readings; the '
                    'State words are the evidence.'))
    if r['links']:
        print('\nLink flags in tc_state:')
        for a in r['links']:
            print(_wrap('- %s (State %s): %s' % (a['segment'], a['hex'], '; '.join(a['flags'])),
                        indent='  '))
            if a.get('reason'):
                print(_wrap(a['reason'], indent='    '))
    if r['not_op']:
        print('\nNot in OP, or with an error flag (decode with ecdiag.py twincat state):')
        for a in r['not_op']:
            text = '- %s: %s, %s' % (_label({'id': a['slave'], 'name': a['name']}), a['hex'],
                                     a['state'] or 'not a valid state')
            if a['flags']:
                text += ': ' + '; '.join(a['flags'])
            print(_wrap(text, indent='  '))
    if r['also']:
        print('\nAlso with errors, in frame order:')
        for a in r['also']:
            print(_wrap('- %s: %s' % (a['segment'], _counter_text(a['counters'])), indent='  '))
    if r['lost_link']:
        print('\nLost link (the link dropped and came back):')
        for a in r['lost_link']:
            print(_wrap('- %s: %d' % (a['segment'], a['counters']['lost']), indent='  '))
        print(_wrap('A loose connector, a damaged cable, or the device at the other '
                    'end losing power. If it rises when a drive or conveyor starts, '
                    'suspect cable movement or interference. Often only one end of a '
                    'connection counts it; that still names the connection.'))
    if r['dropouts']:
        print('\nWent missing together (not-present count, rise since the baseline):')
        for d in r['dropouts']:
            text = '- %s: %d time%s, with the %d slave%s behind it' % (
                d['segment'], d['count'], '' if d['count'] == 1 else 's',
                d['behind'], '' if d['behind'] == 1 else 's')
            if d.get('count_note'):
                text += ' (%s)' % d['count_note']
            print(_wrap(text, indent='  '))
            if d.get('reason'):
                print(_wrap(d['reason'], indent='    '))
        print(_wrap('Every slave behind a break goes missing with it, so the break is '
                    'at the connection into the first one: its connector and cable, or '
                    'the supply of that slave.'))
    if r['since_start']:
        print('\nWent missing together since the start-up (not-present count above the '
              'first slave\'s):')
        for d in r['since_start']:
            text = '- %s: %d time%s, with the %d slave%s behind it' % (
                d['segment'], d['count'], '' if d['count'] == 1 else 's',
                d['behind'], '' if d['behind'] == 1 else 's')
            if d.get('still_missing'):
                text += ' (still missing now)'
            if r['baseline']:
                text += ' (before the first reading: no rise between the two)'
            print(_wrap(text, indent='  '))
            if d.get('reason'):
                print(_wrap(d['reason'], indent='    '))
    for n in r['notes']:
        print()
        print(_wrap('Note: ' + n))


# --- Command line ------------------------------------------------------------------

def parse_value(text):
    t = text.strip().replace('_', '')
    low = t.lower()
    try:
        if low.startswith('0x'):
            return int(low[2:], 16)
        if low.startswith('16#'):
            return int(low[3:], 16)
        if re.search(r'[a-f]', low):
            return int(low, 16)
        return int(low)
    except ValueError:
        raise InputError('not a number: %r (write hex as 0x001B or 16#001B)' % text)


DECODERS = {'al': decode_al, 'state': decode_state, 'dl': decode_dl, 'sdo': decode_sdo}
TC_DECODERS = {'state': decode_tc_state, 'devstate': decode_tc_devstate}


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog='ecdiag.py', description='Decode EtherCAT diagnostic values and locate a '
        'bad cable from the error counters. Reads only what you give it; it never '
        'talks to a network.')
    sub = ap.add_subparsers(dest='cmd')
    helps = {'al': 'AL status code (0x0134)', 'state': 'AL status (0x0130)',
             'dl': 'DL status (0x0110)', 'sdo': 'CoE SDO abort code'}
    for name in DECODERS:
        p = sub.add_parser(name, help=helps[name])
        p.add_argument('values', nargs='*', metavar='value')
        p.add_argument('--json', action='store_true')
        if name in ('al', 'sdo'):
            p.add_argument('--list', action='store_true', help='print the whole table')
    tc = sub.add_parser('twincat', help='TwinCAT words: state, devstate; topology '
                        'from the project files')
    tc.add_argument('word', choices=sorted(TC_DECODERS) + ['topology'])
    tc.add_argument('values', nargs='+', metavar='value',
                    help='values to decode, or for topology the project folder')
    tc.add_argument('--device', help='topology: the EtherCAT device, by its name in the '
                    'I/O tree, when the project has more than one')
    tc.add_argument('--not-slave', action='append', default=[], metavar='NAME',
                    help='topology: a box, by name, that is not an EtherCAT slave (no row '
                    'in the Online tab). EK1200 boxes are recognised without it')
    tc.add_argument('--json', action='store_true')
    em = sub.add_parser('emcy', help='CoE emergency: error code class, error register '
                        'bits (CiA 301)')
    em.add_argument('code', help='the error code, hex: 0x8188')
    em.add_argument('error_register', nargs='?', help='the error register, hex: 0x11')
    em.add_argument('--json', action='store_true')
    lo = sub.add_parser('localise', aliases=['localize'],
                        help='fault location from per-port error counters (CSV)')
    lo.add_argument('counters')
    lo.add_argument('--baseline', help='an earlier reading of the same counters')
    lo.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 2
    try:
        if args.cmd in ('localise', 'localize'):
            now = read_counters(args.counters)
            before = read_counters(args.baseline) if args.baseline else None
            r = localise(now, before)
            if args.json:
                print(json.dumps(r, indent=2))
            else:
                print_localised(r)
            return 0 if r['verdict'] == 'clean' else 1
        if args.cmd == 'emcy':
            vals = []
            for text in (args.code, args.error_register):
                if text is None:
                    vals.append(None)
                    continue
                bare = text.strip().replace('_', '')
                if bare.isdigit() and int(bare) != 0:
                    raise InputError('%s: write emergency values in hex, 0x%s: TwinCAT\'s '
                                     'logger shows them in hex without the 0x'
                                     % (text, text.strip()))
                vals.append(parse_value(text))
            try:
                d = decode_emcy(*vals)
            except ValueError as e:
                raise InputError(str(e))
            if args.json:
                print(json.dumps(d, indent=2))
            else:
                print_decoded(d)
            return 0 if d['known'] else 1
        if args.cmd == 'twincat' and args.word == 'topology':
            if len(args.values) != 1:
                raise InputError('topology takes one project folder (or one .xti/.tsproj)')
            t = read_topology(args.values[0], args.device, args.not_slave)
            if args.json:
                print(json.dumps(t, indent=2))
            else:
                print_topology(t)
            return 0
        if getattr(args, 'list', False):
            table = AL_CODES if args.cmd == 'al' else SDO_ABORTS
            width = 4 if args.cmd == 'al' else 8
            for code in sorted(table):
                print('0x%0*X  %s' % (width, code, table[code][0]))
            return 0
        if not args.values:
            raise InputError('give a value to decode')
        fn = TC_DECODERS[args.word] if args.cmd == 'twincat' else DECODERS[args.cmd]
        results = []
        for text in args.values:
            try:
                results.append(fn(parse_value(text)))
            except ValueError as e:
                raise InputError('%s: %s' % (text, e))
        if args.json:
            print(json.dumps(results if len(results) > 1 else results[0], indent=2))
        else:
            for i, d in enumerate(results):
                if i:
                    print()
                print_decoded(d)
        return 0 if all(d.get('known', True) for d in results) else 1
    except InputError as e:
        print('ecdiag: %s' % e, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
