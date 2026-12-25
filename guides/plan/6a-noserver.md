# 没有服务的成品

成品里有命令行、库、静态网站、装在电脑上的程序，才读这份。第 6 步动笔前读，第 7 步写行为时用最后一节。

## 部署

“部署”就是装到一个干净地方，静态网站也是：`up` 放进 `{dir}`，用正式那种网站服务器和同一份配置在 `{port}` 上打开，`stop` 停掉它；版本写进成品里的一个文件，冒烟读它。装在电脑上的，用起步模板 `electron` 带的那份；页面调本机代码也写进 `api.json`：路径 `/ipc/<名字>`，用 `post`，约定成功写 200、每种拒绝和失败写 409，真返回的是 `description` 里的 `code`。

命令行用 `--version` 报版本，写成 `1.0.0（提交号）`。例如把领用表转成月报的 `report`，测试的一层和部署：

```json
{"run": "python3 -m pytest --junitxml=reports/cli.xml", "kind": "junit", "report": "reports/cli.xml", "files": ["tests/cli/test_*.py"]}
```

```json
{"steps": {"build": "sh scripts/build.sh dist", "up": "sh deploy/install.sh {dir} {here}", "smoke": "sh deploy/smoke.sh {dir} {here}",
           "upgrade": "sh deploy/install.sh {dir} {here}", "rollback": "ln -sf ../versions/{prev} {dir}/bin/report",
           "stop": "rm {dir}/bin/report", "down": "rm -rf {dir}/bin {dir}/versions"},
 "not_needed": {"migrate": "没有库", "mark": "什么都不存", "…": "read restart backup wipe restore 同 mark"}}
```

## 打开试用

`open`：桌面程序开带演示数据的窗口；静态网站放真内容，打印网址；命令行、库装到干净目录，放好样例输入，打印一句能照抄的命令。

## 第 7 步的行为

- **`S-0` 有一条**：成品装到没有源码的干净地方，报得出版本，没有多余的文件。命令行再走通最短的一句真用法，拒掉一句错的；其余参数、每种失败、大文件归样板块。装和冒烟的脚本这时就写，做不到的样板块补。
- **另一种系统的安装包**：用户的系统和这里不同的，最后一个 START 写一条，放打包那一层（没有就放 `walk` 层），只查打得出、文件里搜得到版本号。在那种系统上打开，写进 `not_run`；包也打不出的，写进去。
- **存文件的**，写到一半被关：测试里强行结束程序，重开以后，提示过“存好了”的都在，文件没坏。标题写“强行结束”，真断电没试的写进 `not_run`。
- **内容构建时写死的站**：拿真内容再构建一次，写一条，不写 `page`：每页打得开、图都在，不写死件数。资料说以后会自己加作品的，再写一条：照 README 加一件，构建后它在列表里、打得开。
