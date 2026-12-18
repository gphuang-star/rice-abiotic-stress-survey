"""Observable multiview invariants, using synthetic photos, not model accuracy."""
import copy
import csv
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'

def load(name, filename):
    spec=importlib.util.spec_from_file_location(name, SCRIPTS/filename)
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

validator=load('view_manifest', 'validate-manifest.py')

def write_csv(path, rows):
    fields=list(dict.fromkeys(k for r in rows for k in r))
    with Path(path).open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)

def read_csv(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))

class ManifestViews(unittest.TestCase):
    def setUp(self):
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='analysis_views_')))
        self.rows=[]
        for phase in ['pre','post','recovery']:
            self.rows.append(self.row(phase,'front'))
    def row(self,phase,view,pot='B01_CK_R', batch='B01', damage=0):
        sample=f'{pot}_{phase}_{view}'
        image=self.dir/(sample+'.png')
        im=Image.new('RGB',(100,120),'white')
        draw=ImageDraw.Draw(im)
        draw.rectangle((15,10,80,100),fill='#25833a')
        if damage:
            draw.rectangle((77,10,80,9+damage),fill='#b9a12d')
        im.save(image)
        return dict(sample_id=sample,stress_type='cold',batch_id=batch,plot_id='CK',treatment_name='CK',is_ck='1',pot_id=pot,timepoint=phase,view_angle=view,image_path=str(image),crop_x=0,crop_y=0,crop_width=100,crop_height=120)
    def validate(self,rows):
        path=self.dir/'manifest.csv';write_csv(path,rows);return validator.validate_manifest(path,'cold')
    def test_front_only_has_no_missing_top_penalty(self):
        report=self.validate(self.rows)
        self.assertTrue(report['valid'],report);self.assertEqual(report['warnings'],[])
        self.assertEqual(report['primary_sample_count'],3);self.assertEqual(report['supplementary_sample_count'],0)
        self.assertTrue(all(not r['has_top'] for r in report['view_coverage']))
    def test_front_plus_top_is_one_pot(self):
        report=self.validate(self.rows+[self.row('pre','top'),self.row('recovery','top')])
        self.assertTrue(report['valid'],report);self.assertEqual(report['coverage'][0]['pot_count'],1)
        self.assertEqual(report['primary_sample_count'],3);self.assertEqual(report['supplementary_sample_count'],2)
        self.assertEqual(report['warnings'],[])
    def test_legacy_missing_or_blank_is_front(self):
        rows=copy.deepcopy(self.rows);rows[0].pop('view_angle');rows[1]['view_angle']=''
        report=self.validate(rows);self.assertTrue(report['valid'],report)
        self.assertEqual(report['primary_sample_count'],3)
    def test_orphan_top_is_error(self):
        rows=[r for r in self.rows if r['timepoint']!='pre']+[self.row('pre','top')]
        report=self.validate(rows);self.assertFalse(report['valid'])
        self.assertIn('top_requires_front',[r['code'] for r in report['errors']])
    def test_invalid_angle_is_error(self):
        rows=copy.deepcopy(self.rows);rows[0]['view_angle']='side'
        self.assertIn('invalid_view_angle',[r['code'] for r in self.validate(rows)['errors']])
    def test_duplicate_same_angle_is_error(self):
        rows=copy.deepcopy(self.rows);extra=copy.deepcopy(rows[0]);extra['sample_id']+='retake';rows.append(extra)
        self.assertIn('duplicate_pot_timepoint',[r['code'] for r in self.validate(rows)['errors']])

