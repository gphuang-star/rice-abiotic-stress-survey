#!/usr/bin/env python
"""Generate per-pot review plans; copy only an explicitly reviewed frozen plan."""
import argparse
import json
import os
import re
from collections import defaultdict
from pathlib import Path

from label_identity import load_mapping, parse_labels, normalize_label
from rename_plan import PLAN_FIELDS, apply_plan, check_roots, component, new_id, sha256, write_csv, write_json

IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.bmp', '.tif', '.tiff'}
PHASE_NAMES = {
    'pre': ['处理前', '处理之前', 'before', 'pre'],
    'post': ['处理后', '处理之后', 'after', 'post'],
    'recovery': ['缓苗后', '缓苗', '恢复后', 'recovery', 'recover', 'regrow'],
}
VIEW_NAMES = {
    'front': ['正面', '正视', '正拍', 'front', 'frontview'],
    'top': ['俯拍', '俯视', '顶视', '顶拍', 'top', 'topview', 'overhead'],
}

def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input-root')
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--batch-id', default='')
    parser.add_argument('--stress-type', choices=['drought', 'cold', 'flood'], default='cold')
    parser.add_argument('--handwritten-map', default='')
    parser.add_argument('--aliases', default=str(Path(__file__).resolve().parents[1] / 'assets' / 'label-aliases.csv'))
    parser.add_argument('--autoric-root', default=os.environ.get('RICE_AUTO_RICE_ROOT', ''),
        help='Legacy bundle root with models under resources/inference.')
    parser.add_argument('--model-root', default=os.environ.get('RICE_OCR_MODEL_ROOT', ''),
        help='Directory containing the PaddleOCR inference model directories.')
    parser.add_argument('--min-score', type=float, default=0.25)
    parser.add_argument('--max-width', type=int, default=2400)
    parser.add_argument('--roi', default='', help='x,y,width,height in original image pixels')
    parser.add_argument('--view-angle', choices=['front', 'top'], default='',
        help='Explicit preview view; otherwise infer from folder/filename and verify in review.')
    parser.add_argument('--apply-plan', default='')
    parser.add_argument('--apply', action='store_true', help='Deprecated; requires --apply-plan.')
    parser.add_argument('--mode', choices=['copy', 'move'], default='copy')
    parser.add_argument('--naming-template', default='{batch_id}_{stress_type}_{plot_id}_{phase}_{view_angle}_{sequence:04d}{ext}')
    args = parser.parse_args()
    if args.apply and not args.apply_plan:
        parser.error('--apply alone is disabled. Review the CSV and use --apply-plan <reviewed.csv>.')
    if not args.apply_plan and not args.input_root:
        parser.error('--input-root is required when generating a preview.')
    if not 0 <= args.min_score <= 1 or args.max_width < 0:
        parser.error('min-score must be 0..1; max-width must be nonnegative.')
    return args

def collect_images(root):
    return sorted(p for p in root.rglob('*') if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS)

def infer_phase(path, input_root):
    candidates = [input_root.name] + list(path.relative_to(input_root).parts[:-1]) + [path.stem]
    for part in reversed(candidates):
        low, matches = part.lower(), set()
        for phase, names in PHASE_NAMES.items():
            for name in names:
                if (re.search(r'(?<![a-z])' + re.escape(name) + r'(?![a-z])', low) if name.isascii() else name in low):
                    matches.add(phase)
        if len(matches) == 1:
            return next(iter(matches))
        if len(matches) > 1:
            return ''
    return ''

def infer_batch(path, input_root):
    for part in reversed([input_root.name] + list(path.relative_to(input_root).parts[:-1])):
        match = re.search(r'(?i)\b(B\d+|batch[_-]?\d+)\b', part)
        if match:
            return match.group(1).replace('-', '_').upper()
    return ''


def infer_view(path, input_root):
    """Metadata-only candidate, never infer angle from plant appearance."""
    candidates = [input_root.name] + list(path.relative_to(input_root).parts[:-1]) + [path.stem]
    matches = set()
    for part in candidates:
        low = part.lower()
        for angle, names in VIEW_NAMES.items():
            for name in names:
                if (re.search(r'(?<![a-z])' + re.escape(name) + r'(?![a-z])', low) if name.isascii() else name in low):
                    matches.add(angle)
    if len(matches) == 1:
        return next(iter(matches)), ''
    if len(matches) > 1:
        return 'unknown', 'ambiguous_view_angle; set front or top manually'
    return 'front', 'view_angle_defaulted_front; verify camera angle manually'

