# 水稻抗逆图像调查与人工复核工具

**v0.3.6-alpha · 研究试用版 · Windows**

用盆栽照片和逐株观察记录，辅助调查水稻干旱、低温和淹涝试验。支持逐盆核对照片、按阶段汇总、复核图像掩膜，以及比较同批对照和多个独立批次。可在 PowerShell 中独立使用，也可作为 Codex Skill 使用。

![从照片到结果的四步流程](docs/four-step-workflow.png)

## 跑通示例

在仓库目录打开 PowerShell，使用 Windows PowerShell 5.1 和 Python 3.11。请先确认 `python --version` 指向所需的 Python，并让它在 `PATH` 中可用。

```powershell
python -m pip install -r requirements.txt
python examples/run_demo.py
```

示例自动创建合成照片与清单，用内置引擎运行分析，无需 OCR 模型。结果写入 `demo-output/`。再次运行可用 `--output-dir` 指定新的输出目录。示例只检验软件流程，真实照片需逐盆核对身份、裁切和掩膜。

## 分析自己的试验

1. 为同一盆保留固定 `pot_id`，分别记录 `pre`（处理前）、`post`（处理后）和 `recovery`（缓苗后）。每个已提交的盆和阶段须有一张正面照片，可再附一张俯拍。每批记录独立的同期对照 CK。
2. 按[清单模板](assets/manifest-template.csv)填表，或经[标签和裁切审核](references/label-renaming.md)生成清单。抗涝另填[人工观察表](assets/observations-template.csv)中的总株数与活株数。
3. 选择对应的[分级配置](assets/standards)，运行调查。以下为抗旱示例。需要指定 Python 时，传入 `-ValidationPython`。

   ```powershell
   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\run-survey.ps1 `
     -ManifestPath .\data\manifest.csv `
     -StandardPath .\assets\standards\drought.json `
     -OutputDir .\outputs\survey
   ```

4. 检查 `sample_grades.csv`、`masks/` 和 `needs_review` 标记。`plot_summary.csv` 按批次、处理和阶段分别汇总正面记录。俯拍测量保存在 `supplementary_view_metrics.csv`，配对见 `view_coverage.csv`。同一盆的多个视角或时间点不增加生物学重复数。

| 类型 | 主要指标 | 试用版说明 |
| --- | --- | --- |
| 抗旱 | 图像损伤代理比例 | 比较连续指标，1、3、5、7、9 级区间为试行配置 |
| 抗冷 | 可见综合损伤代理比例 | 自动分级在草案中关闭，分级需人工评分或经确认的冷害规则 |
| 抗涝 | 人工计数得到的存活率 | 图像绿度用于辅助观察恢复 |

## 可选功能

- **跨批次分析。** 安装 `python -m pip install -r requirements-batch.txt`，合并两个或以上独立完整批次的同类逆境主结果，再运行 `python scripts/batch-stress-analysis.py --input .\data\batch_metrics.csv --output .\outputs\batch`。主排名按缓苗后原始指标计算。三阶段变化和 CK 相对差分别输出，合并校正的防效排序待开发。
- **OCR 标签候选。** 配置兼容 PaddleOCR 2.x 接口的 Python 环境、对应 CPU 版 PaddlePaddle 和本地推理模型。参见[配置与人工审核](references/label-renaming.md)。已审核计划的复制不需要 OCR 模型。
- **可打印标签。** 安装 `python -m pip install -r requirements-labels.txt`，运行 `python scripts/label-maker-gui.py`。桌面界面需要 Tkinter。详见[标签工具说明](references/label-print-tool.md)。
- **其他测量引擎。** [PlantCV、ImageJ 和外部结果导入](references/external-tools.md)可按需配置。

## 测试与适用范围

安装跨批次依赖后，运行 `python -m unittest discover -s tests -v`。这组检查覆盖软件行为。手写识别、分割效果和等级阈值需另用真实照片、人工复核和独立批次验证。

病害、药害、虫害、杂草及长势与成活调查是扩展计划，各自需要独立的指标和验证。详见[中文操作说明](references/中文使用说明.md)、[Skill 入口](SKILL.md)和[版本记录](CHANGELOG.md)。

首发候选版本待权利人确认开源许可。示例由脚本生成，仓库不包含原始试验数据和第三方 OCR 模型。
