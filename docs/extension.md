# 扩展一个模仿方向

[字幕插件](../examples/extension/subtitles.py) 是一份可执行的最小示范。它定义了两个风格量，一项自动操作和一条内容保持条件。原生格式可以沿用同样的接口。

## 第一步，定义可迁移的特征

继承 `stylecast.Adapter`。声明 `domain`、`format`、`extensions` 和 `features`。域和格式的组合必须唯一。名称使用小写英文字母、数字与下划线，扩展名带点。

```python
from stylecast import Adapter, choice, color, metric, sequence

class Example(Adapter):
    domain, format, extensions = "example", "panel", (".panel",)
    features = {
        "width": metric("layout", "Panel width in px", 25, 240,
                        low=120, high=1600, auto=True),
        "ink": color("Foreground color"),
        "order": sequence("structure", "Panel regions", 60,
                          ("title", "illustration", "body", "action")),
        "alignment": choice("layout", "Content alignment", 40,
                            ("left", "center", "right")),
    }
```

- `metric(axis, label, start, scale, *, low, high, step, auto)` 定义带上下界和精度的数值。`scale` 表示超出容差后，误差达到多大时该特征得零分。
- `choice(axis, label, start, values, *, auto)` 使用开发者预先定义的有限词表。
- `color(label, start=1, *, auto=True)` 定义小写 `#rrggbb`，属于 `palette`。
- `sequence(axis, label, start, roles)` 描述结构顺序。在适配器中用 `stylecast.role_path(["title", "body", "action"])` 生成值，长序列会在 24 项后追加保留词 `more`。使用 `collapse=True` 合并连续同类项。顺序仅供 Agent 和验收使用。
- `start` 是 1–100 的启用点。数字与分类默认只提供 Agent 指导。只给能安全自动迁移的字段开启 `auto=True`。

不要把标题、原始选择器、代码、真实数据、用户名或 URL 当成样式字段。只传递可复用的形式。遇到没有证据的特征就省略，避免用零伪造观测。

## 第二步，定义输入与保持条件

`observe(self, source)` 必须返回 `Observation(values, visible, invariant, notes=())`。

| 字段 | 设计依据 |
| --- | --- |
| `values` | 特征名到允许取值的映射。调用 `Feature.quantize` 前判断是否应忽略异常值 |
| `visible` | 用于复用和字面量检查的内容，只在本地比较 |
| `invariant` | 自动迁移前后必须相等的表示。例如 SRT 逐条保存编号、时间范围和单词序列 |
| `notes` | 可输出到报告的固定提示。不要插入材料原文 |

`source.data` 是原始字节，`source.text` 是去 BOM 的 UTF-8，`source.suffix` 是小写末尾扩展名。用 `source.encode(text)` 写回原 BOM 形式。遇到不支持的格式抛出 `StyleError`。解析过程不执行输入代码。

## 第三步，保守改写

`rewrite(self, source, goals)` 返回新的 `bytes`，只接收目标稿和本次要变更的已校验特征。跳过无法可靠变更的对象，让报告指出剩余偏差。核心会重新解析结果、核对保持条件并决定是否写入。如果多个特征需要共同保护，可覆盖 `automatic_goals(self, rules)`，参见 [写作适配器](../stylecast/scripts/adapters/writing.py)。

只分析的适配器可保留默认 `rewrite`，让 Agent 在自己的编辑工具内完成任务。

## 第四步，注册并测试

```python
from stylecast import register
from stylecast.scripts.cli import main

if __name__ == "__main__":
    register(Example())
    raise SystemExit(main())
```

用自己的入口调用 `learn`、`plan`、`transfer`、`check` 或 `rank`。插件只在主动注册的进程里生效。引擎不会从档案或不受信任的参考中动态加载 Python 模块。贡献内置适配器时，在 [注册表](../stylecast/scripts/adapters/__init__.py) 的 `load_builtin` 加入实例。

建议用不同题材的参考与目标验证 0 档逐字节不变、严格档规则命中、锁定维度不变、新出现的参考文字能被拦下，以及解析失败时不会覆盖原件。测试至少包含一个故意破坏保持条件的反例。
