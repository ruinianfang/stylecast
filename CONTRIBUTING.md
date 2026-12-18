# 贡献指南

欢迎提交新的适配器、测试材料、失败案例或更好的测量方式。请只提交你有权公开的内容。故障报告优先使用最小合成样本，保留能复现问题的结构。

## 本地开发

建议用独立的 Python 3.10+ 虚拟环境。在仓库根目录运行以下命令。

```sh
python -m pip install -e ".[dev]"
python -m pytest -q
ruff check stylecast tests tools examples evals
ruff format --check stylecast tests tools examples/run.py examples/extension evals
python tools/build_demo.py --check
python tools/evaluate.py --check
```

`examples/code/` 中的缩进与引号差异是刻意保留的测试材料。格式化源码时请排除这对文件。修改引擎导致演示或评估数值变动时，先检查原因，再分别运行 `python tools/build_demo.py` 和 `python tools/evaluate.py` 刷新。不要只为得到更高的演示分数调整样本或阈值。

## 贡献一个方向

[扩展指南](docs/extension.md) 和 [SRT 示例](examples/extension/subtitles.py) 展示了完整流程。提交时请说明适用格式、自动改写范围、内容保持条件和真实限制。对新增适配器加入零档、严格档、冲突、变形输入和反例测试。保持基础 CLI 无第三方运行依赖。涉及档案结构时更新 [JSON Schema](schemas) 和相应版本。

## 发布前检查

在新的输出目录验证构建结果。仓库的公开发行版本为 0.1.0。版本号同步维护于 `pyproject.toml`、`stylecast/__init__.py`、`stylecast/SKILL.md` 和更新记录中。

```sh
python -m build
python tools/verify_release.py dist
python -m stylecast export-skill out/skills
```

在 Git 仓库中提交要发布的变更后，可以在第一次验证时加上 `--bundle`。命令 `python tools/verify_release.py dist --bundle` 还会用当前提交生成完整源码 ZIP、独立 Skill ZIP 和 `SHA256SUMS`。它会逐一核对压缩包与本地文件，检查独立 Skill 与安装版导出结果是否相同。已有同名 ZIP 或校验清单时，请选择新的输出目录。

[验证脚本](tools/verify_release.py) 将检查源码归档、无网络的干净安装、命令行和独立 Skill，目录中应只有一个版本的 wheel 与源码包。若系统没有 `ensurepip`，验证脚本会调用当前解释器的 `pip --python` 向临时虚拟环境安装构建好的 wheel，仍然不访问包索引。可另用 [Agent Skills 参考工具](https://agentskills.io/specification) 校验导出的目录。发布不在本地构建和 CI 的职责内。
