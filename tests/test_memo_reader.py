"""Fictional parser regression tests: run python -m unittest discover -s tests."""
import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'engine'))
from memo import extract, table_headings
from local_engine import LocalEngine

HEAD='DATE ISSUED: NOVEMBER 28 2026\nFROM: CVIS FICTIONAL SALES\nCOVERAGE: DECEMBER 1–31, 2026\n'
ROSTER='Part 4: Participating Dealers\nDEALER NAME        DEALER NAME\nDEMO DEALER        FICTIONAL DEALER\n'
H='HP MODELS   BASE INCENTIVE RATE (PHP) PER UNIT\n'
ROW='Number Series   PHP 250 / UNIT\n'
MORE='C Series   P30\nNote Series   20\n'
END='PROGRAM MECHANICS\nFictional only.\n'
class MemoReader(unittest.TestCase):
    def result(self,pages):return extract(b'fictional',pages=pages)
    def test_existing_fixtures(self):
        for f in (Path(__file__).resolve().parents[1]/'demo').glob('*Memo.pdf'):
            with self.subTest(f=f.name):
                m=extract(f.read_bytes(),f.name);self.assertFalse(m['blockers'],m['blockers']);self.assertTrue(m['rules'])
    def test_variant_paginated(self):
        m=self.result([HEAD+H+ROW,H+MORE+END,ROSTER])
        self.assertFalse(m['blockers'],m['blockers']);self.assertEqual([r['page'] for r in m['rules']],[1,2,2]);self.assertEqual([r['rate'] for r in m['rules']],['250','30','20'])
        self.assertEqual(m['start'],'2026-12-01');self.assertEqual(m['end'],'2026-12-31')
        self.assertEqual(len(m['metadata_evidence']),2);self.assertEqual(m['dealer_allowlist'],['DEMO DEALER','FICTIONAL DEALER'])
    def test_missing_continuation_header(self):
        self.assertTrue(any('continuation' in b for b in self.result([HEAD+H+ROW,MORE+END,ROSTER])['blockers']))
    def test_conflicting_rates(self):
        self.assertTrue(any('Conflicting rates' in b for b in self.result([HEAD+H+ROW,H+'Number Series   300\n'+MORE+END])['blockers']))
    def test_conflicting_dates(self):
        self.assertTrue(any('Conflicting stated' in b for b in self.result([HEAD+H+ROW+MORE+END+'INCENTIVE PERIOD: NOVEMBER 2026'])['blockers']))
    def test_ambiguous_district(self):
        m=self.result([HEAD+'COPY: WVIS\n'+H+ROW+MORE+END]);self.assertIsNone(m['district']);self.assertTrue(m['blockers'])
    def test_unrecognized_mechanics(self):
        self.assertTrue(any('additional payout' in b for b in self.result([HEAD+H+ROW+MORE+END+'Minimum sales of 5 units applies'])['blockers']))
    def test_conditional_rate(self):
        self.assertTrue(any('conditional' in b for b in self.result([HEAD+H+'Number Series December 1 to December 10 250\n'+MORE+END])['blockers']))
    def test_scanned_page(self):
        self.assertTrue(any('no extractable text' in b for b in self.result([HEAD+H+ROW+MORE+END,''])['blockers']))
    def test_extra_scope(self):
        m=self.result([HEAD+H+ROW+MORE+END+'AIOT MODELS INCENTIVE RATE\nAIOT Model 10\nTERMS AND CONDITIONS'])
        self.assertTrue(m['blockers'])
    def test_nonrate_header(self):
        self.assertEqual(table_headings(['SMARTPHONE MODEL BONUS INCENTIVE\nNumber Series 250']),[])
    def test_malformed_rate(self):
        self.assertTrue(self.result([HEAD+H+'Number Series 1,00\n'+MORE+END])['blockers'])
    def test_unknown_model(self):
        self.assertTrue(any('Unmapped memo wording' in b for b in self.result([HEAD+H+'UNKNOWN MODEL 250\n'+MORE+END])['blockers']))
    def test_unsupported_district(self):
        self.assertTrue(any('not yet supported' in b for b in self.result([HEAD.replace('CVIS','MIN')+H+ROW+MORE+END])['blockers']))
if __name__=='__main__':unittest.main()
