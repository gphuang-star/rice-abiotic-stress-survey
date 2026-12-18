"""Reviewed copy plans, per-pot manifests and durable records (Python 3.8)."""
import csv
import hashlib
import io
import json
import os
import re
import shutil
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

PLAN_FIELDS = ['plan_id', 'row_id', 'input_root', 'source_path', 'source_sha256',
    'source_width', 'source_height', 'batch_id', 'stress_type', 'phase', 'view_angle',
    'handwritten_code', 'plot_id', 'treatment_name', 'is_ck', 'pot_code', 'pot_id',
    'crop_x', 'crop_y', 'crop_width', 'crop_height', 'label_text', 'label_score',
    'label_box', 'identity_status', 'identity_reason', 'approval_status', 'new_name', 'target_path']
RESULT_FIELDS = PLAN_FIELDS + ['execution_status', 'execution_reason']
MANIFEST_FIELDS = ['sample_id', 'stress_type', 'batch_id', 'plot_id', 'treatment_name', 'is_ck',
    'pot_id', 'timepoint', 'view_angle', 'replicate', 'stress_intensity', 'stress_duration', 'recovery_days',
    'analysis_engine', 'image_path', 'crop_x', 'crop_y', 'crop_width', 'crop_height',
    'exclude_bottom_percent', 'measurement_json']
SUCCESS = {'copied', 'already_applied'}
REQUIRED_PLAN_FIELDS = [field for field in PLAN_FIELDS if field != 'view_angle']


def normalized_view(row):
    """Old reviewed plans were front-only; a missing/blank view stays front."""
    return str(row.get('view_angle', '') or 'front').strip().lower() or 'front'


def sample_id(row):
    # Keep existing front artifact identities stable; top has its own namespace.
    base = row['pot_id'] + '_' + row['phase']
    angle = normalized_view(row)
    return base if angle == 'front' else base + '_' + angle

def new_id():
    return datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '_' + uuid.uuid4().hex[:8]

def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()

def component(value):
    value = re.sub(r'[<>:"/\\|?*\s]+', '_', str(value).strip())
    return value.strip(' .') or 'UNKNOWN'

def path_key(path):
    return str(Path(path).resolve()).casefold()

def within(path, root):
    path, root = Path(path).resolve(), Path(root).resolve()
    return path_key(path) == path_key(root) or any(path_key(p) == path_key(root) for p in path.parents)

def check_roots(input_root, output_root):
    if within(output_root, input_root):
        raise ValueError('Output directory must be outside input_root (not equal to it or a child).')

def write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    with temp.open('w', encoding='utf-8', newline='\n') as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(str(temp), str(path))

def write_csv(path, rows, fields):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.tmp')
    with temp.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(str(temp), str(path))

def read_csv(path, content=None):
    with io.StringIO((content if content is not None else Path(path).read_bytes()).decode('utf-8-sig'), newline='') as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames or not set(REQUIRED_PLAN_FIELDS).issubset(reader.fieldnames):
            raise ValueError('Plan is missing required columns; use a newly generated preview.')
        rows = [{k: (v or '').strip() for k, v in row.items() if k is not None} for row in reader]
        for row in rows:
            row['view_angle'] = normalized_view(row)
        return rows

def manifest_rows(results):
    rows = []
    for row in results:
        if row['execution_status'] not in SUCCESS:
            continue
        item = dict.fromkeys(MANIFEST_FIELDS, '')
        item.update({'sample_id': sample_id(row),
            'stress_type': row['stress_type'], 'batch_id': row['batch_id'],
            'plot_id': row['plot_id'], 'treatment_name': row['treatment_name'],
            'is_ck': row['is_ck'], 'pot_id': row['pot_id'], 'timepoint': row['phase'],
            'view_angle': normalized_view(row),
            'replicate': row['pot_code'], 'analysis_engine': 'builtin',
            'image_path': row['target_path'], 'exclude_bottom_percent': '0'})
        for key in ('crop_x', 'crop_y', 'crop_width', 'crop_height'):
            item[key] = row[key]
        rows.append(item)
    return rows

