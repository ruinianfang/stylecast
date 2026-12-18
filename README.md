# StyleCast

**让 Agent 从参考样本里学到风格，把它用在自己的内容上。** 一个可直接挂载的 Agent Skill，一套共用的 Python API 和命令行工具。强度从 0 到 100，可单独控制配色、排版、结构、口吻等维度。

[English](README.en.md) · [离线交互演示](demo/index.html) · [Skill](stylecast/SKILL.md) · [命令与 API](docs/usage.md) · [实现原理](docs/design.md) · [强度实测](docs/evaluation.md) · [Agent 验收](evals/README.md) · [扩展指南](docs/extension.md)

![拖动强度滑块，对比植物图册参考页与木工坊招募页的风格迁移](docs/assets/playground.png)

把仓库下载到本地后，双击 [demo/index.html](demo/index.html)。页面内置 7 类样本共 808 次真实迁移的结果，可对照四份不同强度的 Agent 改稿并下载成品。演示不需要服务器，自己的文件可用下方命令处理。

## 先跑起来

在仓库根目录使用 Python 3.10 或更高版本。基础功能使用标准库，无需模型密钥。

```sh
python examples/run.py
```

程序在 `out/` 下新建一个目录，打印实际路径。每个案例都有成品、样式档案、目标计划、Agent 指南和检查报告。

想先试一个具体效果，可以让木工坊页面严格沿用植物图册的配色，同时保留布局、字号和文案。

```sh
python -m stylecast transfer examples/ui/draft.html -r examples/ui/reference.html -s 0 -a palette=100 -o out/workshop.html
```

打开 `out/workshop.html`。主按钮从 `#224bca` 变成 `#a23521`，标题保持 32 px，圆角保持 24 px。把 `-s 0 -a palette=100` 改成 `-s strict` 并换个输出名，标题会变成 48 px，圆角变成 3 px。

需要处理 Word、PPT、前端代码、SVG、截图或 YAML 时安装可选依赖。

```sh
python -m pip install ".[all]"
python examples/run.py --all
```

安装后可在任意目录用 `stylecast` 替代 `python -m stylecast`。也可以只装 `.[office]`、`.[frontend]`、`.[visual]` 或 `.[yaml]`。源代码和基础示例可完全离线运行。

## 挂载给 Agent

把仓库中的 [stylecast/](stylecast/) 整个目录放入宿主的 Skills 目录，或运行下面的命令。它会在指定的父目录内新建 `stylecast/`，拒绝覆盖旧版本。

```sh
python -m stylecast export-skill ./out/skills
```

例如在 Codex 中，Windows PowerShell 可用 `python -m stylecast export-skill "$HOME/.codex/skills"`。按宿主的方式重新加载 Skill，然后直接给任务。

> 用 $stylecast 参考这两份周报的语气和层次，把我的草稿改成一页进展说明。口吻强度 80，结构 55。保留实验数字和单位，别沿用参考中的项目名或结论。输出改稿、风格档案和检查结果。

> 用 $stylecast 把报告里的图表换成参考网页的配色，图例与标题字号按另一份图表来。保留原始数据、坐标尺度和类别顺序。

Skill 负责理解任务、提炼抽象写法、做实质性改写和视觉检查。命令行负责测量、能安全执行的格式变换和验收。需要新写一篇文章时，Agent 可以只拿档案和新素材创作，再由本地工具核查候选。

### 测试挂载效果

[Agent 验收包](evals/README.md)可以生成 7 道基础任务，加 `--office` 后共 9 道。`python evals/run.py prepare out/trial` 会生成题目、参考和草稿，不带答案。让 Agent 完成 `out/trial/TASKS.md` 后，运行 `python evals/run.py grade out/trial`。每题单独列出自动检查和需要人工核实的部分。

## 调节模仿程度

| 参数 | 意图 | 典型操作 |
| --- | --- | --- |
| `off` / 0 | 保留原稿 | 锁定已观测特征，全部关闭时原样输出 |
| `hint` / 20 | 借一点神韵 | 轻调颜色、节奏或少量记号 |
| `balanced` / 55 | 学习主要风格，默认 | 加入层次、对齐、字体或惯例 |
| `close` / 80 | 明显靠近样本 | 纳入更细的结构、布局和密度目标 |
| `strict` / 100 | 严格对齐可测规范 | 规则容差归零，列出无法满足的项目 |

可以输入任意整数，例如 `-s 73 -a layout=0 -a typography=90`。还可以用 `-f` 指定单个特征，优先级为**单个特征 > 所属维度 > 全局强度**。强度决定学习哪些规则以及向样本靠近多少。**强度 80 不表示相似度 80%。** 代码引号等离散选择会在启用点切换，段落等离散数量可能在相邻档保持不变。`strict` 也不会自动增加事实、移植业务逻辑或更改图表数据。

例如，只把木工坊页面的标题从 32 px 调整到参考的 48 px，其余源文件内容逐字节保留。

```sh
python -m stylecast transfer examples/ui/draft.html -r examples/ui/reference.html -s 0 -f heading_size=100 -o out/title-only.html
```

除了统计句长、页数和标题数，StyleCast 也学习**顺序**。例如，`question > statement > invitation` 表示先提问、再陈述、最后邀请。档案只保存预定义角色，Agent 可以用全新的事实和措辞实现同样的组织方式。文档块、幻灯片类型、代码模块、网页区域和审核步骤也能按顺序比较。