def load_legacy_mapping(path):
    import csv
    rows, seen = [], set()
    with Path(path).open(encoding='utf-8-sig', newline='') as handle:
        for row in csv.DictReader(handle):
            for alias in (row.get('aliases') or '').split('|'):
                if alias.strip() and row.get('plot_id'):
                    code = normalize_label(alias.strip())
                    if code in seen:
                        continue
                    seen.add(code)
                    rows.append({'handwritten_code': alias.strip(), 'plot_id': row['plot_id'],
                        'treatment_name': row.get('treatment_name') or row['plot_id'],
                        'is_ck': '1' if row['plot_id'].upper() == 'CK' else '0'})
    return rows

def build_ocr(args):
    os.environ.setdefault('KMP_DUPLICATE_LIB_OK', 'TRUE')
    model_root = getattr(args, 'model_root', '')
    if model_root:
        root = Path(model_root)
    elif args.autoric_root:
        root = Path(args.autoric_root) / 'resources' / 'inference'
    else:
        raise ValueError('OCR models not configured. Pass --model-root or --autoric-root.')
    names = ['ch_PP-OCRv3_det_infer', 'ch_PP-OCRv3_rec_infer', 'ch_ppocr_mobile_v2.0_cls_infer']
    for name in names:
        if not (root / name).is_dir():
            raise FileNotFoundError('OCR model directory not found: ' + str(root / name))
    from paddleocr import PaddleOCR
    return PaddleOCR(use_angle_cls=False, lang='ch', det_model_dir=str(root / names[0]),
        rec_model_dir=str(root / names[1]), cls_model_dir=str(root / names[2]), use_gpu=False, show_log=False)

def recognize(image_path, args, ocr):
    from PIL import Image
    import numpy as np
    with Image.open(str(image_path)) as raw:
        width, height = raw.size
        image = raw.convert('RGB')
    x = y = 0
    if args.roi:
        x, y, rw, rh = [int(v.strip()) for v in args.roi.split(',')]
        if min(x, y) < 0 or min(rw, rh) <= 0 or x + rw > width or y + rh > height:
            raise ValueError('ROI must lie inside original image pixels.')
        image = image.crop((x, y, x + rw, y + rh))
    before_w, before_h = image.size
    if args.max_width and before_w > args.max_width:
        image = image.resize((args.max_width, max(1, round(before_h * args.max_width / before_w))), Image.LANCZOS)
    sx, sy = before_w / image.width, before_h / image.height
    texts = []
    for page in ocr.ocr(np.asarray(image), cls=False) or []:
        for box, (text, score) in page or []:
            texts.append({'text': str(text).strip(), 'score': float(score),
                'box': [[int(round(px * sx + x)), int(round(py * sy + y))] for px, py in box]})
    return width, height, texts

