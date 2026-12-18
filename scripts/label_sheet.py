from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Iterable, List, Sequence, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.page import PageMargins
from openpyxl.worksheet.pagebreak import Break
from openpyxl.worksheet.properties import PageSetupProperties

DEFAULT_TREATMENTS = [('T01', '示例处理一'), ('T02', '示例处理二'), ('CK', '对照')]

HEADER_FILL = PatternFill('solid', fgColor='D9EAF7')
THIN = Side(style='thin', color='9DB5C5')
MEDIUM = Side(style='medium', color='668EA8')
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def sanitize_code(value: str, fallback: str) -> str:
    value = str(value or '').strip()
    value = re.sub(r'[^0-9A-Za-z_-]+', '', value)
    return value or fallback


def normalize_treatments(items: Iterable[Tuple[str, str]]) -> List[Tuple[str, str]]:
    result: List[Tuple[str, str]] = []
    for index, (code, name) in enumerate(items, 1):
        name = str(name or '').strip()
        code = sanitize_code(code, f'T{index:02d}')
        if not name:
            name = code
        result.append((code, name))
    if not result:
        raise ValueError('At least one treatment is required.')
    return result


def parse_treatment_file(path: Path) -> List[Tuple[str, str]]:
    rows: List[Tuple[str, str]] = []
    with path.open('r', encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames and {'treatment_name'} <= set(reader.fieldnames):
            for row in reader:
                rows.append((row.get('plot_id') or row.get('code') or '', row.get('treatment_name') or ''))
        else:
            handle.seek(0)
            for line in handle:
                text = line.strip()
                if not text:
                    continue
                parts = re.split(r'[,，;；\t=]', text, maxsplit=1)
                if len(parts) == 2:
                    rows.append((parts[0].strip(), parts[1].strip()))
                else:
                    rows.append(('', parts[0].strip()))
    return normalize_treatments(rows)


def create_label_workbook(output_path: Path, batch_id: str, stress_type: str, treatments: Sequence[Tuple[str, str]], pot_codes: Sequence[str] = ('L', 'M', 'R'), font_size: int = 14) -> Path:
    # batch_id and stress_type are kept for backward compatibility; labels use treatment code/name + pot code only.
    output_path = output_path.resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    treatments = normalize_treatments(treatments)
    pots = [sanitize_code(code, f'P{i+1}') for i, code in enumerate(list(pot_codes)[:3])]
    while len(pots) < 3:
        pots.append('')

    wb = Workbook()
    settings = wb.active
    settings.title = '设置'
    labels = wb.create_sheet('标签')
    try:
        wb.calculation.fullCalcOnLoad = True
    except Exception:
        pass

    settings.sheet_view.showGridLines = False
    settings.column_dimensions['A'].width = 16
    settings.column_dimensions['B'].width = 28
    settings.column_dimensions['C'].width = 28
    settings.column_dimensions['D'].width = 18
    settings['A1'] = '抗逆实验标签设置'
    settings['A1'].font = Font(name='微软雅黑', size=16, bold=True, color='17324D')
    settings.merge_cells('A1:D1')
    settings['A2'] = '修改本页内容后，切换到“标签”工作表直接打印。标签不包含批次ID，批次由照片文件夹确定。'
    settings['A2'].font = Font(name='微软雅黑', size=10, color='63788B')
    settings.merge_cells('A2:D2')
    settings.row_dimensions[1].height = 24
    settings['A3'] = '盆位1'; settings['B3'] = pots[0]
    settings['C3'] = '盆位2'; settings['D3'] = pots[1]
    settings['A4'] = '盆位3'; settings['B4'] = pots[2]
    settings['A5'] = '处理列表（处理代码建议使用短 ASCII 代码，如 T01、T02、CK）'
    settings['A5'].font = Font(name='微软雅黑', size=10, color='63788B')
    settings.merge_cells('A5:D5')
    settings['A6'] = '序号'; settings['B6'] = '处理代码'; settings['C6'] = '处理名称'
    for cell in ['A6','B6','C6']:
        settings[cell].font = Font(name='微软雅黑', size=11, bold=True)
        settings[cell].fill = HEADER_FILL
        settings[cell].border = BORDER
        settings[cell].alignment = Alignment(horizontal='center')
    for i, (code, name) in enumerate(treatments, 1):
        r = 6 + i
        settings.cell(r, 1, f'T{i:02d}')
        settings.cell(r, 2, code)
        settings.cell(r, 3, name)
        for c in range(1, 4):
            settings.cell(r, c).font = Font(name='微软雅黑', size=12)
            settings.cell(r, c).border = BORDER
            settings.cell(r, c).alignment = Alignment(vertical='center')

    labels.sheet_view.showGridLines = False
    labels.sheet_view.zoomScale = 85
    for col in ('A','B','C'):
        labels.column_dimensions[col].width = 30
    labels.page_setup.paperSize = labels.PAPERSIZE_A4
    labels.page_setup.orientation = 'portrait'
    labels.page_setup.fitToWidth = 1
    labels.page_setup.fitToHeight = 0
    labels.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    labels.page_margins = PageMargins(left=0.28, right=0.28, top=0.35, bottom=0.35, header=0.15, footer=0.15)
    labels.print_options.horizontalCentered = True
    labels.print_options.verticalCentered = True
    labels.print_options.headings = False
    labels.print_options.gridLines = False

    pot_cells = ['$B$3', '$D$3', '$B$4']
    for i, _ in enumerate(treatments):
        settings_row = 7 + i
        base_row = 1 + 2 * i
        for j in range(3):
            col = j + 1
            code_cell = labels.cell(base_row, col)
            name_cell = labels.cell(base_row + 1, col)
            code_cell.value = f"='设置'!$B${settings_row}&\"-\"&'设置'!{pot_cells[j]}"
            name_cell.value = f"='设置'!$C${settings_row}&\"-\"&'设置'!{pot_cells[j]}"
            code_cell.font = Font(name='微软雅黑', size=font_size, bold=True)
            name_cell.font = Font(name='微软雅黑', size=font_size)
            for cell in (code_cell, name_cell):
                cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            code_cell.border = Border(left=THIN, right=THIN, top=MEDIUM, bottom=THIN)
            name_cell.border = Border(left=THIN, right=THIN, top=THIN, bottom=MEDIUM)
        labels.row_dimensions[base_row].height = 25
        labels.row_dimensions[base_row + 1].height = 25
        if (i + 1) % 7 == 0 and (i + 1) < len(treatments):
            labels.row_breaks.append(Break(id=base_row + 1))

    last_row = max(2, 2 * len(treatments))
    labels.print_area = f'A1:C{last_row}'
    wb.active = 0
    wb.save(str(output_path))
    return output_path
