# PvZ MCP Playbook

从原生 MCP 游玩与多轮失败复盘中提炼的 Agent Skill。入口是 [SKILL.md](SKILL.md)，接手说明是 [AGENT_GUIDE.md](AGENT_GUIDE.md)，细分模式按入口路由加载。

本 Skill 存放于控制器仓库 [pvz-mcp-agent](https://github.com/SPV233e6/pvz-mcp-agent) 的 `skills/` 目录下。使用时可将整个 `pvz-mcp-playbook` 文件夹复制到 Agent 对应的技能目录中。

若所用 Agent 客户端不支持自动技能发现机制，直接引导其先读取 `SKILL.md` 即可。实际操控游戏必须配合本仓库提供的 MCP 服务以及单独下载的合法游戏本体，具体的百度网盘下载链接、目录摆放结构及环境依赖安装步骤请参见控制器仓库根目录下的 `README.md`。

默认游戏速度为 1 倍。历史对局曾按用户要求使用 3 倍速，新任务按当前用户的要求设置。冒险前 20 关使用过旧的快速完成脚本，无尽模式也尚未攻克。历史存档的验证范围见 `references/evidence.md`。

GPL-3.0-only；游戏权利不包含在 Skill 许可内。
