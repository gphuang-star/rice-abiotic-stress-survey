# 手写编号、逐盆审核与安全复制

适用：把现场照片接入分析清单，特别是“一-R / 一-M / 一-L”等手写编号。工具生成候选，操作者确认身份与裁切；执行只读取已审核计划，不重新 OCR。本试用版仅支持 `copy`，`move` 已禁用，保留原图。

## 1. 每批登记一次映射，每盆写稳定身份

从 `assets/handwritten-map-template.csv` 复制本批映射表，填写真实编号、处理 ID、处理名称与 CK 标志。不要把示例编号默认对应到某个药剂。

示例仅说明列格式，必须替换成实际安排：

```csv
handwritten_code,plot_id,treatment_name,is_ck
一,T01,处理一,0
二,T02,处理二,0
三,CK,本批对照,1
```

在每个盆上分别写 `一-R`、`一-M`、`一-L`。编号代表处理，R/M/L 代表该盆的固定身份，跨时间点不变；例如稳定盆 ID 为 `B01_T01_R`。同一编号内三盆顺序可以改变。画面左、中、右只能用于选中当前照片的裁切区域，不能决定盆身份。

程序按完整“编号＋盆码”解析并精确查映射。缺盆码、映射外编号、多个处理候选、重复盆身份需人工修正；不能只把“一”塞入旧的模糊别名表。`十一-R` 不应因为包含“一”而映射成处理一。

现有打印标签可继续使用 `-Aliases` 指定别名 CSV；不需要为使用此流程改成打印标签。标签样式与打印工具见 `label-print-tool.md`。

## 2. 按阶段整理，输出目录与原图目录并列

```text
C:/data/
  photos/
    B01/
      处理前/
      处理后/
      缓苗后/
  rename_output/
  B01_mapping.csv
```

也可以一次只处理一个批次的三个阶段目录。阶段由文件夹/文件名提供，审核时可显式修正为 `pre`、`post` 或 `recovery`，不能按植株外观猜测。输出不能等于输入，也不能位于输入子目录内，以免重跑纳入副本。

## 3. 生成候选，不改原图

OCR 预览需配置兼容 PaddleOCR 2.x 的 CPU 环境和本地推理模型。模型根目录包含 `ch_PP-OCRv3_det_infer`、`ch_PP-OCRv3_rec_infer` 和 `ch_ppocr_mobile_v2.0_cls_infer` 三个目录。从仓库根目录运行以下命令检查配置，路径替换为实际安装位置。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\check-ocr-runtime.ps1 `
  -PythonPath "C:\ocr-env\Scripts\python.exe" -ModelRoot "C:\ocr-models"
```

已有整合环境可用 `-AutoRiceRoot` 指定原有目录。执行审核计划只需 Python 和 Pillow。

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$env:CODEX_HOME\skills\rice-abiotic-stress-survey\scripts\ocr-rename.ps1" `
  -InputRoot "C:\data\photos\B01" `
  -OutputDir "C:\data\rename_output" `
  -BatchId B01 `
  -StressType cold `
  -HandwrittenMap "C:\data\B01_mapping.csv" `
  -PythonPath "C:\ocr-env\Scripts\python.exe" -ModelRoot "C:\ocr-models"
```

每次预览保留在 `runs/<plan_id>/` 下，包含候选表、OCR 原文、汇总和 `input_snapshot.json`。以控制台汇总的 `preview_csv` 或输出根目录 `latest_preview.json` 指向的文件为本次预览。根目录 `rename_preview.csv` 仅首次创建，后续运行不覆盖已有内容，因此它不一定是最新预览。

把选定预览另存为如 `B01_reviewed.csv` 进行审核。保留同一输出目录中的 `runs/<plan_id>/input_snapshot.json`；执行需要读取这份冻结输入快照。不要修改 `plan_id`、`input_root` 或源图摘要，也不要只移动 CSV 后改用另一个输出目录执行。

候选表是**每盆一行**，同一合照可能有多行。关键字段：

| 字段 | 审核方法 |
|---|---|
| `plan_id`, `input_root` | 与冻结快照关联，不修改 |
| `row_id` | 每行唯一；新增盆行需新 ID，保留该源图的其余冻结字段 |
| `source_path`, `source_sha256` | 原图与摘要，供执行验证；不要为了消除错误随意改摘要 |
| `batch_id`, `stress_type`, `phase` | 本批次、单一逆境与明确阶段 |
| `view_angle` | 正面 `front` 必需、俯拍 `top` 可选；同盆两角度分行填写；旧表缺列/空值兼容为 front |
| `handwritten_code`, `plot_id`, `treatment_name`, `is_ck` | 对照本批映射，修正识别候选 |
| `pot_code`, `pot_id` | 核对盆上 R/M/L；ID 使用 `batch_id_plot_id_pot_code`，如 `B01_T01_R`；同盆跨阶段不变 |
| `crop_x`, `crop_y`, `crop_width`, `crop_height` | **原图像素**，每盆实际植株区域；不能直接拿文字框当植株框 |
| `label_score`, `identity_status`, `identity_reason` | 检查候选依据与歧义；高分不等于识别正确 |
| `new_name`, `target_path` | 最终照片名与目标；同一合照的多盆行应保持相同源图/目标 |
| `approval_status` | 默认 `pending`；核对后改 `approved`，明确不纳入的行改 `excluded` |