## 支持的材料

| 方向 | 输入 | 自动处理与边界 |
| --- | --- | --- |
| 写作口吻 | TXT、Markdown | 分析中英文节奏、称谓、开头和收尾。纯文本可按完整句重排段落，口吻改写由 Agent 完成 |
| 文档 | Markdown、DOCX | 列表记号，Word 标题、正文、表格字形、段距和页边距 |
| 幻灯片 | PPTX、Markdown 幻灯片 | 文本角色、颜色、字体、部分位置和尺寸。保留目标的图表、备注和媒体，多栏交给 Agent 复核 |
| 代码 | Python、PYI、JS、TS、JSX、TSX | 普通字符串引号、缩进和结构建议。Python 核对语法树、类型注释和普通注释。前端代码核对解析结构、词法值和注释 |
| 网页与 UI | HTML、CSS | 匹配角色变量和常用字面值。保留目标的选择器、文案、脚本和链接 |
| 图表 | 单视图 Vega-Lite JSON、SVG | 迁移配色、字号、网格等。保留原始数据和编码，SVG 保留几何与多系列配色 |
| 工作流 | Markdown 清单、GitHub Actions 风格 JSON / YAML | 清单记号、JSON 缩进、步骤模式和依赖分析。YAML 只分析，工具不执行流程 |
| 截图配色 | PNG、JPEG、WebP | 估计背景、前景、强调色，投射到网页、图表或 Office 文件。无 OCR |

运行 `python -m stylecast domains --json` 可查看每种格式的维度、具体特征、范围和启用强度。`.md` 默认按文档处理，`.slides.md`、`.workflow.md`、`.vl.json` 和 `.workflow.json` 会自动识别。通用文件名可显式指定 `-d writing`、`-d slides`、`-d chart` 或 `-d workflow`。

## 看一次完整的写作流程

[观星随笔](examples/writing/reference.txt)的开头是面向读者的问题。[原稿](examples/writing/draft.txt)讲社区旧书交换。[80 档改写](examples/writing/agent.txt)用“你最想让别人也读一读的，是哪本书？”开头，保留了活动时间、地点、每人最多三本、登记、等量换书和未换出图书的处理方式。

在演示里选「写作口吻 → Agent 改写」，拖动滑块可以在[原稿](examples/writing/draft.txt)、[20 档](examples/writing/agent-20.txt)、[55 档](examples/writing/agent-55.txt)、[80 档](examples/writing/agent.txt)和 [100 档](examples/writing/agent-100.txt)之间切换。四份改稿都是已写好的示例。`python examples/run.py --case writing` 会重新核验这些成稿，并把分档报告存入 `writing/agent-levels.json`。

```sh
python -m stylecast learn examples/writing/reference.txt -o out/voice.json
python -m stylecast plan out/voice.json -t examples/writing/draft.txt -s 80 -o out/notice.json
python -m stylecast brief out/notice.json -o out/guide.md
python -m stylecast rank out/notice.json examples/writing/reference.txt examples/writing/draft.txt examples/writing/agent.txt -t examples/writing/draft.txt -r examples/writing/reference.txt --require "河畔图书馆一层" --require "三本" -o out/rank.json
```

结果选择第三份候选。把参考原文放在第一位是一次反例测试，即使它高度符合风格，也会因内容复用和缺少目标事实被淘汰。`rank` 先过滤未通过检查的候选，再比较计划达成度。所有候选失败时返回 `selected: null`。

## 持续复用

```python
from pathlib import Path
from stylecast import apply, brief, compose, learn, plan

examples = Path("examples")
web = learn(examples / "ui/reference.html")
chart = learn(examples / "chart/draft.vl.json")
profile = compose(web, {"palette": chart})
target = examples / "ui/draft.html"
contract = plan(profile, target, strength=80, axes={"layout": 0})
print(brief(contract))
report = apply(contract, target, "out/mixed.html",
               references=[examples / "ui/reference.html", examples / "chart/draft.vl.json"],
               require_references=True)
print(report["written"], report["agent_review"])
```

同一格式的多个参考可一起 `learn`，也可以用 `compose` 明确指定每个维度的来源。跨格式目前支持配色角色。样式档案可重复使用，迁移计划与原稿指纹绑定。

## 怎样理解验收

- `style.met / total` 表示达到容差的规则条数，`style.score` 衡量当前计划的达成程度。不同强度的计划不能直接比较分数。
- `guard` 检查新出现的连续重合文字、联系方式和必需或禁用字面量。加 `--keep-numbers` 可核对数字和百分比的出现次数。给出全部原始参考并使用 `--require-references` 可以核对来源。`unchecked` 表示没有可比较的文字。
- 自动改写会先验证各领域的内容保持条件。未通过时不写成品。检查 Agent 自写候选时，纯格式任务建议加 `--require-invariant`。
- 规则通过无法证明没有语义借用，也不能代替事实核对、可读性检查或代码测试。程序只读本地参考，档案包含风格数值和文件 SHA-256，可用于识别已知文件。发布前请审查隐私。

更多示例见 [使用手册](docs/usage.md) 和 [可运行的字幕扩展](examples/extension/README.md)。参与开发见 [贡献指南](CONTRIBUTING.md)。项目使用 [MIT 许可](LICENSE)。
