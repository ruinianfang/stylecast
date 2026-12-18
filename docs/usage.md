# 使用手册

所有命令都从仓库根目录运行。使用安装版时把 `python -m stylecast` 换成 `stylecast`。独立 Skill 使用 `python /path/to/stylecast/scripts/run.py`。为便于复现，下文使用仓库里的合成样本。

## 选对输入

| 希望做的事 | 建议入口 |
| --- | --- |
| 有参考、有自己的成稿，想尽快得到结果 | `transfer` |
| 同一风格反复用于不同材料 | `learn` 一次，每份新材料单独 `plan` |
| 没有原稿，要 Agent 照某种风格创作 | `plan` 不传 `-t`，用 `brief` 生成无原文指南 |
| 口吻来自 A，节奏来自 B | 两份 `learn`，再 `compose --take rhythm=B.json` |
| 只要配色，其他都不动 | `-s 0 -a palette=100` |
| 单独学习网页标题字号，其他都不动 | `-s 0 -f heading_size=100` |
| 希望比较多个 Agent 候选 | `rank`，同时给出初稿、全部参考与必须保留的事实 |
| 不确定一个格式支持什么 | `domains` 查看简表，`domains -d slides --json` 查看字段 |

输入路径按当前工作目录解析。文本用 UTF-8，可带 BOM。`.md` 默认是文档。普通 `.json` 需指定 `-d chart` 或 `-d workflow`。一个 `learn` 调用内的样本应属同一种适配格式，例如多篇 TXT 或多个原生 PPTX。可以把完整 HTML 和独立 CSS 一起交给网页适配器。

## 一步完成格式迁移

```sh
python -m stylecast transfer examples/office/draft.pptx -r examples/office/reference.pptx -s strict -o out/deck.pptx --plan-out out/deck-plan.json --report out/deck-report.json
python -m stylecast transfer examples/office/draft.docx -r examples/office/reference.docx -s 72 -a typography=100 -o out/letter.docx
```

以上两个案例需要 `lxml`。自动迁移保留目标文件的扩展名。第一次命令的输出依然是可编辑 PPTX，下图是用 PowerPoint 打开的第二页。文字、图表数据和备注来自目标材料。

![严格档 PowerPoint 示例，保留目标的维修数量图](assets/powerpoint.png)

`--plan-out` 保存计划，`--report` 保存自动迁移报告。报告和成品路径必须不同。未指定 `--report` 时，报告写到标准输出。输出目录会按需建立。默认不覆盖同名文件，`--force` 仅允许替换普通输出文件。工具会拒绝与声明的输入路径冲突的输出。

## 只改某一项

`plan` 和 `transfer` 可重复使用 `--feature`（`-f`）。从 `domains -d document --json` 查具体名称，样本实际测出的特征以 `learn` 生成的 `signals` 为准。下面的第一条命令只改 Word 标题字号。第二条命令的全局强度为 80，锁定网页排版和主色，同时单独指定标题字号为 50 档。标题落在 32 与 48 px 的中点，正文仍为原稿的 15 px。

```sh
python -m stylecast transfer examples/office/draft.docx -r examples/office/reference.docx -s 0 -f title_size=100 -o out/title-only.docx
python -m stylecast transfer examples/ui/draft.html -r examples/ui/reference.html -s 80 -a typography=0 -f heading_size=50 -f accent=0 -o out/partial.html
```

Python 接口对应 `features={"heading_size": 50, "accent": 0}`。特征强度覆盖维度强度，维度强度覆盖全局强度。特征自身的启用点仍生效。指定正强度但参考没有该项观测时，命令会报错。相互关联的要求可能冲突，例如锁住原段数又指定每段句数。发生冲突时检查 `agent_review`，程序会优先保持锁定项。

## 处理前端代码与矢量图

安装 `.[frontend]` 后可处理 JavaScript、TypeScript、JSX 和 TSX。Tree-sitter 在本机解析源文件。工具核对改写前后语法结构，不执行其中的模块或依赖。分号和箭头函数比例仅作审阅线索。编译和行为测试仍需使用目标项目自己的工具。

```sh
python -m stylecast transfer examples/frontend/draft.ts -r examples/frontend/reference.ts -s close -o out/badge.ts
python -m stylecast transfer examples/chart/draft.svg -r examples/chart/reference.svg -s strict -o out/repairs.svg
```

SVG 需要 `lxml`，随 `.[office]` 和 `.[visual]` 安装。支持直接声明的十六进制颜色、数字或 px 字号及描边宽度。若一个角色存在多个已识别值，保留该角色，不将多系列降为单色。保留目标路径、尺寸、标签、链接与自定义属性，不读取外部图片或脚本。CSS 级联和渐变需要另行检查。

## 把参考和目标分开

```sh
python -m stylecast learn examples/writing/reference.txt -o out/voice-profile.json
python -m stylecast plan out/voice-profile.json -s 85 -o out/authoring-plan.json
python -m stylecast brief out/authoring-plan.json -o out/authoring-guide.md
```

把 `authoring-guide.md` 和新事实交给 Agent 即可创作。此时不存在可供插值的原稿，规则直接使用参考值作为锚点，强度控制启用范围和容差。需要精细混合时，先写一份只包含自己的事实的普通草稿，再用 `-t` 生成绑定计划。