图片读入或识别失败也保留一条待处理记录。完全没读到标签时，按原图人工补填身份；一张图有多个盆但候选缺行时，补齐每盆行并给每行不同的 `row_id`。冻结输入中的每张源图必须在审核表中保留至少一行；删除某张源图的全部行会报 `Plan omitted frozen inputs`。不纳入的行用 `excluded`，不要删行掩盖缺失。

每个 `approved` 行都必须提供正数裁切宽高，且矩形在原图范围内。单盆整图也需显式填写 `crop_x=0,crop_y=0,crop_width=原图宽,crop_height=原图高`，不自动补成整图。多盆合照逐盆填写不同 crop；每次照片顺序改变后，重新核对“标签身份→当次 crop”。OCR 框只供核对身份，不负责自动确定植株区域或跨图追踪。

## 4. 只执行已审核计划

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$env:CODEX_HOME\skills\rice-abiotic-stress-survey\scripts\ocr-rename.ps1" `
  -ApplyPlan "C:\data\rename_output\B01_reviewed.csv" `
  -OutputDir "C:\data\rename_output" `
  -Mode copy
```

`-ApplyPlan` 读取该 CSV 中的最终值，不重新识别，也不重新编号。执行阶段不需要 PaddleOCR 模型；仍需脚本包装器使用的 Python。旧的裸 `-Apply` 被拒绝，不能用“重新识别后执行”替代审核计划。

只有 `approved` 行能执行。未确认行保持待复核，`excluded` 行明确排除。**同一源图任一行仍 pending 或校验失败时，该图其他 approved 行也会停在 needs_review，不复制半张图的已审核部分。** 先确认或排除该图所有未决行，再执行。

执行会验证源图摘要、目标、身份与 crop；源图变化、冲突或错误会留下结果，不覆盖现有不同内容文件。同一源图对应多盆 crop 时只复制该照片一次，各盆仍分别进入 manifest。相同计划重跑，已存在且摘要匹配的目标记为 `already_applied`，不再造副本。

修改身份时同步检查 `plot_id`、名称、CK、`pot_code/pot_id` 和照片目标；更正 `plot_id` 或盆码后，必须按 `batch_id_plot_id_pot_code` 同步更正 `pot_id`。更正目标路径时也同步 `new_name`，且目标须在本次输出的 `renamed/` 内并保留原图扩展名。同一源图各盆行必须使用一致的 `target_path` 和 `new_name`，不要留下互相矛盾的列。

## 5. 用执行产物进入分析

每次执行在独立 `runs/<run_id>/` 下保留审核计划快照、逐项结果/日志、汇总与 `manifest.csv`。用**本次执行生成的 manifest** 运行调查；不要把普通照片编号或父目录名当成处理/盆 ID。

检查每行状态及汇总：成功、已完成、待复核、排除、冲突、失败都应可追溯。部分成功生成的 manifest 是部分数据，不等于整批已经完整；先处理缺项，再解释跨阶段恢复或 CK 效应。分析预检会拒绝重复盆身份、无效阶段、缺身份及不合法 crop，并明确报告缺阶段/CK。

照片命名保留为照片级，新预览默认加入 `front/top` 角度；同一合照内每盆身份由 manifest 的逐盆记录保存。旧审核计划中的目标名不因版本升级而自动改写。不要把一张三盆合照复制成三个“单盆文件”来代替 crop。

双角度配对规则、目录示例和输出见 `multi-view.md`。每个成功复制的角度会生成独立清单行；若只完成俯拍复制而正面仍未审核，该清单仍不完整，分析预检会阻断缺正面记录。同角度重复图先人工选择，其余行明确排除。俯拍看不到标签时允许人工补齐已确认的身份和 crop，不根据植株外观或左右顺序自动关联。

## 验收边界

软件控制流程的合成图/替身 OCR 测试，不代表本人真实手写识别率。正式结束试用前，用一次真实手写批次覆盖处理、CK、三阶段及盆序调整：人工确认后身份/阶段/crop 全部正确；改一行后执行与 manifest 采用修正；原图摘要不变；重跑无新增副本；所有输入有结果并能对账。如已有资料缺少某项覆盖，记为尚未验收。

记录真实 OCR 原始正确率和人工复核比例，区分自动识别效果与人工修正后的正确性。无需为了工具试用增加像素训练、强制等级评分或新平台；独立生物批次与专家验证用于支持正式生物结论。
