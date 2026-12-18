"""Behavioral copy-plan checks; uses synthetic image fixtures and OCR stub."""
import csv
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location('rename_cli', str(SCRIPTS / 'ocr-rename.py'))
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)
import rename_plan as rp

def csvrows(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))

class OCR:
    def ocr(self, image, cls=False):
        return [[[[[1, 1], [20, 1], [20, 10], [1, 10]], ('一-R', .85)]]]

class MultiViewRenameTest(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='rename_views_')))
        self.input=self.base/'photos'; self.output=self.base/'output'
        self.mapping=self.base/'mapping.csv'
        self.mapping.write_text('handwritten_code,plot_id,treatment_name,is_ck\n一,T01,Example,0\n',encoding='utf-8-sig')
        for i,phase in enumerate(['处理前','处理后','缓苗后']):
            for j,angle in enumerate(['正面','俯拍']):
                p=self.input/phase/angle/'sample.jpg';p.parent.mkdir(parents=True)
                Image.new('RGB',(80,100),(20+i*40,100+j*50,30)).save(p)
        self.args=SimpleNamespace(input_root=str(self.input),output_dir=str(self.output),handwritten_map=str(self.mapping),
            aliases='',batch_id='B01',stress_type='cold',min_score=.25,max_width=2400,roi='',view_angle='',
            naming_template='{batch_id}_{stress_type}_{plot_id}_{phase}_{view_angle}_{sequence:04d}{ext}')

    def preview(self):
        _,summary=cli.preview(self.args,OCR()); self.rows=csvrows(summary['preview_csv']);return summary

    def approve(self):
        for row in self.rows:
            row.update(approval_status='approved',crop_x='0',crop_y='0',crop_width='80',crop_height='100')

    def save(self,fields=None):
        p=self.output/'reviewed.csv';rp.write_csv(p,self.rows,fields or rp.PLAN_FIELDS);return p

    def test_two_views_one_pot_copy_and_idempotence(self):
        self.preview();self.approve()
        self.assertEqual({'front','top'},{r['view_angle'] for r in self.rows})
        before={r['source_path']:rp.sha256(r['source_path']) for r in self.rows}
        code,summary=rp.apply_plan(self.save(),self.output)
        self.assertEqual(0,code)
        manifest=csvrows(summary['manifest_csv'])
        self.assertEqual(6,len(manifest));self.assertEqual(6,len({r['sample_id'] for r in manifest}))
        self.assertEqual({'B01_T01_R'},{r['pot_id'] for r in manifest})
        self.assertEqual({'front':3,'top':3},summary['coverage']['view_counts'])
        self.assertTrue(summary['manifest_has_required_front_views'])
        self.assertFalse(summary['coverage']['missing_front_views'])
        self.assertTrue(all(r['sample_id'].endswith('_top') for r in manifest if r['view_angle']=='top'))
        self.assertTrue(all(r['sample_id']=='B01_T01_R_'+r['timepoint'] for r in manifest if r['view_angle']=='front'))
        second,again=rp.apply_plan(self.save(),self.output)
        self.assertEqual(0,second);self.assertEqual(6,again['status_counts']['already_applied'])
        self.assertEqual(6,len(list((self.output/'renamed').rglob('*.jpg'))))
        self.assertEqual(before,{p:rp.sha256(p) for p in before})

    def test_old_custom_template_and_namespace_remain_valid(self):
        del self.args.view_angle
        self.args.naming_template='{batch_id}_{plot_id}_{phase}_{sequence:04d}{ext}'
        self.preview();self.approve()
        self.assertEqual(6,len({r['target_path'] for r in self.rows}))
        self.assertEqual(0,rp.apply_plan(self.save(),self.output)[0])

    def test_legacy_missing_column_preserves_front_identity(self):
        self.preview();self.approve()
        for row in self.rows:
            if row['view_angle']=='top':row['approval_status']='excluded'
        plan=self.save([f for f in rp.PLAN_FIELDS if f!='view_angle'])
        self.assertEqual({'front'},{r['view_angle'] for r in rp.read_csv(plan)})
        code,summary=rp.apply_plan(plan,self.output)
        self.assertEqual(0,code)
        self.assertEqual({'front'},{r['view_angle'] for r in csvrows(summary['manifest_csv'])})
        self.assertEqual(3,summary['manifest_rows'])

    def test_same_view_duplicate_is_not_averaged(self):
        self.preview();self.approve()
        for row in self.rows:row['view_angle']='front'
        code,summary=rp.apply_plan(self.save(),self.output)
        self.assertEqual(2,code);self.assertEqual(0,summary['manifest_rows'])
        self.assertEqual(6,summary['status_counts']['invalid_plan'])
        self.assertTrue(all('duplicate' in r['execution_reason'] for r in csvrows(self.output/'execution_results.csv')))

    def test_invalid_angle_requires_correction(self):
        self.preview();self.approve()
        self.rows[0]['view_angle']='side'
        code,summary=rp.apply_plan(self.save(),self.output)
        self.assertEqual(2,code)
        self.assertTrue(any('view_angle must be' in r['execution_reason'] for r in csvrows(self.output/'execution_results.csv')))

    def test_top_only_copies_but_reports_missing_required_fronts(self):
        self.preview();self.approve()
        for row in self.rows:
            if row['view_angle']=='front':row['approval_status']='excluded'
        code,summary=rp.apply_plan(self.save(),self.output)
        self.assertEqual(0,code)
        self.assertEqual(3,summary['manifest_rows'])
        self.assertFalse(summary['manifest_has_required_front_views'])
        self.assertEqual(3,len(summary['coverage']['missing_front_views']))
        self.assertEqual(['post','pre','recovery'],summary['coverage']['missing_phases'][0]['missing'])

    def test_same_photo_cannot_claim_two_camera_angles(self):
        summary=self.preview();self.approve()
        original=self.rows[0]
        extra=dict(original,row_id='extra',view_angle='front' if original['view_angle']=='top' else 'top',crop_width='40')
        # Exclude another source for the same angle so only the source-angle conflict is targeted.
        for row in self.rows:
            if row['phase']==extra['phase'] and row['view_angle']==extra['view_angle']:row['approval_status']='excluded'
        self.rows.append(extra)
        code,_=rp.apply_plan(self.save(),self.output)
        self.assertEqual(2,code)
        self.assertTrue(any('one source image must use one view_angle' in r['execution_reason'] for r in csvrows(self.output/'execution_results.csv')))

    def test_angle_cannot_change_identity_metadata(self):
        self.preview();self.approve()
        self.rows[0]['treatment_name']='Wrong treatment'
        code,_=rp.apply_plan(self.save(),self.output)
        self.assertEqual(2,code)
        self.assertTrue(any('changes' in r['execution_reason'] for r in csvrows(self.output/'execution_results.csv')))

