"""Tests for scripts/ecdiag.py. Standard library only: python -m unittest discover -s tests"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'scripts'))
import ecdiag  # noqa: E402


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = ecdiag.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class CsvCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def csv(self, text, name='c.csv'):
        path = os.path.join(self.dir.name, name)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        return path

    def localise(self, text, baseline=None):
        now = ecdiag.read_counters(self.csv(text))
        before = ecdiag.read_counters(self.csv(baseline, 'b.csv')) if baseline else None
        return ecdiag.localise(now, before)


class AlStatusCode(unittest.TestCase):
    def test_known_code(self):
        d = ecdiag.decode_al(0x001B)
        self.assertTrue(d['known'])
        self.assertIn('watchdog', d['meaning'].lower())
        self.assertIn('never set it to 0', d['check'])

    def test_unknown_code_does_not_borrow_a_neighbour(self):
        # 0x0038 sits right after the DC cycle-time codes and is in none of the lists.
        d = ecdiag.decode_al(0x0038)
        self.assertFalse(d['known'])
        self.assertEqual(d['meaning'], 'Not in the table')
        self.assertNotIn('cycle', d['check'].lower())

    def test_vendor_range(self):
        d = ecdiag.decode_al(0x8003)
        self.assertFalse(d['known'])
        self.assertIn('Vendor-specific', d['meaning'])

    def test_single_source_code_is_flagged(self):
        self.assertIn('caution', ecdiag.decode_al(0x0070))
        self.assertNotIn('caution', ecdiag.decode_al(0x0024))

    def test_table_matches_the_three_lists(self):
        # Sizes of the three lists the table was checked against (ATTRIBUTIONS.md).
        # ethercrab also has 0x0005 'reserved', which is not an error and is left out.
        count = lambda c: sum(1 for row in ecdiag.AL_CODES.values() if c in row[4])
        self.assertEqual(count('B'), 52)
        self.assertEqual(count('S'), 63)
        self.assertEqual(count('E'), 52)
        for code, row in ecdiag.AL_CODES.items():
            self.assertLess(code, 0x8000)
            self.assertIn(row[2], ecdiag._KIND)
            self.assertTrue(row[4] and set(row[4]) <= set('BSE'))

    def test_mapping_codes_hand_off_to_esi(self):
        for code in (0x001D, 0x001E, 0x0024, 0x0025):
            self.assertIn('ethercat-esi', ecdiag.decode_al(code)['check'])

    def test_out_of_range(self):
        with self.assertRaises(ValueError):
            ecdiag.decode_al(0x10000)


class AlStatus(unittest.TestCase):
    def test_states(self):
        for value, name in ((1, 'INIT'), (2, 'PREOP'), (3, 'BOOT'), (4, 'SAFEOP'), (8, 'OP')):
            d = ecdiag.decode_state(value)
            self.assertEqual(d['state'], name)
            self.assertFalse(d['error'])

    def test_error_bit(self):
        d = ecdiag.decode_state(0x14)
        self.assertEqual((d['state'], d['error']), ('SAFEOP', True))
        self.assertEqual(ecdiag.decode_state(0x12)['state'], 'PREOP')

    def test_warning_and_identification_bits(self):
        d = ecdiag.decode_state(0x68)
        self.assertEqual(d['state'], 'OP')
        self.assertTrue(d['warning'] and d['device_identification_loaded'])
        self.assertFalse(d['error'])

    def test_invalid_state(self):
        d = ecdiag.decode_state(0x05)
        self.assertIsNone(d['state'])
        self.assertFalse(d['known'])

    def test_twincat_word_is_pointed_to_the_right_decoder(self):
        self.assertTrue(any('twincat state' in n for n in ecdiag.decode_state(0x0101)['notes']))


class DlStatus(unittest.TestCase):
    def test_two_port_slave_in_a_line(self):
        d = ecdiag.decode_dl(0x5A33)
        self.assertTrue(d['eeprom_loaded_pdi_operational'] and d['pdi_watchdog_ok'])
        links = [p['physical_link'] for p in d['ports']]
        self.assertEqual(links, [True, True, False, False])
        self.assertEqual([p['loop'] for p in d['ports']], ['open', 'open', 'closed', 'closed'])
        self.assertEqual([p['communication'] for p in d['ports']], [True, True, False, False])

    def test_last_slave(self):
        # 0x56 in the high byte: only port 0 has link and is open.
        d = ecdiag.decode_dl(0x5611)
        self.assertEqual([p['loop'] for p in d['ports']], ['open', 'closed', 'closed', 'closed'])
        self.assertEqual([p['physical_link'] for p in d['ports']], [True, False, False, False])


class SdoAbort(unittest.TestCase):
    def test_known(self):
        self.assertIn('does not exist', ecdiag.decode_sdo(0x06020000)['meaning'])
        self.assertIn('Subindex', ecdiag.decode_sdo(0x06090011)['meaning'])

    def test_unknown_points_at_the_ads_mixup(self):
        d = ecdiag.decode_sdo(0x00000705)
        self.assertFalse(d['known'])
        self.assertIn('ADS', d['check'])

    def test_block_mode_codes_are_flagged(self):
        self.assertIn('caution', ecdiag.decode_sdo(0x05040003))

    def test_all_codes_are_32_bit_class_codes(self):
        for code in ecdiag.SDO_ABORTS:
            self.assertIn(code >> 24, (0x05, 0x06, 0x08))


class Emergency(unittest.TestCase):
    def test_class_and_register(self):
        d = ecdiag.decode_emcy(0x8188, 0x11)
        self.assertEqual(d['meaning'], 'Class: communication (CiA 301)')
        self.assertEqual(d['flags'], ['generic error', 'communication error'])
        self.assertTrue(any('vendor' in n for n in d['notes']))
        self.assertIn('device specific', ecdiag.decode_emcy(0xFF00)['meaning'])
        self.assertIn('current, device output side', ecdiag.decode_emcy(0x2310)['meaning'])

    def test_undefined_range_is_unknown(self):
        for code in (0xA000, 0xE123, 0xF100):
            self.assertFalse(ecdiag.decode_emcy(code)['known'], hex(code))
        self.assertIn('reserved', ecdiag.decode_emcy(0x1000, 0x40)['flags'][0])

    def test_profile_sub_class_keeps_the_main_class(self):
        # CiA 402 puts its following error (0x8611) under monitoring.
        d = ecdiag.decode_emcy(0x8611)
        self.assertTrue(d['known'])
        self.assertIn('monitoring', d['meaning'])
        self.assertIn('0x86xx', d['meaning'])

    def test_register_zero_is_not_called_healthy(self):
        out = run('emcy', '0x8188', '0x00')[1]
        self.assertNotIn('Healthy', out)
        self.assertIn('communication', out)
        self.assertEqual(run('emcy', '16#FF00', '00')[0], 0)
        self.assertEqual(run('emcy', '0x0000', '0')[0], 0)
        self.assertEqual(run('emcy', '8_188')[0], 2)

    def test_command_line(self):
        self.assertEqual(run('emcy', '0x8188', '0x11')[0], 0)
        self.assertEqual(run('emcy', '0xA000')[0], 1)
        code, _, err = run('emcy', '8188', '11')       # as the TwinCAT logger writes it
        self.assertEqual(code, 2)
        self.assertIn('0x8188', err)
        self.assertEqual(run('emcy', '0x10000')[0], 2)
        self.assertEqual(run('emcy', '0x8188', '0x100')[0], 2)
        self.assertEqual(json.loads(run('emcy', '0x2310', '--json')[1])['hex'], '0x2310')


class TwinCat(unittest.TestCase):
    def test_healthy_slave(self):
        d = ecdiag.decode_tc_state(0x0008)
        self.assertTrue(d['healthy'])
        self.assertEqual(d['flags'], [])

    def test_init_not_present(self):
        d = ecdiag.decode_tc_state(0x0101)
        self.assertEqual(d['state'], 'INIT')
        self.assertEqual(len(d['flags']), 1)
        self.assertIn('not present', d['flags'][0])

    def test_missing_link_names_the_port(self):
        d = ecdiag.decode_tc_state(0x2408)   # OP, missing link, port B
        self.assertEqual(d['ports'], ['B'])
        self.assertIn('link missing', d['flags'][0])

    def test_vprs_and_error(self):
        d = ecdiag.decode_tc_state(0x0032)
        self.assertEqual(d['state'], 'PREOP')
        self.assertEqual(len(d['flags']), 2)

    def test_devstate(self):
        self.assertTrue(ecdiag.decode_tc_devstate(0)['healthy'])
        d = ecdiag.decode_tc_devstate(0x1400)
        self.assertEqual(len(d['flags']), 2)
        self.assertTrue(any('DC not in sync' in f for f in d['flags']))
        self.assertFalse(ecdiag.decode_tc_devstate(0x4000)['known'])


LINE = '''slave,A_rx,B_rx,A_fwd
1,0,0,0
2,0,0,0
3,37,0,0
4,0,0,35
5,0,0,34
'''


class Localise(CsvCase):
    def test_line_first_initial_error_wins(self):
        r = self.localise(LINE)
        self.assertEqual(r['verdict'], 'fault')
        self.assertEqual((r['fault']['slave'], r['fault']['letter']), ('3', 'A'))
        self.assertEqual(r['fault']['segment'], 'between slave 2 and slave 3 port A')
        self.assertEqual(r['also'], [])          # forwarded errors are not faults
        self.assertEqual(r['topology'], 'assumed')

    def test_highest_count_is_not_the_fault(self):
        r = self.localise('slave,A_crc\n1,0\n2,3\n3,200\n')
        self.assertEqual(r['fault']['slave'], '2')
        self.assertEqual([a['slave'] for a in r['also']], ['3'])

    def test_return_path_error_is_the_cable_behind_the_slave(self):
        # Slave 2 port B hears the frame coming back from slave 3.
        r = self.localise('slave,A_invalid,B_invalid\n1,0,0\n2,0,5\n3,0,0\n')
        self.assertEqual((r['fault']['slave'], r['fault']['letter']), ('2', 'B'))
        self.assertIn('slave 3 port A', r['fault']['segment'])

    def test_frame_order_is_a_d_b_c(self):
        # Slave 1 has a slave on each of D, B and C; all three cables are bad. The frame
        # reaches the one on D first, whatever order the file lists them in.
        r = self.localise(
            'slave,prev,prev_port,A_invalid\n'
            '1,master,,0\n'
            '2,1,C,7\n'
            '3,1,B,7\n'
            '4,1,D,7\n')
        self.assertEqual(r['topology'], 'given')
        self.assertEqual(r['fault']['slave'], '4')
        self.assertEqual([a['slave'] for a in r['also']], ['3', '2'])
        self.assertEqual(r['fault']['segment'], 'between slave 1 port D and slave 4 port A')

    def test_branch_is_walked_before_the_parents_next_port(self):
        # 1 - 2 on B, 2 has 3 behind it; 4 hangs off C of 1. Path: 1A 2A 3A 2B 1B 4A 1C.
        r = self.localise(
            'slave,prev,prev_port,A_invalid,B_invalid,C_invalid\n'
            '1,master,,0,0,2\n'
            '2,1,B,0,3,\n'
            '3,2,B,0,,\n'
            '4,1,C,0,,\n')
        self.assertEqual((r['fault']['slave'], r['fault']['letter']), ('2', 'B'))
        self.assertEqual([(a['slave'], a['letter']) for a in r['also']], [('1', 'C')])

    def test_both_ends_of_one_cable_are_one_finding(self):
        r = self.localise('slave,prev,prev_port,A_invalid,B_invalid\n'
                          '1,master,,0,4\n2,1,B,6,\n')
        self.assertEqual(r['fault']['slave'], '2')
        self.assertTrue(r['fault']['both_directions'])
        self.assertEqual(r['also'], [])

    def test_fault_between_master_and_first_slave(self):
        r = self.localise('slave,A_rx\n1,12\n2,0\n')
        self.assertIn("master's network port", r['fault']['segment'])

    def test_forwarded_only_is_not_located(self):
        r = self.localise('slave,A_invalid,A_fwd\n1,0,0\n2,0,9\n')
        self.assertEqual(r['verdict'], 'forwarded-only')
        self.assertIsNone(r['fault'])

    def test_clean(self):
        r = self.localise('slave,A_invalid,A_fwd\n1,0,0\n2,0,0\n')
        self.assertEqual(r['verdict'], 'clean')
        self.assertTrue(any('TwinCAT' in n for n in r['notes']))

    def test_lost_link_only(self):
        r = self.localise('slave,A_invalid,A_lost\n1,0,0\n2,0,3\n')
        self.assertEqual(r['verdict'], 'lost-link')
        self.assertEqual(r['lost_link'][0]['slave'], '2')

    def test_baseline_removes_old_counts(self):
        before = 'slave,A_invalid\n1,0\n2,40\n3,2\n'
        now = 'slave,A_invalid\n1,0\n2,40\n3,9\n'
        r = self.localise(now, before)
        self.assertEqual(r['fault']['slave'], '3')
        self.assertEqual(r['fault']['count'], 7)
        self.assertFalse(any('One reading' in n for n in r['notes']))

    def test_baseline_cleared_in_between(self):
        r = self.localise('slave,A_invalid\n1,3\n', 'slave,A_invalid\n1,50\n')
        self.assertEqual(r['fault']['count'], 3)
        self.assertTrue(any('cleared in between' in n for n in r['notes']))

    def test_saturation_is_reported(self):
        r = self.localise('slave,A_invalid\n1,255\n')
        self.assertTrue(any('at least 255' in n for n in r['notes']))

    def test_single_counter_hint(self):
        r = self.localise('slave,A_invalid,A_rx\n1,0,8\n')
        self.assertIn('hint', r['fault'])
        r = self.localise('slave,A_invalid,A_rx\n1,8,8\n')
        self.assertNotIn('hint', r['fault'])

    def test_semicolons_comments_names_and_number_ports(self):
        r = self.localise('# exported from a spreadsheet\n'
                          'Slave;Name;Prev;Prev_Port;0_invalid;1_invalid\n'
                          '1;Coupler;master;;0;0\n'
                          '2;Drive;1;1;0x05;\n')
        self.assertEqual(r['fault']['segment'],
                         'between slave 1 (Coupler) port B and slave 2 (Drive) port A')

    def test_bad_input(self):
        for text in ('name,A_rx\nx,1\n',                       # no slave column
                     'slave,A_rx\n1,0\n1,0\n',                 # duplicate
                     'slave,A_rx\n1,300\n',                    # not 8 bit
                     'slave,A_rx\n1,many\n',
                     'slave,A_errors\n1,0\n',                  # unknown column
                     'slave,prev,A_rx\n1,master,0\n2,9,0\n',   # prev not in the file
                     'slave,prev,A_rx\n1,master,0\n2,master,0\n',
                     'slave,prev,prev_port,A_rx\n1,master,,0\n2,1,A,0\n',
                     'slave,prev,prev_port,A_rx\n1,master,,0\n2,1,B,0\n3,1,B,0\n',
                     'slave,prev,A_rx\n1,master,0\n2,3,0\n3,2,0\n'):   # loop
            with self.assertRaises(ecdiag.InputError, msg=text):
                self.localise(text)


def bench(lost_d, np_behind, lost_u=0, np_d=None, extra=''):
    """Synthetic network: a line of terminals into a junction (slave 4) with a branch on
    D (slaves 5-6) and one on B (slaves 7-9). Slave 7 is the far end of the test cable."""
    np_d = np_behind if np_d is None else np_d
    rows = [
        '1,Term 1,master,,0,,1',
        '2,Term 2,1,B,0,,1',
        '3,Term 3,2,B,0,,1',
        '4,Junction,3,B,0,%d,1' % lost_u,
        '5,Drive 1,4,D,0,,1',
        '6,Drive 2,5,B,0,,1',
        '7,Drive 3,4,B,%d,,%d' % (lost_d, np_d),
        '8,Drive 4,7,B,0,,%d' % np_behind,
        '9,Drive 5,8,B,0,,%d' % np_behind,
    ]
    return 'slave,name,prev,prev_port,A_lost,B_lost,not_present\n' + '\n'.join(rows) + '\n' + extra


class LinkLoss(CsvCase):
    """A clean pull at the far end of one cable: no frame errors anywhere."""
    SEGMENT = 'between slave 4 (Junction) port B and slave 7 (Drive 3) port A'

    def test_not_present_names_the_connection(self):
        r = self.localise(bench(11, 6), bench(6, 1))
        self.assertEqual(r['verdict'], 'lost-link')
        self.assertEqual(len(r['dropouts']), 1)
        d = r['dropouts'][0]
        self.assertEqual((d['segment'], d['count'], d['behind']), (self.SEGMENT, 5, 2))
        self.assertTrue(d['certain'])

    def test_lost_link_on_one_side_only(self):
        # The junction does not count its own side; the far end does.
        r = self.localise(bench(11, 6), bench(6, 1))
        self.assertEqual([(a['slave'], a['letter'], a['counters']['lost'])
                          for a in r['lost_link']], [('7', 'A', 5)])
        self.assertEqual(r['lost_link'][0]['segment'], self.SEGMENT)

    def test_not_present_alone(self):
        r = self.localise(bench(0, 6).replace(',0,,', ',,,'), bench(0, 1).replace(',0,,', ',,,'))
        self.assertEqual(r['verdict'], 'dropout')
        self.assertEqual(r['dropouts'][0]['segment'], self.SEGMENT)

    def test_slave_alone_is_only_a_suspicion(self):
        # Drive 3 went missing, the slaves behind it did not: not a broken connection.
        r = self.localise(bench(6, 1, np_d=4), bench(6, 1))
        d = r['dropouts'][0]
        self.assertEqual(d['slave'], '7')
        self.assertFalse(d['certain'])
        self.assertIn('suspicion', d['reason'])

    def test_a_second_break_further_down(self):
        # Two more dropouts behind slave 8 than at slave 7: a fault of its own.
        now = bench(6, 3).replace('8,Drive 4,7,B,0,,3', '8,Drive 4,7,B,0,,5')
        now = now.replace('9,Drive 5,8,B,0,,3', '9,Drive 5,8,B,0,,5')
        r = self.localise(now, bench(6, 1))
        self.assertEqual([(d['slave'], d['count']) for d in r['dropouts']], [('7', 2), ('8', 2)])

    def test_not_present_needs_a_baseline(self):
        r = self.localise(bench(0, 1))
        self.assertEqual(r['dropouts'], [])
        self.assertTrue(any('--baseline' in n and 'not_present' in n for n in r['notes']))

    def test_count_missing_from_the_baseline_is_not_a_rise(self):
        before = bench(0, 1).replace(',0,,1\n', ',,,1\n')
        r = self.localise(bench(5, 1), before)
        self.assertEqual(r['lost_link'][0]['counters']['lost'], 5)
        self.assertTrue(any('Not read in the baseline' in n and 'slave 7' in n
                            for n in r['notes']))

    def test_crc_only_after_a_pull_asks_for_link_data(self):
        r = self.localise('slave,A_crc,B_crc\n1,0,0\n2,0,\n', 'slave,A_crc,B_crc\n1,0,0\n2,0,\n')
        self.assertEqual(r['verdict'], 'clean')
        self.assertTrue(any('leaves no frame error' in n for n in r['notes']))
        self.assertFalse(any('clears' in n for n in r['notes']))

    def test_text_report(self):
        code, out, _ = run('localise', self.csv(bench(11, 6)),
                           '--baseline', self.csv(bench(6, 1), 'b.csv'))
        self.assertEqual(code, 1)
        self.assertIn('Went missing together', out)
        self.assertIn('5 times, with the 2 slaves behind it', ' '.join(out.split()))
        out.encode('ascii')

    def test_bad_not_present(self):
        with self.assertRaises(ecdiag.InputError):
            self.localise('slave,not_present\n1,0/1\n')


# Synthetic, shaped like a production field test: a junction whose port D lost its link
# (slaves 3-4 gone), a drive line broken behind drive B (8-9 gone), and drive K with a
# link but no communication towards drive L.
PLANT = ('slave,name,prev,prev_port,not_present,tc_state\n'
         '1,Term 1,master,,1,0x0008\n'
         '2,Junction 1,1,B,1,0x8408\n'
         '3,Row 1,2,D,2,0x0101\n'
         '4,Row 2,3,B,2,0x0101\n'
         '5,Junction 2,2,B,1,0x0008\n'
         '6,Drive A,5,D,1,0x0061\n'
         '7,Drive B,6,B,1,0x2461\n'
         '8,Drive C,7,B,2,0x0101\n'
         '9,Drive D,8,B,2,0x0101\n'
         '10,Drive K,5,B,1,0x2208\n'
         '11,Drive L,10,B,1,0x0101\n')


def without_state(text):
    return '\n'.join(','.join(row.split(',')[:5]) for row in text.splitlines()) + '\n'


class TcState(CsvCase):
    def test_link_down_names_the_connection(self):
        r = self.localise(PLANT)
        self.assertEqual(r['verdict'], 'missing')
        got = [(m['slave'], m['missing'], m['cause']) for m in r['missing']]
        self.assertEqual(got, [('3', 2, 'link-down'), ('8', 2, 'link-down'),
                               ('11', 1, 'no-communication')])
        self.assertEqual(r['missing'][0]['segment'],
                         'between slave 2 (Junction 1) port D and slave 3 (Row 1) port A')
        self.assertIn('not take part in EtherCAT', ecdiag.TC_LINK_TEXT[ecdiag.TC_NO_COMM])
        self.assertEqual(r['links'], [])           # every link flag explains a group

    def test_not_in_op_is_listed(self):
        r = self.localise(PLANT)
        self.assertEqual([(a['slave'], a['state']) for a in r['not_op']],
                         [('6', 'INIT'), ('7', 'INIT')])
        self.assertTrue(any('identity mismatch' in f for f in r['not_op'][0]['flags']))

    def test_unexpected_link_on_the_last_slave(self):
        # Something is plugged into drive K's port B that the configuration lacks.
        r = self.localise('slave,name,tc_state\n1,Drive J,0x0008\n2,Drive K,0x2A08\n')
        self.assertEqual(r['verdict'], 'link')
        (a,) = r['links']
        self.assertEqual((a['slave'], a['port']), ('2', 'B'))
        self.assertIn('nothing configured there', a['segment'])
        self.assertTrue(any('does not know' in f for f in a['flags']))

    def test_unconfirmed_without_the_upstream_state(self):
        r = self.localise('slave,tc_state\n1,\n2,0x0101\n3,0x0101\n')
        self.assertEqual((r['missing'][0]['slave'], r['missing'][0]['cause']),
                         ('2', 'unconfirmed'))
        r = self.localise('slave,tc_state\n1,0x0101\n2,0x0101\n')
        self.assertEqual(r['missing'][0]['cause'], 'first')

    def test_only_not_op(self):
        r = self.localise('slave,tc_state\n1,0x0008\n2,0x0042\n')
        self.assertEqual(r['verdict'], 'not-op')
        self.assertEqual(r['not_op'][0]['state'], 'PREOP')
        self.assertEqual(self.localise('slave,tc_state\n1,8\n2,0x0008\n')['verdict'], 'clean')

    def test_link_that_stays_down_is_not_clean_without_state(self):
        # Two identical readings: no rise, yet slaves are gone. Must not say clean.
        text = without_state(PLANT)
        for r in (self.localise(text, text), self.localise(text)):
            self.assertEqual(r['verdict'], 'dropout')
            self.assertEqual([d['slave'] for d in r['since_start']], ['3', '8'])
        code, out, _ = run('localise', self.csv(text), '--baseline', self.csv(text, 'b.csv'))
        self.assertEqual(code, 1)
        self.assertNotIn('No errors found', out)
        self.assertIn('before the first reading', out)

    def test_still_missing_is_marked(self):
        self.assertTrue(all(d['still_missing'] for d in self.localise(PLANT)['since_start']))
        self.assertIsNone(self.localise(without_state(PLANT))['since_start'][0]['still_missing'])
        # Since-start top (slave 3) is not the missing-now top (slave 2): still per slave.
        r = self.localise('slave,not_present,tc_state\n1,1,0x2408\n2,1,0x0101\n'
                          '3,2,0x0101\n4,2,0x0101\n')
        self.assertEqual([(d['slave'], d['still_missing']) for d in r['since_start']],
                         [('3', True)])

    # --- inputs that are less tidy than PLANT -------------------------------------

    def test_blank_state_inside_a_group_is_not_a_second_break(self):
        r = self.localise('slave,tc_state\n1,0x2408\n2,0x0101\n3,\n4,0x0101\n')
        self.assertEqual([(m['slave'], m['missing']) for m in r['missing']], [('2', 2)])

    def test_two_ports_two_flags_is_ambiguous(self):
        # Junction with B and D flagged, link missing and no communication: which is which?
        text = ('slave,prev,prev_port,tc_state\n1,master,,0xA608\n2,1,B,0x0101\n'
                '3,1,D,0x0008\n')
        r = self.localise(text)
        self.assertEqual(r['missing'][0]['cause'], 'ambiguous')
        self.assertFalse(r['missing'][0]['certain'])
        self.assertEqual([a['port'] for a in r['links']], ['B, D'])

    def test_flag_on_another_port_is_unconfirmed(self):
        r = self.localise('slave,prev,prev_port,tc_state\n1,master,,0x8408\n2,1,B,0x0101\n')
        self.assertEqual(r['missing'][0]['cause'], 'unconfirmed')
        self.assertIn('at slave 1 port D (nothing configured there', r['links'][0]['segment'])

    def test_assumed_line_reports_the_flag_once(self):
        r = self.localise('slave,tc_state\n1,0x2408\n2,0x0101\n3,0x0101\n')
        (m,) = r['missing']
        self.assertEqual(m['cause'], 'link-down')
        self.assertIn('assumed, not checked', m['reason'])
        self.assertNotIn('that port', m['reason'])
        self.assertEqual(r['links'], [])
        r = self.localise('slave,tc_state\n1,0x2208\n2,0x0008\n')
        self.assertIn('prev_port not given', r['links'][0]['segment'])
        self.assertNotIn('nothing configured', r['links'][0]['segment'])

    def test_flag_without_a_port(self):
        r = self.localise('slave,prev,prev_port,tc_state\n1,master,,0x0408\n2,1,B,0x0101\n')
        self.assertIn('names no port', r['missing'][0]['reason'])
        self.assertNotIn('flags no link problem', r['missing'][0]['reason'])

    def test_present_slave_behind_a_break_is_a_doubt(self):
        r = self.localise('slave,prev,prev_port,tc_state\n1,master,,0x2408\n2,1,B,0x0101\n'
                          '3,2,B,0x0008\n')
        m = r['missing'][0]
        self.assertFalse(m['certain'])
        self.assertIn('slave 3', m['reason'])

    def test_missing_now_outranks_old_frame_errors(self):
        text = ('slave,A_crc,tc_state\n1,0,0x0008\n2,0,0x0008\n3,0,0x0008\n4,7,0x2408\n'
                '5,0,0x0101\n')
        r = self.localise(text)
        self.assertEqual(r['verdict'], 'missing')
        self.assertEqual(r['fault']['slave'], '4')        # still reported
        out = run('localise', self.csv(text))[1]
        self.assertLess(out.index('SLAVES MISSING NOW'), out.index('FAULT LOCATION'))

    def test_start_up_value_is_the_first_slaves(self):
        # A slave reading 0 (added later, or a typo) must not turn everyone into a dropout.
        r = self.localise('slave,not_present\n1,1\n2,1\n3,1\n4,0\n')
        self.assertEqual(r['since_start'], [])
        self.assertTrue(any('lower than the first slave' in n and 'slave 4' in n
                            for n in r['notes']))
        self.assertEqual([d['slave'] for d in
                          self.localise('slave,not_present\n1,0\n2,1\n3,1\n')['since_start']],
                         ['2'])

    def test_baseline_without_not_present(self):
        r = self.localise('slave,A_crc,not_present\n1,0,1\n2,0,1\n', 'slave,A_crc\n1,0\n2,0\n')
        self.assertEqual((r['verdict'], r['dropouts'], r['since_start']), ('clean', [], []))
        self.assertTrue(any('not in the baseline' in n for n in r['notes']))

    def test_values(self):
        self.assertEqual(ecdiag.read_counters(self.csv('slave,tc_state\n1,257\n2,16#0101\n'))
                         [1]['tc_state'], 0x0101)
        for bad in ('0101', '2A08', '0x10000', 'x'):
            with self.assertRaises(ecdiag.InputError, msg=bad):
                self.localise('slave,tc_state\n1,%s\n' % bad)

    def test_text_report(self):
        code, out, _ = run('localise', self.csv(PLANT))
        self.assertEqual(code, 1)
        self.assertIn('SLAVES MISSING NOW: between slave 2 (Junction 1) port D', out)
        self.assertIn('2 slaves missing, slave 3 and 1 behind it', ' '.join(out.split()))
        self.assertIn('1 slave missing, slave 11', ' '.join(out.split()))
        out.encode('ascii')

    def test_words_seen_live(self):
        cases = {0x2A08: ('OP', ['B'], ('no communication', 'expects none')),
                 0x2208: ('OP', ['B'], ('no communication',)),
                 0x8408: ('OP', ['D'], ('link missing',)),
                 0x2461: ('INIT', ['B'], ('identity', 'initialisation', 'link missing')),
                 0x0042: ('PREOP', [], ('initialisation',)),
                 0x2202: ('PREOP', ['B'], ('no communication',))}
        for word, (state, ports, words) in cases.items():
            d = ecdiag.decode_tc_state(word)
            self.assertEqual((d['state'], d['ports']), (state, ports), hex(word))
            for w in words:
                self.assertTrue(any(w in f for f in d['flags']), (hex(word), w))
        self.assertEqual(len(ecdiag.decode_tc_devstate(0x0300)['flags']), 2)


def box(bid, name, info, inner='', disabled=False, phys='#x33'):
    return ('<Box Id="%d"%s><Name>%s</Name><EtherCAT PortABoxInfo="%s" PortPhys="%s"/>%s</Box>'
            % (bid, ' Disabled="true"' if disabled else '', name, info, phys, inner))


# Synthetic: an EK1200 (not a slave) feeding a terminal and an EK1122 junction with a
# branch on D (two drives, one of them followed by a disabled box) and one on B.
BENCH_BOXES = box(10, 'Term 1 (EK1200-5000)', '#x00ffffff',
                  box(7, 'Term 2 (EL1008)', '#x0100000a')
                  + box(3, 'Junction 1 (EK1122)', '#x01000007', phys='#x1313'),
                  phys='#x31') \
    + box(20, 'Drive 1', '#x03000003', phys='#x11') \
    + box(21, 'Drive 2', '#x01000014', phys='#x11') \
    + box(22, 'Drive 9', '#x01000015', disabled=True) \
    + box(30, 'Drive 3', '#x01000003', phys='#x11') \
    + box(31, 'Drive 4', '#x0100001e', phys='#x11')


def device_xti(boxes=BENCH_BOXES, name='Device 1 (EtherCAT)'):
    return ('<?xml version="1.0"?>\n<TcSmItem><Device><Name>%s</Name>%s</Device></TcSmItem>'
            % (name, boxes))


class Topology(CsvCase):
    EXPECTED = [(1, 'Term 2 (EL1008)', 'master', ''), (2, 'Junction 1 (EK1122)', 1, 'B'),
                (3, 'Drive 1', 2, 'D'), (4, 'Drive 2', 3, 'B'), (5, 'Drive 3', 2, 'B'),
                (6, 'Drive 4', 5, 'B')]

    def project(self, files):
        """files: {relative path: (text, encoding)}; returns the project folder."""
        for rel, (text, enc) in files.items():
            path = os.path.join(self.dir.name, 'proj', rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            data = text.encode(enc)
            if enc == 'utf-16-le':
                data = b'\xff\xfe' + data
            with open(path, 'wb') as f:
                f.write(data)
        return os.path.join(self.dir.name, 'proj')

    def rows(self, t):
        return [(r['slave'], r['name'], r['prev'], r['prev_port']) for r in t['rows']]

    def test_bench_utf8_and_utf16(self):
        for enc in ('utf-8', 'utf-16-le'):
            text = device_xti()
            if enc != 'utf-8':
                text = text.replace('<?xml version="1.0"?>', '<?xml version="1.0" encoding="utf-16"?>')
            folder = self.project({'_Config/IO/Device 1 (EtherCAT).xti': (text, enc),
                                   'Bench.tsproj': ('<TcSmProject><Device File="Device 1 '
                                                    '(EtherCAT).xti"/></TcSmProject>', 'utf-8')})
            t = ecdiag.read_topology(folder)
            self.assertEqual(self.rows(t), self.EXPECTED, enc)
            self.assertEqual(t['disabled'], ['Drive 9'])
            self.assertEqual(t['not_slaves'], ['Term 1 (EK1200-5000)'])

    def test_output_feeds_localise(self):
        folder = self.project({'a.xti': (device_xti(), 'utf-8')})
        code, out, _ = run('twincat', 'topology', folder)
        self.assertEqual(code, 0)
        out.encode('ascii')
        self.assertIn('6 slaves, first Term 2 (EL1008), last Drive 4', out)
        lines = [ln for ln in out.splitlines() if not ln.startswith('#')]
        before = '\n'.join([lines[0] + ',A_lost'] + [ln + ',0' for ln in lines[1:]])
        after = before.replace('5,Drive 3,2,B,0', '5,Drive 3,2,B,4')
        r = self.localise(after, before)
        self.assertEqual(r['lost_link'][0]['segment'],
                         'between slave 2 (Junction 1 (EK1122)) port B and slave 5 '
                         '(Drive 3) port A')

    def test_box_named_as_not_a_slave(self):
        boxes = BENCH_BOXES.replace('Term 1 (EK1200-5000)', 'Supply')
        folder = self.project({'a.xti': (device_xti(boxes), 'utf-8')})
        # Not recognised, it counts as slave 1 and shifts every number: the header line
        # (7 slaves, first 'Supply') is what lets the user see that against the Online tab.
        out = run('twincat', 'topology', folder)[1]
        self.assertIn('7 slaves, first Supply', out)
        t = ecdiag.read_topology(folder, not_slaves=['Supply'])
        self.assertEqual(self.rows(t), self.EXPECTED)

    def test_two_devices_need_a_choice(self):
        folder = self.project({'a.xti': (device_xti(), 'utf-8'),
                               'b.xti': (device_xti(name='Device 2 (EtherCAT)'), 'utf-8')})
        with self.assertRaises(ecdiag.InputError) as cm:
            ecdiag.read_topology(folder)
        self.assertIn('--device', str(cm.exception))
        t = ecdiag.read_topology(folder, device='Device 2 (EtherCAT)')
        self.assertEqual(t['device'], 'Device 2 (EtherCAT)')

    def test_placeholder_name_is_the_file_name(self):
        # TwinCAT 4026 stores __FILENAME__ as the name of a device kept in its own .xti.
        folder = self.project({'_Config/IO/Device 1 (EtherCAT).xti':
                               (device_xti(name='__FILENAME__'), 'utf-8'),
                               '_Config/IO/Device 2 (EtherCAT).xti':
                               (device_xti(name=''), 'utf-8')})
        t = ecdiag.read_topology(folder, device='Device 1 (EtherCAT)')
        self.assertEqual(t['device'], 'Device 1 (EtherCAT)')
        out = run('twincat', 'topology', folder, '--device', 'Device 2 (EtherCAT)')[1]
        self.assertIn('topology of Device 2 (EtherCAT):', out)
        self.assertNotIn('__FILENAME__', out)

    def test_namespace_and_non_ascii_name(self):
        text = device_xti(BENCH_BOXES.replace('Drive 4', 'Antrieb ü')).replace(
            '<TcSmItem>', '<TcSmItem xmlns="urn:example">')
        folder = self.project({'a.xti': (text, 'utf-8')})
        code, out, _ = run('twincat', 'topology', folder)
        self.assertEqual(code, 0)
        self.assertIn('6,Antrieb ?,5,B', out)
        out.encode('ascii')

    def test_refuses_what_it_does_not_know(self):
        cases = {
            'unknown port': BENCH_BOXES.replace('#x03000003', '#x04000003'),
            'unknown upstream': BENCH_BOXES.replace('#x03000003', '#x03000063'),
            'cabled to a disabled box': BENCH_BOXES.replace('#x0100001e', '#x01000016'),
            'port A upstream': BENCH_BOXES.replace('#x03000003', '#x00000003'),
            'no PortABoxInfo': BENCH_BOXES.replace('PortABoxInfo="#x0100001e" ', ''),
            'separate file': BENCH_BOXES + '<Box Id="40" File="Box 40.xti"><Name>X</Name></Box>',
            'duplicate Id': BENCH_BOXES.replace('Box Id="31"', 'Box Id="30"'),
        }
        for what, boxes in cases.items():
            folder = self.project({'%s.xti' % what.replace(' ', '_'): (device_xti(boxes), 'utf-8')})
            with self.assertRaises(ecdiag.InputError, msg=what):
                ecdiag.read_topology(os.path.join(folder, '%s.xti' % what.replace(' ', '_')))
        self.assertEqual(run('twincat', 'topology', os.path.join(self.dir.name, 'none'))[0], 2)
        self.assertEqual(run('twincat', 'topology', self.dir.name)[0], 2)   # no device


class CommandLine(CsvCase):
    def test_exit_codes(self):
        self.assertEqual(run('al', '0x001B')[0], 0)
        self.assertEqual(run('al', '0x0038')[0], 1)
        self.assertEqual(run('al', 'zz')[0], 2)
        self.assertEqual(run('al')[0], 2)
        self.assertEqual(run()[0], 2)
        self.assertEqual(run('localise', self.csv(LINE))[0], 1)
        self.assertEqual(run('localise', self.csv('slave,A_rx\n1,0\n'))[0], 0)
        self.assertEqual(run('localise', os.path.join(self.dir.name, 'missing.csv'))[0], 2)

    def test_value_forms(self):
        for text in ('0x001B', '16#001B', '27', '1B', '0x00_1B'):
            self.assertIn('0x001B', run('al', text)[1], text)

    def test_json(self):
        code, out, _ = run('al', '0x0024', '--json')
        self.assertEqual(json.loads(out)['hex'], '0x0024')
        code, out, _ = run('localise', self.csv(LINE), '--json')
        self.assertEqual(json.loads(out)['fault']['slave'], '3')

    def test_text_report_names_the_segment(self):
        out = run('localize', self.csv(LINE))[1]
        self.assertIn('FAULT LOCATION: between slave 2 and slave 3 port A', out)

    def test_list_and_twincat(self):
        self.assertIn('0x001B', run('al', '--list')[1])
        self.assertIn('0x06020000', run('sdo', '--list')[1])
        self.assertIn('not present', run('twincat', 'state', '0x0101')[1])
        self.assertIn('SAFEOP', run('twincat', 'devstate', '0x0400')[1])

    def test_output_is_ascii(self):
        for argv in (('al', '--list'), ('sdo', '--list'), ('dl', '0x5A33'),
                     ('localise', self.csv(LINE))):
            run(*argv)[1].encode('ascii')
        for code in ecdiag.AL_CODES:
            run('al', hex(code))[1].encode('ascii')


if __name__ == '__main__':
    unittest.main()
