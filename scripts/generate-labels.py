#!/usr/bin/env python
from __future__ import annotations

import argparse
from pathlib import Path

from label_sheet import DEFAULT_TREATMENTS, create_label_workbook, normalize_treatments, parse_treatment_file

def main() -> int:
    parser = argparse.ArgumentParser(description='Generate a printable A4 label workbook.')
    parser.add_argument('--output', required=True)
    parser.add_argument('--batch-id', default='B01')
    parser.add_argument('--stress-type', default='cold')
    parser.add_argument('--treatments-file')
    parser.add_argument('--treatments', help='Semicolon-separated entries: code,name;code,name')
    parser.add_argument('--pot-codes', default='L,M,R')
    parser.add_argument('--font-size', type=int, default=14)
    args = parser.parse_args()
    if args.treatments_file:
        treatments = parse_treatment_file(Path(args.treatments_file))
    elif args.treatments:
        items = []
        for chunk in args.treatments.split(';'):
            chunk = chunk.strip()
            if not chunk:
                continue
            parts = chunk.split(',', 1)
            items.append((parts[0].strip(), parts[1].strip() if len(parts) > 1 else parts[0].strip()))
        treatments = normalize_treatments(items)
    else:
        treatments = DEFAULT_TREATMENTS
    pots = [p.strip() for p in args.pot_codes.split(',') if p.strip()]
    output = create_label_workbook(Path(args.output), args.batch_id, args.stress_type, treatments, pots, args.font_size)
    print(output)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
