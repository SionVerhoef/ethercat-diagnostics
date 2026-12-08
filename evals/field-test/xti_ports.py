#!/usr/bin/env python3
"""Show how a TwinCAT project stores the EtherCAT topology (field test, step 7).

    py -3 evals\\field-test\\xti_ports.py <project folder>

Reads every .tsproj and .xti below the folder and prints, per <Box>: the file, the nesting
depth, the Box Id, whether it is disabled, the box name and the attributes of its <EtherCAT>
element whose name starts with "Port" or contains "BoxInfo", with PortPhys decoded per port.
Of all other attributes it prints the names only, never the values. It reads only and writes
nothing.

File and box names are printed as they are: replace any that identify a customer, site or
machine before the output goes into the results.
"""
import os
import re
import sys

TOKEN = re.compile(r'<Box\b([^>]*?)(/?)>|</Box>|<Name>([^<]*)</Name>|<EtherCAT\b([^>]*)>')
ATTR = re.compile(r'([\w:.-]+)\s*=\s*"([^"]*)"')
SHOWN = re.compile(r'^Port|BoxInfo')
PHYS = {0: 'none', 1: 'Ethernet', 3: 'E-bus'}


def port_phys(text):
    """PortPhys: one hex digit per port, port A lowest."""
    t = text.strip().lower()
    try:
        v = int(t[2:], 16) if t.startswith(('#x', '0x')) else int(t)
    except ValueError:
        return '?'
    return ' '.join('%s=%s' % (letter, PHYS.get(v >> (4 * i) & 0xF, 'type %d' % (v >> (4 * i) & 0xF)))
                    for i, letter in enumerate('ABCD'))


def read(path):
    data = open(path, 'rb').read()
    if data[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return data.decode('utf-16', 'replace')
    return data.decode('utf-8-sig', 'replace')


def boxes(text):
    """Yield one dict per <Box>, in file order."""
    stack = []
    for m in TOKEN.finditer(text):
        if m.group(0).startswith('<Box'):
            box = {'depth': len(stack) + 1, 'box': dict(ATTR.findall(m.group(1))),
                   'name': None, 'ecat': None}
            yield box
            if not m.group(2):
                stack.append(box)
        elif m.group(0) == '</Box>':
            if stack:
                stack.pop()
        elif stack and m.group(3) is not None:
            if stack[-1]['name'] is None:
                stack[-1]['name'] = m.group(3)
        elif stack and stack[-1]['ecat'] is None:
            stack[-1]['ecat'] = ATTR.findall(m.group(4))


def main(folder):
    found = 0
    for root, _dirs, files in sorted(os.walk(folder)):
        for fn in sorted(files):
            if not fn.lower().endswith(('.tsproj', '.xti')):
                continue
            for box in list(boxes(read(os.path.join(root, fn)))):
                found += 1
                ecat = box['ecat'] or []
                shown = ['%s="%s"' % (k, v) + (' (%s)' % port_phys(v) if k == 'PortPhys' else '')
                         for k, v in ecat if SHOWN.search(k)]
                other = [k for k, _v in ecat if not SHOWN.search(k)]
                print('%s | depth %d | Box Id=%s%s%s | %s' % (
                    fn, box['depth'], box['box'].get('Id', '?'),
                    ' File="%s"' % box['box']['File'] if 'File' in box['box'] else '',
                    ' Disabled="%s"' % box['box']['Disabled'] if 'Disabled' in box['box'] else '',
                    box['name'] if box['name'] is not None else '(no name here)'))
                print('    port attributes: %s' % (' '.join(shown) or 'none'))
                print('    other EtherCAT attributes (names only): %s'
                      % (', '.join(other) or ('none' if box['ecat'] is not None else 'no <EtherCAT> element')))
    if not found:
        print('No <Box> element found below %s. Search the project files for "PortABoxInfo" '
              'by hand and record what you find.' % folder)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