def coverage(rows):
    phases, all_phases, views, ck = defaultdict(set), defaultdict(set), defaultdict(set), defaultdict(bool)
    for row in rows:
        pot_key = row['batch_id'], row['pot_id']
        all_phases[pot_key].add(row['timepoint'])
        angle = normalized_view(row)
        views[pot_key + (row['timepoint'],)].add(angle)
        key = row['batch_id'], row['timepoint']
        ck[key] = ck[key] or (angle == 'front' and row['is_ck'] == '1')
        if angle == 'front':
            phases[pot_key].add(row['timepoint'])
    return {'missing_phases': [{'batch_id': b, 'pot_id': p, 'missing': sorted({'pre', 'post', 'recovery'} - phases[(b, p)])}
                for b, p in sorted(all_phases) if len(phases[(b, p)]) != 3],
            'missing_ck': [{'batch_id': b, 'timepoint': t} for (b, t), has in sorted(ck.items()) if not has],
            'missing_front_views': [{'batch_id': b, 'pot_id': p, 'timepoint': t}
                for (b, p, t), seen in sorted(views.items()) if 'front' not in seen],
            'view_counts': dict(Counter(normalized_view(row) for row in rows))}

def validate_rows(rows, snapshot, output_root):
    """Per-row preflight problems; operator approval is independent of OCR scores."""
    from PIL import Image
    errors = defaultdict(list)
    frozen = {path_key(s['source_path']): s for s in snapshot['sources']}
    seen_sources = set()
    seen_ids, pots, identities, groups, targets, plots, samples = (defaultdict(list) for _ in range(7))
    sizes = {}
    for i, row in enumerate(rows):
        row['view_angle'] = normalized_view(row)
        def fail(message):
            errors[i].append(message)
        if row['plan_id'] != snapshot['plan_id']:
            fail('plan_id does not match frozen snapshot')
        if not row['row_id']:
            fail('row_id is empty; added pot rows need a distinct row_id')
        seen_ids[row['row_id']].append(i)
        approval = row['approval_status'].lower()
        if approval not in ('pending', 'approved', 'excluded'):
            fail('approval_status must be pending, approved, or excluded')
        source = Path(row['source_path'])
        key = path_key(source)
        seen_sources.add(key)
        groups[key].append(i)
        frozen_source = frozen.get(key)
        if frozen_source is None:
            fail('source was not in frozen input list')
        elif row['source_sha256'] != frozen_source['source_sha256']:
            fail('source_sha256 differs from frozen input; regenerate preview for changed files')
        if path_key(row['input_root']) != path_key(snapshot['input_root']):
            fail('input_root differs from frozen input')
        if approval != 'approved':
            continue
        if not re.fullmatch(r'[0-9a-f]{64}', row['source_sha256']):
            fail('valid source_sha256 required')
        for field in ('batch_id', 'handwritten_code', 'plot_id', 'treatment_name', 'pot_id'):
            if not row[field]:
                fail('missing ' + field)
        if row['stress_type'] not in ('drought', 'cold', 'flood'):
            fail('invalid stress_type')
        if row['phase'] not in ('pre', 'post', 'recovery'):
            fail('phase must be pre, post, or recovery')
        if row['view_angle'] not in ('front', 'top'):
            fail('view_angle must be front or top')
        if row['is_ck'] not in ('0', '1'):
            fail('is_ck must be 0 or 1')
        if not re.fullmatch(r'[LMR][1-9]?', row['pot_code']):
            fail('pot_code must be L/M/R with optional digit 1-9')
        expected = '_'.join(component(row[f]) for f in ('batch_id', 'plot_id', 'pot_code'))
        if row['pot_id'] != expected:
            fail('pot_id must be stable batch_id_plot_id_pot_code: ' + expected)
        target = Path(row['target_path'])
        if not target.is_absolute() or not within(target, output_root / 'renamed'):
            fail('target_path must be inside output_dir/renamed')
        if source.resolve() == target.resolve() or within(source, output_root):
            fail('source must not be in output directory')
        if row['new_name'] != target.name:
            fail('new_name must equal filename in target_path')
        if target.suffix.lower() != source.suffix.lower():
            fail('copy must keep original image extension')
        targets[path_key(target)].append(i)
        pots[(row['batch_id'].casefold(), row['pot_id'].casefold(), row['phase'], row['view_angle'])].append(i)
        identities[(row['batch_id'].casefold(), row['pot_id'].casefold())].append(i)
        plots[(row['batch_id'].casefold(), row['plot_id'].casefold())].append(i)
        samples[sample_id(row).casefold()].append(i)
        try:
            if key not in sizes:
                with Image.open(str(source)) as image:
                    sizes[key] = image.size
            width, height = sizes[key]
            if frozen_source and [width, height] != [frozen_source['width'], frozen_source['height']]:
                fail('source dimensions differ from frozen snapshot')
            x, y, w, h = [int(row[f]) for f in ('crop_x', 'crop_y', 'crop_width', 'crop_height')]
            if min(x, y) < 0 or min(w, h) <= 0 or x + w > width or y + h > height:
                fail('crop must be a positive rectangle within original image pixels')
        except Exception as exc:
            fail('invalid source image or crop: ' + str(exc))
    missing = set(frozen) - seen_sources
    if missing:
        raise ValueError('Plan omitted frozen inputs; retain their rows and set excluded instead: ' + ', '.join(sorted(missing)))
    for indices in seen_ids.values():
        if len(indices) > 1:
            for i in indices:
                errors[i].append('duplicate row_id')
    for indices in pots.values():
        if len(indices) > 1:
            for i in indices:
                errors[i].append('duplicate batch_id + pot_id + phase + view_angle; choose one photo per view')
    for indices in identities.values():
        if len({(rows[i]['plot_id'], rows[i]['treatment_name'], rows[i]['is_ck']) for i in indices}) > 1:
            for i in indices:
                errors[i].append('same pot changes treatment/name/CK across phases')
    for indices in plots.values():
        if len({(rows[i]['treatment_name'], rows[i]['is_ck']) for i in indices}) > 1:
            for i in indices:
                errors[i].append('one plot_id changes name/CK within batch')
    for indices in samples.values():
        if len(indices) > 1:
            for i in indices:
                errors[i].append('duplicate generated sample_id')
    for indices in targets.values():
        if len({path_key(rows[i]['source_path']) for i in indices}) > 1:
            for i in indices:
                errors[i].append('different source images share one target')
    for indices in groups.values():
        approved = [i for i in indices if rows[i]['approval_status'].lower() == 'approved']
        if len({path_key(rows[i]['target_path']) for i in approved}) > 1:
            for i in approved:
                errors[i].append('one source image must share one target across pot rows')
        if len({rows[i]['view_angle'] for i in approved}) > 1:
            for i in approved:
                errors[i].append('one source image must use one view_angle across pot rows')
        rectangles = [tuple(rows[i][f] for f in ('crop_x', 'crop_y', 'crop_width', 'crop_height')) for i in approved]
        if len(set(rectangles)) != len(rectangles):
            for i in approved:
                errors[i].append('different pots cannot share an identical crop')
    if len({r['stress_type'] for r in rows if r['approval_status'].lower() == 'approved'}) > 1:
        for i in range(len(rows)):
            errors[i].append('one execution must use one stress_type')
    return errors, groups

