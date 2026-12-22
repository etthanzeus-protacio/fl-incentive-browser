"""Fictional catalog scan validation."""
import sys,unittest
from pathlib import Path
from io import BytesIO
from openpyxl import load_workbook
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'engine'))
from catalog import scan_unknown_materials,stage
from reference_bundle import extract_reference
REF=extract_reference(BytesIO((ROOT/'demo/DEMO_Reference.xlsx').read_bytes()))
def raw_with(code='HP.DEMO1.NEW',name='HP.Demo One',second_name=None):
    b=load_workbook(ROOT/'demo/DEMO_Raw.xlsx');s=b.active
    for r in (2,3):
        s.cell(r,3,code);s.cell(r,4,second_name if r==3 and second_name else name)
    s.cell(5,3,'SKIP.PREVIOUS');s.cell(6,3,'SKIP.NLU')
    o=BytesIO();b.save(o);return o.getvalue()
class Scan(unittest.TestCase):
    def test_exact_suggestion(self):
        r=scan_unknown_materials(REF,raw_with());self.assertEqual(r['total'],1);x=r['rows'][0]
        self.assertEqual(x['code'],'HP.DEMO1.NEW');self.assertEqual(x['count'],1);self.assertEqual(x['suggestion']['model'],'HP.Demo One');self.assertTrue(x['editable'])
    def test_no_guess_new_model(self):
        r=scan_unknown_materials(REF,raw_with(name='NEW UNKNOWN'))['rows'][0];self.assertIsNone(r['suggestion'])
    def test_known_no_exception(self):
        self.assertEqual(scan_unknown_materials(REF,(ROOT/'demo/DEMO_Raw.xlsx').read_bytes())['total'],0)
    def test_reviewed_addition_resolves(self):
        raw=raw_with()
        ref,stale,e=stage(REF,{'model':'HP.Demo One','type':'HP','series':'Number series','classification':'','code':'HP.DEMO1.NEW','reviewer':'Demo Reviewer','evidence':'Fictional catalog'}, {})
        self.assertEqual(scan_unknown_materials(ref,raw)['total'],0);self.assertEqual(stale,[])
    def test_missing_code_not_editable(self):
        r=scan_unknown_materials(REF,raw_with(code=''))['rows'][0];self.assertFalse(r['editable'])
if __name__=='__main__':unittest.main()
