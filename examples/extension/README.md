# 增加一个领域

这个插件把 SRT 字幕的行宽与每条行数接入同一套强度控制和验收逻辑。它处理纯文本、以空格分词的字幕。字幕序号、时间范围和每条字幕的单词序列必须与目标稿一致。

在仓库根目录运行下列命令。

```sh
python examples/extension/subtitles.py domains -d subtitles
python examples/extension/subtitles.py transfer examples/extension/draft.srt -r examples/extension/reference.srt -s 80 -o out/result.srt --plan-out out/subtitles.json
python examples/extension/subtitles.py check out/subtitles.json out/result.srt -t examples/extension/draft.srt -r examples/extension/reference.srt --require-invariant
```

插件只注册到这次 Python 进程。用同一入口执行检查，避免导入任意外部代码。详细约定见[扩展指南](../../docs/extension.md)。