```sh
python -m stylecast plan out/voice-profile.json -t examples/writing/draft.txt -s close -a tone=100 -o out/bound.json
python -m stylecast apply out/bound.json examples/writing/draft.txt -r examples/writing/reference.txt --require-references -o out/reflow.txt
python -m stylecast check out/bound.json examples/writing/agent.txt -t examples/writing/draft.txt -r examples/writing/reference.txt --require-references --require "周六下午两点" --require "最多带三本" --forbid "北斗" -o out/voice-check.json
```

这里的 `apply` 只重排完整句子。示例 `agent.txt` 是独立改写，需要逐条核对事实。`check` 的 `-t` 始终传原始草稿，避免把改稿反复用作基线。目标内容变动后，先重新生成计划。

## 组合多个样本

给 `learn` 传多个位置参数可提取共同风格。用 `transfer`、`apply`、`check` 或 `rank` 时每个样本前都加 `-r`。样本完全相同会按哈希去重。建议优先选择题材不同、呈现方式相同的参考，以便识别跨内容稳定的惯例。

需要明确指定不同来源时，使用 `compose`。

```sh
python -m stylecast learn examples/ui/reference.html -o out/web.json
python -m stylecast learn examples/chart/draft.vl.json -o out/chart.json
python -m stylecast compose out/web.json --take palette=out/chart.json -o out/theme.json
python -m stylecast plan out/theme.json -t examples/ui/draft.html -s 80 -a typography=100 -o out/workshop-plan.json
python -m stylecast apply out/workshop-plan.json examples/ui/draft.html -r examples/ui/reference.html -r examples/chart/draft.vl.json --require-references -o out/mixed-workshop.html
```

`--take` 替换整个维度，源中缺失的特征不会偷偷从原配置补回。只有配色支持跨格式映射。不同画像保留各自的样本分母，并保守保留所用档案的来源指纹。

也可用仓库里的演示截图给网页取色。需要 `Pillow`。

```sh
python -m stylecast transfer examples/ui/draft.html -r docs/assets/powerpoint.png -s 90 -o out/slide-tones.html
```

截图主色和前景色是估计值。检查对比度与实际视觉效果。此路径没有 OCR，报告会列出未识别文字的图片数量。

## 审核和筛选

```sh
python -m stylecast rank out/bound.json examples/writing/leak.txt examples/writing/agent.txt -t examples/writing/draft.txt -r examples/writing/reference.txt --require "河畔图书馆" -o out/candidates.json
```

按原始输入顺序从 1 编号。排序先看硬性要求是否通过，再比较当前计划得分和命中条数，相同时保留原顺序。所有候选失败时 `selected` 为 `null`。单个候选无法解析时标记 `invalid_artifact` 并继续比较其他候选。`rank` 强制要求全部档案来源，能识别的是文件字节是否相同。请保留原文件，重新保存 Office 文件也可能改变指纹。

| 参数或字段 | 作用 |
| --- | --- |
| `--require TEXT` / `--forbid TEXT` | 可重复。对适配器提取的可见文本做区分大小写的字面量检查，报告仅给出序号 |
| `--keep-numbers` | 比较目标与候选中数字、百分数和科学计数法的出现次数。允许换序，需提供原稿 |
| `--require-references` | 缺任一原始样本就拒绝，防止把漏检当成通过 |
| `--require-invariant` | 在 `check` 和 `rank` 中强制使用目标保持条件。适合纯格式任务，必须提供目标 |
| `--min-score 90` | 给当前计划加最低达标分。传 100 要求每一项都在容差内 |
| `guard.matches` | 新出现的连续片段、短句或联系方式命中，序号按不同参考的输入顺序给出 |
| `guard.reference_file_match` | 候选与参考文件逐字节相同。若原稿没有相同内容，单凭档案指纹也会拒绝整份照搬 |
| `style.features` | 每条规则的目标值、实测值、容差、得分与状态 |
| `agent_review` | 自动稿需要 Agent 继续检查的未满足规则 |
| `changed_locked_features` | 已测得但发生变化的锁定特征，会导致验收失败 |
| `invariant_equal` | 是否与原目标的内容保持条件一致。没有目标时为 `null` |
| `passed` / `written` | 是否通过请求的门槛，以及自动稿是否写入。未设风格分门槛时仍可能有待调整项 |

命令退出码为 0 表示通过指定检查，1 表示验收未通过，2 表示输入、解析、选项或读写错误。失败的自动迁移不写成品，已要求的报告仍可保存。若输出路径原先存在，失败时旧文件会留在原处。

## Python 集成

所有入口接受字符串路径和 `pathlib.Path`。除 `brief` 返回 Markdown 外，主流程返回可 JSON 序列化的字典。`sw.StyleError` 表示参数或材料不符合要求，普通文件访问可能产生 `OSError`。

```python
from pathlib import Path
import json
import stylecast as sw

references = [Path("examples/code/reference.py")]
target = Path("examples/code/draft.py")
profile = sw.learn(references, domain="code")
Path("code-profile.json").write_text(json.dumps(profile, indent=2), encoding="utf-8")
contract = sw.plan(profile, target, strength=80, axes={"conventions": 100})
report = sw.apply(contract, target, "out/receipt.py", references=references)
if report["written"]:
    audit = sw.check(contract, "out/receipt.py", target=target,
                     references=references, require_references=True,
                     require_invariant=True)
    print(audit["style"]["by_axis"])
```

对接类型见 [profile](../schemas/profile.schema.json)、[plan](../schemas/plan.schema.json)、[report](../schemas/report.schema.json) 和 [rank](../schemas/rank.schema.json)。Schema 描述传输结构。引擎还会核对具体适配器允许的特征、取值和计划一致性。
