# 规格

三条命令：`supplies put 名字 数量`、`supplies list`、`supplies take 名字 数量`；另有 `--help`、`--version`。

- 结果写到标准输出，出错的话写到标准错误。
- 退出码：做成了 0；不够拿、写错了 2。
- 存在 `$HOME/.supplies.json`，先写临时文件再换过去。