def preview(args, ocr=None):
    input_root, output_root = Path(args.input_root).resolve(), Path(args.output_dir).resolve()
    if not input_root.is_dir():
        raise ValueError('Input root must be an existing directory.')
    check_roots(input_root, output_root)
    mapping = load_mapping(Path(args.handwritten_map)) if args.handwritten_map else load_legacy_mapping(args.aliases)
    images = collect_images(input_root)
    if not images:
        raise ValueError('No supported images found.')
    plan_id = new_id()
    run_dir = output_root / 'runs' / plan_id
    run_dir.mkdir(parents=True, exist_ok=False)
    snapshot = {'plan_id': plan_id, 'input_root': str(input_root), 'sources': [], 'mapping': mapping,
        'stress_type': args.stress_type, 'mapping_source': args.handwritten_map or args.aliases}
    raw_records, rows, seq = [], [], defaultdict(int)
    runtime_error = ''
    if ocr is None:
        try:
            ocr = build_ocr(args)
        except Exception as exc:
            runtime_error = str(exc)
    for image_index, image_path in enumerate(images, 1):
        phase = infer_phase(image_path, input_root)
        angle, angle_reason = infer_view(image_path, input_root)
        if getattr(args, 'view_angle', ''):
            angle, angle_reason = args.view_angle, ''
        batch = args.batch_id.strip() or infer_batch(image_path, input_root)
        record = {'source_path': str(image_path), 'texts': [], 'status': 'candidate', 'reason': '',
            'view_angle_candidate': angle, 'view_angle_reason': angle_reason}
        digest, width, height = '', 0, 0
        try:
            digest = sha256(image_path)
            from PIL import Image
            with Image.open(str(image_path)) as image:
                width, height = image.size
            if runtime_error:
                raise RuntimeError(runtime_error)
            width, height, texts = recognize(image_path, args, ocr)
            record['texts'] = texts
            candidates = parse_labels(texts, mapping, batch)
            if not candidates:
                candidates = [{}]
                record.update(status='unrecognized_label', reason='No complete label; fill identity and crop manually.')
        except Exception as exc:
            candidates = [{}]
            record.update(status='read_or_ocr_error', reason=str(exc))
        snapshot['sources'].append({'source_path': str(image_path), 'source_sha256': digest, 'width': width, 'height': height})
        plots = sorted({c.get('plot_id', '') for c in candidates if c.get('plot_id')})
        plot = plots[0] if len(plots) == 1 else 'GROUP'
        key = batch, args.stress_type, plot, phase
        seq[key] += 1
        new_name = args.naming_template.format(batch_id=component(batch), stress_type=args.stress_type,
            plot_id=component(plot), treatment_name=component(candidates[0].get('treatment_name', '')),
            phase=component(phase), view_angle=angle, sequence=seq[key], ext=image_path.suffix.lower())
        if Path(new_name).name != new_name or not new_name.strip(' .'):
            raise ValueError('Naming template must generate a filename, not a path.')
        target = output_root / 'renamed' / (phase or 'unknown_phase') / new_name
        for candidate_index, candidate in enumerate(candidates, 1):
            row = dict.fromkeys(PLAN_FIELDS, '')
            row.update(candidate)
            row.update({'plan_id': plan_id, 'row_id': '%04d_%d' % (image_index, candidate_index),
                'input_root': str(input_root), 'source_path': str(image_path), 'source_sha256': digest,
                'source_width': width, 'source_height': height, 'batch_id': batch,
                'stress_type': args.stress_type, 'phase': phase, 'view_angle': angle, 'approval_status': 'pending',
                'new_name': new_name, 'target_path': str(target), 'crop_x': '0', 'crop_y': '0'})
            row['label_box'] = json.dumps(candidate.get('label_box', []), ensure_ascii=False)
            row['identity_status'] = candidate.get('identity_status', record['status'])
            reasons = [candidate.get('identity_reason', ''), record['reason'], angle_reason]
            if not phase:
                reasons.append('unknown_phase')
            if not batch:
                reasons.append('missing_batch_id')
            score = candidate.get('label_score')
            if not isinstance(score, (int, float)) or score < args.min_score:
                reasons.append('low_or_missing_label_score')
            row['identity_reason'] = '; '.join(r for r in reasons if r)
            if row['identity_reason'] and row['identity_status'] == 'candidate':
                row['identity_status'] = 'needs_review'
            rows.append(row)
        raw_records.append(record)
        write_json(run_dir / 'input_snapshot.json', snapshot)
    write_json(run_dir / 'label_ocr_results.json', raw_records)
    write_csv(run_dir / 'rename_preview.csv', rows, PLAN_FIELDS)
    write_csv(run_dir / 'rename_review.csv', rows, PLAN_FIELDS)
    latest = output_root / 'rename_preview.csv'
    if not latest.exists():
        write_csv(latest, rows, PLAN_FIELDS)
    summary = {'plan_id': plan_id, 'apply': False, 'image_count': len(images), 'row_count': len(rows),
        'approved_count': 0, 'review_count': len(rows), 'preview_csv': str(run_dir / 'rename_preview.csv'),
        'latest_editable_preview': str(latest),
        'ocr_error_images': sum(r['status'] == 'read_or_ocr_error' for r in raw_records),
        'note': 'All candidates require operator approval; scores are not accuracy.'}
    write_json(run_dir / 'rename_summary.json', summary)
    write_json(output_root / 'rename_summary.json', summary)
    write_json(output_root / 'latest_preview.json', {'plan_id': plan_id, 'preview_csv': summary['preview_csv']})
    return 2, summary

def main():
    args = parse_args()
    try:
        code, summary = apply_plan(args.apply_plan, args.output_dir, args.mode) if args.apply_plan else preview(args)
        print(json.dumps(summary, ensure_ascii=True))
        return code
    except Exception as exc:
        print(json.dumps({'error': str(exc)}, ensure_ascii=True))
        return 2

if __name__ == '__main__':
    raise SystemExit(main())
