# Agent 接手说明

把整个 pvz-mcp-playbook 放入当前 Agent 的 skills 目录，或先读取 SKILL.md。Codex 默认技能目录通常为 ~/.codex/skills。技能本身不带游戏或 Node/Python 依赖。

实际控制时，先读 pvz-mcp-agent 根 README 与 AGENT_GUIDE.md，安装 Node/Python 与 npm ci 依赖。游戏本体由根 README 的百度网盘单独提供，不在 Git 中；按其中同级 pvz-game-runtime 布局放置，或 configure 指定实际 EXE。技能安装目录无需与仓库相邻。

可复制给新 Agent：

> 阅读本 Skill 的 SKILL.md 和控制器仓库的 AGENT_GUIDE.md，运行 doctor、tools/list 和 status。保留已有棋盘，按我指定模式与速度游玩；失败后读取 failure_review_required 和近期 waves，分析原因、更新方案再重试。优先最终方案，历史 lessons 只作迭代证据，不把导入进度当成你的胜利。

详细策略按 SKILL.md 路由阅读，不必一次加载全部。scripts/review_run.py 只分析传入日志，不启动游戏、不改存档；完整历史日志留在维护者本地，仓库只附精简摘要和 curated-lessons.json。产生新日志后可直接运行脚本分析。

代码与文本采用 GPL-3.0-only，保留来源和局限；修改后写明自己的验证范围。