class BatchViews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global pd
        import pandas as pd
        cls.batch=load('view_batch','batch-stress-analysis.py')
    def setUp(self):
        self.rows=[]
        for b in ['B01','B02']:
            for plot in ['CK','T01']:
                for pot in ['R','M']:
                    for phase,value in zip(['pre','post','recovery'],[.03,.25,.15] if plot=='CK' else [.02,.2,.08]):
                        self.rows.append(dict(stress_type='cold',batch_id=b,plot_id=plot,treatment_name=plot,is_ck=int(plot=='CK'),pot_id=f'{b}_{plot}_{pot}',timepoint=phase,green_ratio=1-value,senescent_ratio=value,primary_value=value,view_angle='front'))
    def top_rows(self):
        result=[]
        for r in self.rows[::2]:
            top=dict(r,view_angle='top',green_ratio=.01,senescent_ratio=.99,primary_value='')
            result.append(top)
        return result
    def test_extra_top_does_not_change_primary_n_or_rank(self):
        base=self.batch._normalize(pd.DataFrame(self.rows))
        dual=self.batch._normalize(pd.DataFrame(self.rows+self.top_rows()))
        base_metrics=self.batch._batch_treatment_metrics(base)
        dual_metrics=self.batch._batch_treatment_metrics(dual)
        self.assertEqual(base_metrics.to_dict('records'),dual_metrics.to_dict('records'))
        self.assertEqual(len(dual),24);self.assertEqual(dual_metrics.n_pots.tolist(),[2]*4)
        self.assertEqual(dual.attrs['view_audit']['supplementary_top_count'],12)
    def test_batch_orphan_top_rejected_before_filtering(self):
        rows=copy.deepcopy(self.rows);rows[0]['view_angle']='top'
        with self.assertRaisesRegex(ValueError,'requires front'):self.batch._normalize(pd.DataFrame(rows))
    def test_duplicate_same_angle_rejected(self):
        with self.assertRaisesRegex(ValueError,'Duplicate'):self.batch._normalize(pd.DataFrame(self.rows+[self.rows[0]]))
    def test_batch_invalid_angle_rejected(self):
        rows=copy.deepcopy(self.rows);rows[0]['view_angle']='side'
        with self.assertRaisesRegex(ValueError,'view_angle'):self.batch._normalize(pd.DataFrame(rows))
    def test_legacy_still_front(self):
        df=pd.DataFrame(self.rows).drop(columns=['view_angle']);result=self.batch._normalize(df)
        self.assertEqual(set(result.view_angle),{'front'})
    def test_full_batch_output_has_audited_exclusion(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory(prefix='batch_views_')))
        source = directory / 'input.csv'
        write_csv(source,self.rows+self.top_rows());code=self.batch.run(source,directory/'result')
        self.assertEqual(code,0)
        audit=json.loads((directory/'result/batch_view_audit.json').read_text())
        self.assertEqual(audit['primary_front_count'],24);self.assertEqual(audit['supplementary_top_count'],12)
        self.assertEqual(len(read_csv(directory/'result/batch_supplementary_views.csv')),12)

    def test_ck_direction_counts_only_valid_comparisons(self):
        rows = []
        comparisons = {
            'always_better': [-6.0, -3.0],
            'never_better': [4.0, 0.0],
            'mixed': [-5.0, 2.0],
            'unavailable': [float('nan'), float('nan')],
        }
        for rank, (plot, effects) in enumerate(comparisons.items(), 1):
            for batch, effect in zip(('B01', 'B02'), effects):
                rows.append(dict(plot_id=plot, treatment_name=plot, batch_id=batch,
                                 rank_primary=rank, recovery_primary=rank / 10,
                                 direction='lower_is_better', recovery_relative_ck_pct=effect))
        _, _, result = self.batch._cross_batch_summary(pd.DataFrame(rows))
        self.assertEqual(result.set_index('plot_id')['direction_consistent'].to_dict(), {
            'always_better': True, 'never_better': True, 'mixed': False, 'unavailable': False,
        })
        self.assertEqual(result.set_index('plot_id').loc['unavailable', 'batch_count'], 0)

    def test_flood_requires_survival_and_reports_loss_and_gain(self):
        source = pd.DataFrame(self.rows)
        source['stress_type'] = 'flood'
        with self.assertRaisesRegex(ValueError, 'survival_rate'):
            self.batch._normalize(source)
        source['survival_rate'] = source['timepoint'].map({'pre': 0.95, 'post': 0.65, 'recovery': 0.85})
        normalized = self.batch._normalize(source)
        treatment = self.batch._batch_treatment_metrics(normalized).iloc[0]
        pot = self.batch._pot_endpoints(normalized).iloc[0]
        for endpoint in (treatment, pot):
            self.assertAlmostEqual(endpoint['immediate_damage_pp'], 30.0)
            self.assertAlmostEqual(endpoint['recovery_gain_pp'], 20.0)
            self.assertAlmostEqual(endpoint['recovery_index'], 2 / 3)


