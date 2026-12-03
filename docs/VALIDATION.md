# 来源、历史实战与源码验证范围

## 历史来源

上游 ZhangAo1999/pvz-mcp commit d0029b16d8adddad49d1a93ffe3f93737a297132，GPL-3.0-only。本 fork 增加当前中文 GOTY 原生 adapter、状态/传送带/First Aid 修正、策略驾驶器、失败复盘、快照缓存、暂停哨兵和可迁移 Skill。源码版将 app 放在根目录，支持已安装 Node/Python，不提交离线运行时和游戏。

provenance.json 中 session_* 哈希描述提炼时原始工作文件，不是本 fork 当前文件的完整性清单；Git commit 标识源码修订。历史完整日志/补丁及三个独立 ZIP 在维护者本地交付目录，本 Git 只保留精简摘要和最终知识。

## 实战结果与限制

历史最终记录为：Adventure 周目1；mini16..35共20；有限 puzzle51..59/61..69共18；survival1..5为5旗，6..10为10旗；僵王35记录2。最后屋顶困难保留5辆推车；原生100项记录与磁盘 v12 profile 核对一致。docs/historical-completion.json 保留去除本地路径后的报告，Skill evidence 内亦有同一摘要。

早期 Adventure 前20关曾用旧快速完成脚本推进。本仓库不提供那个脚本，不声称50关空档全程正常无人值守已经验证。有限生存最终方案使用9卡槽及已购升级。无尽70历史最高3，不是高分已解策略。RoofHard 成功那局没有重新出现失败局的最坏巨人组合，因此不能宣称任意随机局必胜。

NightHard 两次失败后改密集 Gloom/伞/Spike 成功；FogHard 首局中途补强冰车应对成功；RoofHard 两次失败后改早期双卷心菜、双子经济与专用即时卡成功。raw lessons 保留部分旧标志，不能独立作为最终方案依据。

## 本次源码整理检查

本次检查不启动新局、不重开、不写存档，不以现有通关档重新冒充实战：

- Node 24.22.3 / Python 3.13.17 的系统运行时入口；历史离线入口使用 Node24.19.0 / Python3.8.6。
- Python 源码语法、normal_play.py --help、16个 state/conveyor fixture，加4个路径与配置 fixture。
- npm 锁文件固定依赖；安装时禁用 lifecycle scripts。实际 MCP tools/list 应返回22工具。
- 校验 README 中的放置路径与配置默认值一致，检查相对文档链接。
- 提交前审查 tracked/staged 文件，排除游戏、存档、日志、二进制、归档与本地配置。

源码路径调整和系统运行时支持未重打所有模式；原生玩法的依据仍是历史完成记录与复盘。后续 Agent 修改后应单独写明自己的实测结果。

本次结果：20项 fixture 全通过；源码 CLI doctor 全部通过（只读校验本机原目录 EXE）；MCP 直接入口与从其他 cwd 启动的 stdio wrapper 均返回22工具；20条本地文档链接无缺失。未调用原生游戏动作，未重新完成任何关卡。

## 全新克隆部署实测

在 Windows x64 新目录从 GitHub 克隆，使用系统 Python 3.13.17 / Node 24.22.3、npm ci 和默认同级游戏目录。使用本地已有的匹配游戏文件，未测试百度网盘下载。将仓库 Skill 复制到独立技能目录并读取入口和相对参考。通过 configure 生成的 stdio 配置列出 22 个工具，读取测试进程并进入模式 17。实测暂停、恢复、推进 250ms 后再次暂停。模式 35 以 3 倍速启动，执行正常种植，暂停退出后以 --resume 接管同一棋盘，再次暂停并返回主菜单。此测试覆盖部署与实机控制，不含重打整关。