class ViewInferenceTest(unittest.TestCase):
    def infer(self,name):return cli.infer_view(Path('photos')/name,Path('photos'))
    def test_front_metadata(self):
        for name in ['处理前/正面/a.jpg','post/a_front_01.jpg','front/pre/a.jpg']:
            self.assertEqual('front',self.infer(name)[0])
    def test_top_metadata(self):
        for name in ['处理前/俯拍/a.jpg','顶视/a.jpg','post/a_top_01.jpg','recovery/a_overhead.jpg']:
            self.assertEqual(('top',''),self.infer(name))
    def test_conflicting_metadata_is_unknown(self):
        for name in ['正面/a_top.jpg','top/front.jpg']:
            self.assertEqual('unknown',self.infer(name)[0])
    def test_unmarked_legacy_defaults_front_with_review_note(self):
        for name in ['处理前/sample.jpg','post/stop.jpg']:
            angle,reason=self.infer(name);self.assertEqual('front',angle);self.assertIn('verify',reason)
    def test_explicit_override_for_preview(self):
        base=MultiViewRenameTest('test_invalid_angle_requires_correction')
        self.addCleanup(base.doCleanups)
        base.setUp()
        base.args.view_angle='top';base.preview()
        self.assertEqual({'top'},{row['view_angle'] for row in base.rows})

if __name__=='__main__':unittest.main(verbosity=2)
