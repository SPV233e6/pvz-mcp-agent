# 工程优化与原生适配

## 构建边界

游戏为中文GOTY，PE版本1.2.0.1073，内部常见标识1.1.0.1056，时间戳4c563de1。实测EXE SHA256为 `c04c524c6a3720bce00b7f2900c61d5810534dabf9926641c12921f53ac29f8d`。上游常见e151…构建地址不一样；“版本相同即可”的下载要求不意味着可以对其他字节布局使用这些内存地址。根 README 网盘单独提供实测版本，hash guard需保留；移植其他构建要重新验证地址。

上游 commit d0029b16d8adddad49d1a93ffe3f93737a297132，GPL-3.0-only。源码仓库保留来源与许可证，运行时通过本地安装提供。`legacy_native.py`负责本构建原生派发，`state.py`读状态，`mcp-server.mjs`选择backend/工具白名单，`normal_play.py`做策略。以本包AGENT_GUIDE为运行入口；上游README描述的是另一个构建和更大的API集合。

## 本轮性能改进

复用 `advance` 返回的暂停快照，避免每圈再 get_state；任何工具调用会使快照缓存失效。低危局本次约减少160–200次读取/15秒，具体机器和局面不同。记录 performance_sample 的 calls、can_place、seconds、snapshot_cache_hits，而不是只看感觉。

种植前本地过滤：就绪、费用、地形、同格层与当前目标；只对少量候选调用native can_place。危机缩短游戏步长，不靠频繁截图争夺鼠标。保留错误日志，防止不断写巨大完整快照；完整state只在关键边界或失败记录，wave记录紧凑formation/nearest。

## 3倍速的正确实现

原生加速包裹完整 `LawnApp::UpdateFrames`，地址475350，vtable72cb80+20；循环间检查scene3、同一board、无modal。不能只重复Board update，也不能直接启用游戏全局fast flag。Board vtable725a30+58原函数42bc10；app frame计数+4b4，**不是+514**；slow7794e2与fast7794e3维持0。派发点5cfd3d原字节8b55fc8b02；16KB mailbox，command+1024，speed+8，stub+8192。以上仅供维护该精确构建，不是其他版本的复制粘贴脚本。

保存/复用桥接收据前核对PID属于配置路径、exe hash、当前进程生命周期。新进程不能沿用旧 `bridge-session-*.json`；源码仓库不提交进程收据。不要删除正在运行原进程的收据后再次盲装hook；先理解现有桥状态。

## 修复过的易错点

- 原生收集金币/阳光，不改44c5f2处75为EB；那样会破坏SmallSun的分支语义。
- 清理pause dialog19并resume；gameover17与continue8走各自原生处理。dialog20会加100Sun，不能拿它当通用关对话。
- FirstAid同ID血量提升应认定成功，避免误报“未创建植物”。
- `pvz_resume`传expected_board_epoch会被schema拒绝，已经修正；写新客户端照tools/list。
- 传送带隐藏卡/槽位版本、SlotMachine coin16、Aquarium原生activate_card、Pogo不能在蹦跳时冻结，均是模式语义，不能用统一“普通种卡”覆盖。

## 修改与验证

先暂停并等唯一策略进程退出；修改后运行 python scripts/run_checks.py 检查语法与 state/conveyor/portability fixtures。真正受影响的原生动作要在可丢弃的局面中验证，核对阳光/卡冷却/同格层/副作用。状态fixture通过不代表原生hook或整局策略通过。保留失败证据，更新provenance/验证记录，不虚构新完整通关结果。
