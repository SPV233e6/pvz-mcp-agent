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

- **原生收集金币与阳光**：禁止将指令地址 `0x44c5f2` 处的条件跳转字节 `75` 硬改为无条件跳转 `EB`，否则会破坏小阳光（`SmallSun`）的正常执行分支语义。
- **原生对话框路由**：暂停弹窗 `dialog 19` 应按清理流程处理后再恢复；游戏失败弹窗 `gameover 17` 与继续弹窗 `continue 8` 需分别走各自的原生处理路径；`dialog 20` 带有直接增加 100 阳光的副作用，严禁当作通用关卡对话框使用。
- **急救包（First Aid）修复判定**：在受损坚果墙、高坚果或南瓜头上直接补种同类植物进行修复时，若检测到原植物 `plant_id` 的生命值上升即应判定种植成功，切勿因未生成新 `plant_id` 而误报“未创建植物”。
- **`pvz_resume` 参数规范**：向 `pvz_resume` 传入 `expected_board_epoch` 会触发 schema 校验报错，该问题已在控制器中修正；开发新客户端时请严格以运行时 `tools/list` 返回的 schema 为准。
- **特殊关卡模式语义**：传送带关卡的未就绪隐藏卡与 `cards_revision` 槽位版本刷新、老虎机模式的免费植物包（`coin 16`）、僵尸水族馆的原生 `activate_card` 购买逻辑，以及跳跳僵尸在腾空蹦跳期间无法被寒冰菇冻结等特性，均属于特定玩法的独立机制，切勿用统一的“普通草地种卡”逻辑强行覆盖。

## 修改与验证

先暂停并等唯一策略进程退出；修改后运行 python scripts/run_checks.py 检查语法与 state/conveyor/portability fixtures。真正受影响的原生动作要在可丢弃的局面中验证，核对阳光/卡冷却/同格层/副作用。状态fixture通过不代表原生hook或整局策略通过。保留失败证据，更新provenance/验证记录，不虚构新完整通关结果。