def copy_verified(source, target, expected_hash, run_id):
    """Publish a verified copy, atomically, without overwriting an existing target."""
    if target.exists():
        return ('already_applied', '') if sha256(target) == expected_hash else ('target_exists', 'Existing target differs; not overwritten.')
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name('.' + target.name + '.' + run_id + '.tmp')
    try:
        shutil.copy2(str(source), str(temp))
        if sha256(temp) != expected_hash:
            return 'source_changed', 'Content changed while copying; no target published.'
        try:
            if os.name == 'nt':
                # Same-directory rename on Windows fails if the target already exists.
                os.rename(temp, target)
            else:
                os.link(temp, target)
        except FileExistsError:
            return ('already_applied', '') if sha256(target) == expected_hash else ('target_exists', 'Target appeared during copy; not overwritten.')
        return 'copied', ''
    finally:
        if temp.exists():
            temp.unlink()

def apply_plan(plan_path, output_root, mode='copy'):
    if mode != 'copy':
        raise ValueError('Reviewed pilot supports copy only; move is disabled to preserve originals.')
    output_root, plan_path = Path(output_root).resolve(), Path(plan_path).resolve()
    reviewed_bytes = plan_path.read_bytes()
    rows = read_csv(plan_path, reviewed_bytes)
    if not rows:
        raise ValueError('Reviewed plan has no rows.')
    plan_ids = {r['plan_id'] for r in rows}
    if len(plan_ids) != 1 or not re.fullmatch(r'[A-Za-z0-9_]+', next(iter(plan_ids))):
        raise ValueError('Plan must have exactly one valid plan_id.')
    snapshot = json.loads((output_root / 'runs' / next(iter(plan_ids)) / 'input_snapshot.json').read_text(encoding='utf-8'))
    check_roots(snapshot['input_root'], output_root)
    run_id = new_id()
    run_dir = output_root / 'runs' / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    (run_dir / 'reviewed_plan.csv').write_bytes(reviewed_bytes)
    results = [dict(r, execution_status='not_processed', execution_reason='') for r in rows]
    summary = {'run_id': run_id, 'plan_id': snapshot['plan_id'], 'apply': True,
        'reviewed_plan_sha256': sha256(run_dir / 'reviewed_plan.csv'), 'mode': mode,
        'state': 'validating', 'image_count': len(snapshot['sources']), 'row_count': len(rows)}
    def persist():
        output_manifest = manifest_rows(results)
        summary.update({'status_counts': dict(Counter(r['execution_status'] for r in results)),
            'manifest_rows': len(output_manifest),
            'manifest_partial': any(r['execution_status'] not in SUCCESS | {'excluded'} for r in results),
            'manifest_csv': str(run_dir / 'manifest.csv'), 'coverage': coverage(output_manifest)})
        summary['manifest_has_required_front_views'] = bool(output_manifest) and not summary['coverage']['missing_front_views']
        image_statuses = defaultdict(list)
        for r in results:
            image_statuses[path_key(r['source_path'])].append(r['execution_status'])
        summary['image_status_counts'] = dict(Counter(
            'completed' if all(s in SUCCESS | {'excluded'} for s in ss) and any(s in SUCCESS for s in ss)
            else 'excluded' if all(s == 'excluded' for s in ss) else 'unresolved' for ss in image_statuses.values()))
        write_csv(run_dir / 'execution_results.csv', results, RESULT_FIELDS)
        write_csv(run_dir / 'rename_log.csv', results, RESULT_FIELDS)
        write_csv(run_dir / 'rename_review.csv', [r for r in results if r['execution_status'] not in SUCCESS | {'excluded'}], RESULT_FIELDS)
        write_csv(run_dir / 'manifest.csv', output_manifest, MANIFEST_FIELDS)
        write_json(run_dir / 'rename_summary.json', summary)
        for name in ('execution_results.csv', 'rename_log.csv', 'rename_review.csv', 'manifest.csv', 'rename_summary.json'):
            shutil.copyfile(str(run_dir / name), str(output_root / name))
    persist()
    try:
        errors, groups = validate_rows(rows, snapshot, output_root)
        summary['state'] = 'executing'
        for indices in groups.values():
            active = []
            for i in indices:
                approval = rows[i]['approval_status'].lower()
                if errors[i]:
                    results[i].update(execution_status='invalid_plan', execution_reason='; '.join(errors[i]))
                elif approval == 'excluded':
                    results[i].update(execution_status='excluded', execution_reason='Explicitly excluded by operator.')
                elif approval != 'approved':
                    results[i].update(execution_status='needs_review', execution_reason='Not approved by operator.')
                else:
                    active.append(i)
            if any(results[i]['execution_status'] in ('invalid_plan', 'needs_review') for i in indices):
                for i in active:
                    results[i].update(execution_status='needs_review', execution_reason='Another row for this source image is unresolved.')
                persist()
                continue
            if not active:
                persist()
                continue
            row = rows[active[0]]
            for i in active:
                results[i].update(execution_status='copy_started', execution_reason='')
            persist()
            try:
                source, target = Path(row['source_path']), Path(row['target_path'])
                if sha256(source) != row['source_sha256']:
                    status, reason = 'source_changed', 'Source differs from frozen preview; regenerate preview.'
                else:
                    status, reason = copy_verified(source, target, row['source_sha256'], run_id)
            except Exception as exc:
                status, reason = 'copy_error', str(exc)
            for i in active:
                results[i].update(execution_status=status, execution_reason=reason)
            persist()
        summary['state'] = 'complete'
    except Exception as exc:
        summary.update(state='failed', error=str(exc))
        for row in results:
            if row['execution_status'] == 'not_processed':
                row.update(execution_status='invalid_plan', execution_reason=str(exc))
    finally:
        if summary['state'] not in ('complete', 'failed'):
            summary['state'] = 'interrupted'
        persist()
    return (0 if summary['state'] == 'complete' and not summary['manifest_partial'] else 2), summary
