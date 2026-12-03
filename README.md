# PvZ MCP Agent

基于 [ZhangAo1999/pvz-mcp](https://github.com/ZhangAo1999/pvz-mcp) 的 Windows 中文 GOTY 原生 MCP 控制与实战优化版。包含自动游玩控制器、失败复盘、性能优化，以及可直接交给其他 Agent 使用的 Skill。

**游戏本体不提交到本仓库，由网盘单独提供。** Git 中只保留当前控制源码、依赖清单、必要测试、说明文档和学习成果；不包含游戏资源、存档、安装器、运行时二进制或历史运行日志。

## 游戏本体下载与放置

文件：`PlantsVsZombies-GOTY.zip`

百度网盘：[下载游戏本体](https://pan.baidu.com/s/1o7iG3JojinyY1g6GTeCsYw?pwd=nt39)

提取码：**`nt39`**

下载后单独解压游戏，推荐与仓库按以下结构摆放：

```text
D:\Games\
├─ pvz-mcp-agent\                    # git clone 得到的本仓库
│  ├─ Agent.cmd
│  ├─ agent_cli.py
│  └─ skills\pvz-mcp-playbook\SKILL.md
└─ pvz-game-runtime\                 # 自行创建，用于存放网盘内容
   └─ PlantsVsZombies-GOTY\
      ├─ PlantsVsZombies.exe
      ├─ main.pak
      ├─ bass.dll
      └─ reanim\
```

`pvz-game-runtime` 与 `pvz-mcp-agent` 是同级目录，**不把游戏复制进源码仓库**。若 ZIP 已包含 `PlantsVsZombies-GOTY` 顶层目录，将它解压到 `pvz-game-runtime` 即可；若直接解出 EXE 和资源，则将这些文件放入 `pvz-game-runtime\PlantsVsZombies-GOTY`。保留全部资源，避免额外套一层同名目录。

默认配置会查找上图中的 EXE。游戏也可以放在其他位置，只需配置真实 EXE 路径：

```powershell
.\Agent.cmd configure --game 'D:\My Games\PlantsVsZombies-GOTY\PlantsVsZombies.exe'
```

仅适配实测中文 GOTY 构建：EXE 版本 `1.2.0.1073`（内部标识 `1.1.0.1056`），SHA-256：

```text
c04c524c6a3720bce00b7f2900c61d5810534dabf9926641c12921f53ac29f8d
```

`doctor` 会校验实际 EXE。相同版本号也可能有不同地址布局，因此原生内存适配保留精确构建校验；不要删除校验去强行附加其他版本。游戏资源的权利属于原权利人，不受本仓库 GPL 许可覆盖。

## 从源码启动

需要 Windows x64、可在终端运行的 Python 3.8+ x64 和 Node.js >=20.3。Python 侧只使用标准库；本次源码检查使用 Python 3.13.17 / Node 24.22.3，历史离线实战使用 Python 3.8.6 / Node 24.19.0。

```powershell
git clone https://github.com/SPV233e6/pvz-mcp-agent.git
cd pvz-mcp-agent
npm.cmd ci --ignore-scripts
# 使用上面的推荐摆放位置：
.\Agent.cmd configure
.\Agent.cmd doctor
# 打开配置对应的 PlantsVsZombies.exe，点击标题画面的开始按钮进入主菜单（scene=1）：
.\Agent.cmd tools
.\Agent.cmd call pvz_status
```

若 Python 不在 PATH，可设置 `$env:PVZ_PYTHON='C:\完整路径\python.exe'`；Node 可通过 `PVZ_NODE` 指定。可选本地离线运行时放在 `runtime/python/python.exe` 和 `runtime/node/node.exe`，它们不会提交到 Git。无需全局安装 MCP 包，`npm ci` 根据锁文件安装本地依赖。

## 交给 Agent 使用

先让 Agent 阅读 [AGENT_GUIDE.md](AGENT_GUIDE.md) 和 [Skill 入口](skills/pvz-mcp-playbook/SKILL.md)。支持 Skill 发现的客户端可将整个 `skills/pvz-mcp-playbook` 复制到其技能目录；Codex 通常为 `~/.codex/skills/`。Skill 位置不影响控制器的游戏路径配置。

在未安装过此 Skill 的机器上，可从仓库根目录执行以下 PowerShell 命令。新开 Agent 会话后用 `$pvz-mcp-playbook` 调用；也可以让 Agent 直接读取仓库中的 SKILL.md。

```powershell
$skillRoot = if ($env:CODEX_HOME) { Join-Path $env:CODEX_HOME 'skills' } else { Join-Path $HOME '.codex/skills' }
New-Item -ItemType Directory -Force $skillRoot | Out-Null
Copy-Item -LiteralPath '.\skills\pvz-mcp-playbook' -Destination $skillRoot -Recurse
```

可直接交给 Agent：

> 阅读 AGENT_GUIDE.md 与 skills/pvz-mcp-playbook/SKILL.md。先执行 doctor、tools/list 和 status，保留已有棋盘；按我指定的模式和速度操作。只读相关模式参考，采用最终验证方案。失败后读取日志、分析原因、修改方案再重试。不要把已有或导入存档中的完成记录当成你新打赢的证明。

接入 MCP：`Agent.cmd configure` 生成本机 `mcp-config.json`，将其中 `mcpServers` 配置合并到你的 MCP 客户端。入口为 `launch-mcp.mjs`，使用 stdio；重新移动仓库后重新 configure。

```powershell
# 在主菜单显式玩一关僵王；3倍速仅为示例，默认1倍：
.\Agent.cmd play --mode 35 --speed 3
# 请求策略暂停并退出，保留棋盘：
.\Agent.cmd pause
# 用户要求继续后，再运行：
.\Agent.cmd play --mode 35 --resume --speed 3
```

只运行一个决策者。MCP 通常无需占用鼠标；商店和未覆盖菜单可由 Agent 临时使用 UI automation。`--retry` 会放弃当前棋盘；`--inspect-start` 会启动/选卡，不是只读检查。`normal_play.py` 是 CLI，不能通过 import 查阅函数。

## 已积累的成果与边界

- 完成档原生记录：冒险一周目、20 个迷你、18 个有限益智、10 个有限生存；普通生存 5 旗、困难 10 旗。僵王共 2 胜。
- 黑夜困难：导流方向、密集忧郁菇、后排防投手；浓雾困难：水路与地面协同、针对冰车补强；屋顶困难：早期输出、双子经济与专用即时卡应急。
- 原生状态快照复用、传送带卡槽版本、阳光费用检查、First Aid 修复、冰火反制与失败记录等经验，见 [模式策略](skills/pvz-mcp-playbook/references/survival.md) 与 [工程参考](skills/pvz-mcp-playbook/references/engineering.md)。

早期冒险前 20 关曾使用旧快速完成脚本；本仓库不包含该脚本，也不声称全新存档 50 关全程正常无人值守已验证。最终生存策略依赖 9 卡槽及已购升级。无尽模式未解决。完整进度证明与新一轮实际获胜是两件事；详见 [验证范围](docs/VALIDATION.md)。

## 维护与文件布局

```text
app/                         原生适配、状态解码及 MCP 服务
agent_cli.py / Agent.cmd      配置、检查、调用、策略与暂停入口
normal_play.py               实战策略驾驶器
launch-mcp.mjs / MCP.cmd      stdio MCP 入口
scripts/                     公共运行逻辑与检查脚本
skills/pvz-mcp-playbook/      可复用 Skill 与按模式拆分的最终复盘
docs/                        当前工具 schema、来源及验证范围
tests/                       状态、传送带与源码路径测试
```

```powershell
python scripts/run_checks.py
# 或 npm.cmd test
```

检查不启动游戏、不重开关卡、不导入存档。Git 忽略本地配置、游戏资源、存档、收据、日志、压缩包、node_modules 和 runtime。历史完整离线交付包由维护者本地保留，不上传到源码仓库。

## 来源与许可

上游基础 commit：`d0029b16d8adddad49d1a93ffe3f93737a297132`。保留上游版权、[LICENSE](LICENSE)、[NOTICE](NOTICE) 和 [第三方许可说明](THIRD-PARTY-NOTICES.txt)；本仓库代码及 Skill 以 GPL-3.0-only 分发。修改来源与实战验证边界见 [docs/VALIDATION.md](docs/VALIDATION.md) 和 [provenance.json](provenance.json)。