@unittest.skipUnless(shutil.which('powershell.exe'), 'Windows PowerShell is required')
class SurveyViews(unittest.TestCase):
    setUp=ManifestViews.setUp
    row=ManifestViews.row
    def run_survey(self,rows,name,stress='cold',observations=None):
        for row in rows:row['stress_type']=stress
        source=self.dir/(name+'.csv');write_csv(source,rows)
        output=self.dir/name
        args=['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',str(SCRIPTS/'run-survey.ps1'),'-ManifestPath',str(source),'-StandardPath',str(SCRIPTS.parent/'assets/standards'/('cold-draft.json' if stress=='cold' else 'flood-draft.json')),'-OutputDir',str(output),'-ValidationPython',sys.executable,'-MaxWidth','320']
        if observations:
            obs=self.dir/'observations.csv';write_csv(obs,observations);args+=['-ObservationsCsv',str(obs)]
        result=subprocess.run(args,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=120)
        self.assertEqual(result.returncode,0,result.stdout+'\n'+result.stderr)
        return output,json.loads((output/'survey_result.json').read_text(encoding='utf-8-sig'))
    def test_primary_unchanged_with_extra_top(self):
        front=copy.deepcopy(self.rows);base,_=self.run_survey(front,'front')
        rows=copy.deepcopy(self.rows)+[self.row('recovery','top')]
        dual,result=self.run_survey(rows,'dual')
        clean=lambda records:[{k:v for k,v in r.items() if k not in ('metrics_json','mask_path')} for r in records]
        self.assertEqual(clean(read_csv(base/'sample_grades.csv')),clean(read_csv(dual/'sample_grades.csv')))
        self.assertEqual(result['sample_count'],3);self.assertEqual(result['supplementary_sample_count'],1)
        self.assertEqual(result['biological_pot_count'],1)
        extra=read_csv(dual/'supplementary_view_metrics.csv');self.assertEqual(len(extra),1)
        self.assertEqual(extra[0]['grade'],'');self.assertEqual(extra[0]['primary_value'],'')
    def test_flood_top_requires_no_duplicate_plant_counts(self):
        rows=copy.deepcopy(self.rows)+[self.row('pre','top')]
        obs=[dict(sample_id=r['sample_id'],plant_count_total=10,plant_count_alive=8,notes='front count only') for r in self.rows]
        output,result=self.run_survey(rows,'flood','flood',obs)
        self.assertEqual(result['primary_sample_count'],3);self.assertEqual(result['supplementary_sample_count'],1)
        self.assertEqual({r['survival_rate'] for r in read_csv(output/'sample_grades.csv')},{'0.8'})
        top=read_csv(output/'supplementary_view_metrics.csv')[0]
        self.assertEqual(top['grade'],'');self.assertEqual(top['primary_value'],'')
        self.assertNotIn('missing_observation',top['review_reason'])

    def test_summary_keeps_phase_and_batch_separate(self):
        rows = []
        for batch, damages in [('B01', [0, 90, 30]), ('B02', [0, 60, 15])]:
            for phase, damage in zip(('pre', 'post', 'recovery'), damages):
                rows.append(self.row(phase, 'front', f'{batch}_CK_R', batch=batch, damage=damage))
        rows.append(self.row('recovery', 'top', 'B01_CK_R', damage=90))

        output, _ = self.run_survey(rows, 'separate')
        summary = {
            (row['batch_id'], row['plot_id'], row['timepoint']): row
            for row in read_csv(output / 'plot_summary.csv')
        }
        samples = read_csv(output / 'sample_grades.csv')
        self.assertEqual(len(summary), 6)
        self.assertEqual(len(samples), 6)
        for sample in samples:
            key = sample['batch_id'], sample['plot_id'], sample['timepoint']
            self.assertEqual(summary[key]['sample_count'], '1')
            self.assertEqual(summary[key]['biological_pot_count'], '1')
            self.assertAlmostEqual(float(summary[key]['average_primary_value']), float(sample['primary_value']))
        self.assertGreater(float(summary[('B01', 'CK', 'post')]['average_primary_value']),
                           float(summary[('B02', 'CK', 'post')]['average_primary_value']))

if __name__=='__main__':unittest.main(verbosity=2)
