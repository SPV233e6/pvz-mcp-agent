# 证据、来源与适用范围

本技能从本次会话的原始日志、lessons、最终控制器和存档进度提炼。`evidence/completion-report.json`保留当时报告；其绝对路径/PID/时间只作历史溯源，不能作新环境配置。全量 `play-progress.jsonl` 留在维护者本地交付包，不提交 Git；仓库根 play-lessons.json 保留策略输入与历史条目。

| 游戏内记录 | 核对结果 |
| --- | --- |
| 冒险 | 已完成一周目（`playthrough >= 1`）。 |
| 迷你游戏 | 模式 16–35 全部完成，共 20 关。僵王关（35）记录为 2 胜。 |
| 有限益智 | 模式 51–59、61–69 全部完成，共 18 关。 |
| 有限生存 | 普通（1–5）每关 5 旗，困难（6–10）每关 10 旗。 |

日志在 `2026-12-03T09:39:36` 记录了屋顶困难的胜利，一秒后记录了 `all_finite_modes_completed`。时间来自运行游戏的机器，日志没有标注时区。磁盘上 v12 存档的 100 项模式记录与游戏内存一致。

这些是“该档进度已完成”的证据。早期Adventure前20关使用过旧快速完成脚本；因此不构成50关空档全正常操作证明。旧脚本play_all.py未交付；最终控制器使用原生选卡、种植、铲子、收集、推进和过关转场，未通过写profile完成目标。

失败也是数据：NightHard两败后改密集Gloom/伞/Spike获胜，RoofHard两败后改早期DPS、Twin经济与专用即时策略获胜。FogHard首局中途针对冰车改进后胜。最终RoofHard随机组合未重现最坏巨人群，不泛化为任意随机局必胜。无尽mode70最高3，未完成高波数优化。

原始 `play-lessons.json` 有过时策略和旧verified_win=false；它是迭代史，最终方案以本skill、最后的代码、原生records和对应胜利事件综合判定。`curated-lessons.json`是面向检索的索引，不是新的实战证据。导入completed profile不能当作新agent的通关行为证明。

新环境验证：控制包 `Agent.cmd verify-progress --save-file <当前原生userN.dat>`，先确认当前用户名与文件对应；历史完成摘要对应user1；仓库不附该profile。文件v12头部4个little-endian int：version、level、money(十金币单位)、playthrough，offset16起100个int为模式记录。内存profile偏移4c/50/54/58。工具只读核验，禁止为了“通过”写记录。
