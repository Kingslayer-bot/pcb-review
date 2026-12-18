import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import layout

class LayoutTest(unittest.TestCase):
    def test_complete_plan(self):
        rows=list(layout.plan())
        self.assertEqual(len(rows),196)
        self.assertEqual(len({x[0] for x in rows}),196)
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'decisions.json'
            entries=[[r[0],'缺设计输入','test fixture'] for r in rows]
            f.write_text(json.dumps(entries))
            self.assertTrue(layout.finish(f))
            for bad in [entries[:-1], entries+[entries[0]], [[entries[0][0],'满足','']]+entries[1:]]:
                f.write_text(json.dumps(bad))
                with self.assertRaises(ValueError):
                    layout.finish(f)

    def test_native_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'board.kicad_pcb'
            f.write_text('''(kicad_pcb (layers (0 "F.Cu" signal) (31 "B.Cu" signal))
(net 1 "A") (net 2 "B")
(segment (start 0 0) (end 5 0) (width 0.1) (layer "F.Cu") (net 1))
(segment (start 0 0.3) (end 5 0.3) (width 0.2) (layer "F.Cu") (net 2)))''')
            self.assertEqual(len(layout.extract(f)['coverage']['width_missing']),2)
            cfg={'board':{'design_settings':{'rules':{'min_track_width':0.2,'min_clearance':0.1}}},
                 'net_settings':{'classes':[{'name':'Power','clearance':0.25}],
                                 'netclass_patterns':[{'pattern':'A','netclass':'Power'}]}}
            f.with_suffix('.kicad_pro').write_text(json.dumps(cfg))
            facts=layout.extract(f)
            self.assertEqual(len(facts['trace_width_below_default']),1)
            self.assertEqual(len(facts['trace_gap_below_default']),1)
            self.assertAlmostEqual(facts['trace_gap_below_default'][0][-2],0.15)
