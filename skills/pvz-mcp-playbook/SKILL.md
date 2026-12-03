---
name: pvz-mcp-playbook
description: 使用原生 MCP 在 Windows 中文 GOTY 植物大战僵尸中选卡、布阵、推进、暂停和复盘；包含本次有限关卡完成后验证的生存困难、僵王、迷你游戏与益智策略，以及准确构建的兼容要求。适用于实际操控游戏和维护配套控制器。
---

# PvZ 原生 MCP 实战手册

继承多轮失败后形成的决策规则。先确认用户要玩的模式、速度、是否保留当前局面，再选择参考资料。历史会话最后采用 3 倍速；可移植工具默认 1 倍速，按当前用户意愿设置。

## 接手顺序

1. 首次安装读 [AGENT_GUIDE.md](AGENT_GUIDE.md)。本仓库提供控制源码；游戏从根 README 网盘单独下载，本 skill 可单独放入技能目录。
2. 运行控制包 `Agent.cmd doctor`，确认精确构建。打开其中配置的游戏，然后 `Agent.cmd tools` 和 `Agent.cmd call pvz_status`。只附加一个匹配路径的进程。
3. 若已有棋盘，先保留它；长时间分析前调用 `pvz_pause`。读取全新状态与 `board_epoch`，不要复用历史日志中的 PID、地址、实体 ID 或桥接收据。
4. 实际操作读 [references/control-loop.md](references/control-loop.md)。输入字段以运行时 `tools/list` 为准，完整快照位于控制包 `docs/mcp-tools.json`。
5. 按模式只读相关资料：生存→[references/survival.md](references/survival.md)；僵王/迷你→[references/minigames.md](references/minigames.md)；冒险/益智→[references/adventure-puzzles.md](references/adventure-puzzles.md)。
6. 失败时按下文复盘后再重试。核验成果读 [references/evidence.md](references/evidence.md)；改工具/卡顿读 [references/engineering.md](references/engineering.md)。

## 关键决策

- `duration_ms` 按游戏时间计。僵王抬头或场上有冰球、火球时，每次推进 100 毫秒；遇到快速威胁时用 250 毫秒，普通局面用 750–1000 毫秒。每次推进后重新判断。
- 如果两个动作需要连续完成，尽量在同一次暂停中执行。例如先放花盆再种即时植物，或先种大喷菇再升级为忧郁菇。
- `can_place` 不保证买得起；同时检查 `base_cost <= sun.stored`。卡槽、行、列从 1 开始。
- 传送带每用一张卡就更新 `cards_revision`；槽位会移动。过期时读取新状态再决定，不能盲重试同一个放置请求。
- Garlic 导流会把僵尸赶离蒜所在行。Gloom 种在导流行内侧攻击相邻目标，别把这理解成将僵尸吸引到该行。
- First Aid 可在受损坚果/高坚果/南瓜上直接种同类修复，优先保留防线；大蒜不能这样修，低血需铲除补种。
- 屋顶留空花盆或保留可用花盆卡，留出即时卡费用与冷却。巨人/投掷小鬼的最后期限，比远处普通僵尸团优先。
- 一次只运行一个控制决策者。MCP 可在后台操作，不要求占用鼠标；仅商店、未覆盖菜单等场景需要 UI 工具。

## 失败后的最小闭环

先暂停并记录：mode/level、轮次与波数、阳光、卡组及冷却、每行最靠左活僵尸（含护甲/速度/冻结）、推车、植物层、关键动作时间线。将终局事件与根因分开：例如“投手砸死后排”是事件，“缺伞、后排无防护且提前花光阳光”才是可修复原因。

检查 `play-progress.jsonl` 最后一个 `failure_review_required`，用 `scripts/review_run.py` 提取上下文；回看同模式前一次失败，选一项有根据的阵型、经济、选卡或时间步修改。把假设、变化和后续结果记下来，再决定是否重开。控制器失败退出 3，保留证据，禁止通过循环重启代替复盘。

## 结果边界

本次原生进度与磁盘存档一致：冒险一周目、20 迷你、18 有限益智、10 有限生存；普通生存 5 旗，困难 10 旗。僵王额外重打一次，总计 2 胜。无尽僵尸公敌历史最高 3，不是已攻克策略。

早期冒险前 20 关用过旧快速完成脚本。配套包排除该脚本，也不宣称全新档 50 关全程正常无人值守已验证。最终生存策略使用已购升级和 9 卡槽；恢复通关档属于导入进度，不能冒充新 agent 的获胜证据。原始 lessons 有被后续成功推翻的条目，优先本手册的最终方案与原生日志。
