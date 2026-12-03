# 证据、来源与适用范围

本技能从本次会话的原始日志、lessons、最终控制器和存档进度提炼。`evidence/completion-report.json`保留当时报告；其绝对路径/PID/时间只作历史溯源，不能作新环境配置。全量 `play-progress.jsonl` 留在维护者本地交付包，不提交 Git；仓库根 play-lessons.json 保留策略输入与历史条目。

最终原生记录：Adventure playthrough>=1；mini modes16..35共20；有限puzzle51..59/61..69共18；survival1..5均5，6..10均10。mode35记录2。最后RoofHard胜利2026-12-03T09:39:36，下一秒事件all_finite_modes_completed；时间为当时日志的机器时间，无时区标记，勿据此推算用户当地时间。磁盘v12 profile100项记录与游戏内存一致。

这些是“该档进度已完成”的证据。早期Adventure前20关使用过旧快速完成脚本；因此不构成50关空档全正常操作证明。旧脚本play_all.py未交付；最终控制器使用原生选卡、种植、铲子、收集、推进和过关转场，未通过写profile完成目标。

失败也是数据：NightHard两败后改密集Gloom/伞/Spike获胜，RoofHard两败后改早期DPS、Twin经济与专用即时策略获胜。FogHard首局中途针对冰车改进后胜。最终RoofHard随机组合未重现最坏巨人群，不泛化为任意随机局必胜。无尽mode70最高3，未完成高波数优化。

原始 `play-lessons.json` 有过时策略和旧verified_win=false；它是迭代史，最终方案以本skill、最后的代码、原生records和对应胜利事件综合判定。`curated-lessons.json`是面向检索的索引，不是新的实战证据。导入completed profile不能当作新agent的通关行为证明。

新环境验证：控制包 `Agent.cmd verify-progress --save-file <当前原生userN.dat>`，先确认当前用户名与文件对应；历史完成摘要对应user1；仓库不附该profile。文件v12头部4个little-endian int：version、level、money(十金币单位)、playthrough，offset16起100个int为模式记录。内存profile偏移4c/50/54/58。工具只读核验，禁止为了“通过”写记录。
