# Agent 接手与运行契约

## 首次读取

先读 README.md：游戏在网盘单独提供，不在 Git 中。按其中结构放置游戏，或用 configure 指定 EXE。安装 Node >=20.3、Python 3.8+ x64，在根目录 `npm.cmd ci --ignore-scripts`。Python 只用标准库。本仓库的 app/ 已包含本次适配，不需要再克隆上游。

然后读 [skills/pvz-mcp-playbook/SKILL.md](skills/pvz-mcp-playbook/SKILL.md)，只加载目标模式对应参考。控制器根目录与 Skill 安装目录可以分离。

## 配置与只读探测

```powershell
.\Agent.cmd configure --game 'D:\Games\pvz-game-runtime\PlantsVsZombies-GOTY\PlantsVsZombies.exe' --speed 1
.\Agent.cmd doctor
# 打开该 EXE，只保留一个匹配路径的进程，然后：
.\Agent.cmd tools
.\Agent.cmd call pvz_status
```

configure 只写本仓库 config.local.json 与标准 stdio MCP 配置 mcp-config.json，不自动改客户端。doctor 不启动游戏。tools 返回 22 个实际工具，无需游戏运行。status 才开始附加进程读取状态。`PVZ_GAME_PATH` 或 `--game` 可覆盖本地路径；相对配置路径以本仓库根为基准，不以 shell cwd 为基准。PID 默认 auto，不复制历史 PID。

运行时：优先 PVZ_NODE/PVZ_PYTHON 显式 EXE；否则使用可选 runtime/ 下二进制；否则使用 PATH 中 Node 和启动 CLI 的当前 Python。configure 生成的 MCP 配置保存当前 Python 路径，移动仓库或更换 Python 后重新 configure。直接运行 `node launch-mcp.mjs` 时，Python 默认从 PATH 解析；可设置 PVZ_PYTHON。

原生适配只接受 README 中已验证的 EXE hash。app/legacy_native.py 是当前 backend；app/pvz.py 保留其依赖基础，不能绕过当前入口去控制另一个构建。上游部分模块的兼容表属于上游适配，不替代当前入口的精确校验。

## 决策循环

只有一个 Agent/driver 写同一游戏。先 pause，再 get_state，以全新 board_epoch 和实体 ID 发动作。can_place 不校验钱包，额外检查 `base_cost <= sun.stored`。卡槽/行/列从 1 开始。advance 的 duration_ms 是游戏时间，返回暂停快照；无 mutation 时可以复用该快照。

不要将旧 PID、board_epoch、卡槽版本、实体 ID 或 bridge-session 收据用于新进程。传送带每用一张卡就重新读取 cards_revision。`pvz_resume` 不接收 expected_board_epoch，实际 schema 以 tools/list 与 docs/mcp-tools.json 为准。JSON 参数推荐 UTF-8 文件：

```powershell
.\Agent.cmd call pvz_place_plant --args-file action.json
```

参数必须从当前状态生成，不能复制旧日志地址。长时间分析/修改前保持原生暂停，UI 操作与 driver 不同时写入。

## 策略运行和暂停

```powershell
.\Agent.cmd play --mode 7 --speed 1
.\Agent.cmd pause
# 等日志 pause_requested、state/autoplay-session.json 记录退出，用户要求继续后：
.\Agent.cmd play --mode 7 --resume --speed 1
```

显式 mode 在主菜单启动目标关；已有同 mode 棋盘继续，其他棋盘保留并报错。成功后退出。mode0 只玩当前冒险一关。不指定 mode 时按 play-route.json 和现有 records 选择未完成的有限目标；全部已完成会直接结束，想重玩须明确指定 mode。不要测试未经验证的 11..15、36..50 等入口。

`pause` 写哨兵，driver 下一轮决策退出并在 finally 原生暂停；无 driver 时哨兵不会立即暂停游戏，直接 `Agent.cmd call pvz_pause`。`--resume` 清除哨兵，不能在用户尚未要求继续时使用。autoplay.lock 只能挡住同目录第二个 driver，不能替代唯一决策者约束。

不要 import normal_play.py。`--help` 安全退出；`--inspect-start` 会启动/选卡，`--retry` 会放弃当前棋盘；后者只用于明确要重开时。

## 失败复盘和流程交接

失败退出 3，写 failure_review_required、play-lessons.json 与 play-progress.jsonl。用 Skill 的 scripts/review_run.py 提取最后 waves/formation/nearest、阳光、卡组、轮次和推车。区分终局事件与根因，修改选卡、经济、位置或反应期限中的有证据部分，再重试；不无限循环重启。Root play-lessons.json 保留了历史可供 choose_deck 读取的条目，可能含过时结论；最终模式分支与 Skill 最终方案优先，新的复盘更新只在本地，提交时人工甄别。

退出 0 可能是 requested_mode_complete、all_finite_modes_completed，也可能是 shop_checkpoint 或 last_stand_setup_ready；检查最后事件和原生 records。退出 2 表示需处理的流程；异常非零需要诊断，不能当成游戏失败去乱重开。

商店购买仅在用户当前授权范围内，用现有金币。最终策略前提：9 槽，Gloom/Cattail/Winter/Twin 升级、First Aid、泳池/屋顶清理车；新档不具备时先调整，不能假设都已购买。Last Stand31 有 5 次原生 Start/Continue 按钮交接，MCP 未覆盖时可短暂 UI automation 后释放鼠标。未知 modal 先停；原生 pause dialog19 可恢复，dialog20 会加100阳光，不能作通用关对话。

## 存档与胜负核验

游戏实际存档通常是 `C:\ProgramData\PopCap Games\PlantsVsZombies\userdata`，不是 EXE 相邻 userdata。不要删除、导入或覆盖全局档来做常规测试，本源码仓库不附通关档。

```powershell
.\Agent.cmd verify-progress
.\Agent.cmd verify-progress --save-file 'C:\ProgramData\PopCap Games\PlantsVsZombies\userdata\user1.dat'
```

先确认当前用户名对应 userN.dat。比较 v12 profile 的100项记录与内存；Adventure 看 playthrough，mini16..35共20，有限 puzzle51..59/61..69共18，survival1..5目标5、6..10目标10。已有完成档只证明进度，不证明新 Agent 打赢。早期20冒险关用过旧快速完成脚本，无尽未解决，不扩大战果。历史摘要见 docs/historical-completion.json，原始大日志留在本地交付包，不在 Git。

## 维护

只修改源码仓库，暂停游戏后再改工具。`python scripts/run_checks.py` 检查语法与20个状态/路径 fixtures；`Agent.cmd tools` 检查实际 MCP 协议。新原生动作须在用户允许的可丢弃局面实测，源码检查通过不代表原生注入或整局策略已回归。

不要提交游戏、存档、bridge-session、配置、运行日志、node_modules、runtime 或交付ZIP。保留 LICENSE/NOTICE/THIRD-PARTY-NOTICES。更新验证范围时区分历史实战、当前源码检查与未执行的实验。
