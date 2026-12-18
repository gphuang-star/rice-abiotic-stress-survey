#!/usr/bin/env python
from __future__ import annotations

import os
import re
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from label_sheet import DEFAULT_TREATMENTS, create_label_workbook, normalize_treatments

DEFAULT_TEXT = '\n'.join(f'{code},{name}' for code, name in DEFAULT_TREATMENTS)


class LabelMakerApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title('抗逆实验可打印标签生成器')
        self.root.geometry('760x680')
        self.root.minsize(700, 620)
        style = ttk.Style()
        try:
            style.theme_use('clam')
        except Exception:
            pass
        main = ttk.Frame(root, padding=18)
        main.pack(fill='both', expand=True)
        ttk.Label(main, text='抗逆实验标签生成器', font=('Microsoft YaHei', 18, 'bold')).pack(anchor='w')
        ttk.Label(main, text='输入处理名称和盆位，生成 A4 可打印 Excel。标签不含批次 ID，默认字号 14。', foreground='#63788b').pack(anchor='w', pady=(2, 14))
        form = ttk.Frame(main); form.pack(fill='x')
        self.stress_var = tk.StringVar(value='cold')
        self.pots_var = tk.StringVar(value='L,M,R')
        self.font_var = tk.IntVar(value=14)
        self._labeled_combo(form, '逆境类型', self.stress_var, 0, 0, ('cold', 'drought', 'flood'), 10)
        self._labeled_entry(form, '盆位代码', self.pots_var, 1, 0, 22)
        self._labeled_spin(form, '字号', self.font_var, 0, 2, 10, 10, 24)
        ttk.Label(main, text='处理列表', font=('Microsoft YaHei', 11, 'bold')).pack(anchor='w', pady=(16, 4))
        ttk.Label(main, text='每行一个处理：处理代码,处理名称。只输入名称时自动生成 T01、T02……', foreground='#63788b').pack(anchor='w')
        self.text = tk.Text(main, height=10, wrap='none', font=('Microsoft YaHei', 11), relief='solid', borderwidth=1)
        self.text.pack(fill='both', expand=True, pady=(6, 12)); self.text.insert('1.0', DEFAULT_TEXT)
        output_frame = ttk.Frame(main); output_frame.pack(fill='x', pady=(0, 10))
        ttk.Label(output_frame, text='输出文件').pack(side='left')
        self.output_var = tk.StringVar(value=str(Path.home() / 'Documents' / '抗逆实验标签.xlsx'))
        ttk.Entry(output_frame, textvariable=self.output_var).pack(side='left', fill='x', expand=True, padx=8)
        ttk.Button(output_frame, text='浏览…', command=self.choose_output).pack(side='right')
        button_frame = ttk.Frame(main); button_frame.pack(fill='x', pady=(4, 0))
        ttk.Button(button_frame, text='生成并打开 Excel', command=self.generate).pack(side='right')
        ttk.Button(button_frame, text='退出', command=self.root.destroy).pack(side='right', padx=8)
        self.status = ttk.Label(main, text='', foreground='#2d6a4f'); self.status.pack(anchor='w', pady=(10, 0))

    def _labeled_entry(self, parent, label, var, row, col, width):
        ttk.Label(parent, text=label).grid(row=row, column=col, sticky='w', padx=(0 if col == 0 else 20, 6), pady=4)
        ttk.Entry(parent, textvariable=var, width=width).grid(row=row, column=col+1, sticky='w', pady=4)

    def _labeled_combo(self, parent, label, var, row, col, values, width):
        ttk.Label(parent, text=label).grid(row=row, column=col, sticky='w', padx=(0 if col == 0 else 20, 6), pady=4)
        ttk.Combobox(parent, textvariable=var, values=values, state='readonly', width=width).grid(row=row, column=col+1, sticky='w', pady=4)

    def _labeled_spin(self, parent, label, var, row, col, width, low, high):
        ttk.Label(parent, text=label).grid(row=row, column=col, sticky='w', padx=(20, 6), pady=4)
        ttk.Spinbox(parent, from_=low, to=high, textvariable=var, width=width).grid(row=row, column=col+1, sticky='w', pady=4)

    def choose_output(self):
        path = filedialog.asksaveasfilename(title='保存标签 Excel', defaultextension='.xlsx', filetypes=[('Excel', '*.xlsx')], initialfile=Path(self.output_var.get()).name)
        if path:
            self.output_var.set(path)

    def parse_treatments(self):
        items = []
        for line in self.text.get('1.0', 'end').splitlines():
            line = line.strip()
            if not line:
                continue
            parts = re.split(r'[,，;；\t=]', line, maxsplit=1)
            items.append((parts[0].strip(), parts[1].strip()) if len(parts) == 2 else ('', line))
        return normalize_treatments(items)

    def generate(self):
        try:
            treatments = self.parse_treatments()
            pot_codes = [x.strip() for x in self.pots_var.get().replace('，', ',').split(',') if x.strip()]
            if len(pot_codes) != 3:
                raise ValueError('请填写 3 个盆位代码，例如 L1,M1,R1')
            output = Path(self.output_var.get()).expanduser()
            if output.suffix.lower() != '.xlsx':
                output = output.with_suffix('.xlsx')
            create_label_workbook(output, '', self.stress_var.get().strip(), treatments, pot_codes, int(self.font_var.get()))
        except Exception as exc:
            messagebox.showerror('生成失败', str(exc))
            return
        self.status.config(text=f'已生成：{output}')
        if messagebox.askyesno('生成完成', f'标签表已生成：\n{output}\n\n是否立即打开？'):
            try:
                os.startfile(str(output))
            except Exception as exc:
                messagebox.showwarning('无法自动打开', str(exc))


def main():
    root = tk.Tk()
    LabelMakerApp(root)
    root.mainloop()


if __name__ == '__main__':
    main()
