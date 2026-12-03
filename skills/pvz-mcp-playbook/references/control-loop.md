# 控制循环与生命周期

## 连接与起步

先读控制包 AGENT_GUIDE。`doctor` 检查文件与运行时，不要求游戏已打开；`tools` 返回实际 22 个工具；`pvz_status` 要求唯一匹配的运行中进程。无进程时 BACKEND_EXITED 加日志中的 “Open exactly one game matching PVZ_GAME_PATH” 表示启动/路径问题，不是应该重复发送的棋盘动作。

Native scene：1 主菜单，2 选卡，3 对局；4 可能是原生 game-over 对话合成场景，5/7/8 等过关边界由控制器 `prepare()` 处理。不要只凭场景数或进程退出断言胜利。状态中的 `pause_dialog`、`game_over_dialog`、`modal_count`、`chooser_ready` 同样重要。

基本循环：status → pause（有活动棋盘时）→ get_state → 选动作 → can_place/原生输入 → advance → 使用返回的暂停快照。普通操作示意：

```text
s = pvz_get_state()
epoch = s.board_epoch
card = 在 s.cards 中选择 occupied && ready && base_cost <= s.sun.stored 的卡
若 pvz_can_place(card_slot=card.slot,row=R,col=C,expected_board_epoch=epoch) 允许：
    pvz_place_plant(card_slot=card.slot,row=R,col=C,expected_board_epoch=epoch,
                    expected_cards_revision=新鲜传送带版本[仅传送带])
s = pvz_advance(duration_ms=250,expected_board_epoch=epoch)
```

具体返回字段/成功判定看实际 schema 和示例控制器，勿直接把伪代码当协议 JSON。推进后如果已转场，停止使用旧 epoch。

## 读取、坐标与层

- 行/列/卡槽 1-based；`z.x` 是原生像素位置，不是格子编号。不要只按 HP 排序，按到屋的时间、护甲、行火力和推车综合排序。
- 植物列表包含 Lily16、Pot33、Pumpkin30 等多个同格层。空位检测需排除底座和护甲，底座检查则必须包含它们。升级 Cattail 消耗 Lily。
- 排除 squished 植物和无头、phase1/2/3 的濒死僵尸，避免向已经死亡的单位继续浪费炸弹。
- HP、helmet_hp、shield_hp 分开；报纸破盾后加速，撑杆/跳跳/冰车不能按普通步行者模型估计。
- native `can_place` 检查就绪、占位和地形，不检查当前费用。水生/屋顶使用原生 CanPlantAt，不能用单一“格子空”规则。
- 铲子用 plant_id + row + col + epoch；修理坚果3/高坚果23/南瓜30直接同类补种。后端检验同 ID 血量上升也算成功，而非要求新 ID。

## 卡片与输入

传送带的 `cards_revision` 与 card_slot 必须一起新鲜；可见度不足20%的卡还不可用。每次使用后重新读卡片，不能把同一帧槽位映射用于下一张。金币种包 coin type16 必须 `use_seed_packet`；它不是普通阳光。先执行拾取/种包动作后重新判断，避免多推进一轮错过火线。

屋顶 `Pot + Cherry/Jalapeno/Squash` 应在暂停期间连续原生点击完成，不在两动作中间 advance。检查已经部署但尚未爆炸的即时植物，防止叠炸同一目标。Jalapeno 是种子 type20；下面的原生 dialog20 是不同枚举。

原生 pause dialog19 可按后端逻辑清理再 resume。不要通过调用别的对话编号“试一试”：dialog20 有加100阳光副作用。未知 modal 暂停检查。`pvz_resume` **没有** expected_board_epoch 字段；错误地附带此字段会被 schema 拒绝。恢复时只发送实际支持的参数。

## 停止、恢复与重试

控制包 `Agent.cmd pause` 写本地哨兵；当前 autoplay 在下次循环退出并在 finally 暂停棋盘。先等待对应子进程退出，再交给 UI 或改代码。没有 autoplay 时哨兵不会立刻暂停游戏，要直接调用 `pvz_pause`。

恢复用 `Agent.cmd play --resume`；读取当前棋盘而不是从日志重建实体地址。`--mode N` 在主菜单启动该模式，已有同模式棋盘则继续；其他模式的棋盘报错保留。`--retry` 明确放弃当前棋盘。`--inspect-start` 会启动/选卡后暂停，不是只读检查。

不带 --mode 会按原生完成进度选择未完成模式；一个已完成档会直接退出。退出0也可能是 shop_checkpoint 或 last_stand_setup_ready，必须检查最后事件。退出2是需要处理的流程，退出3是失败；RuntimeError 是工具问题，先查 stderr。

模式31的 Start/Continue 原生 UI 仍需 agent 点击，最多5轮；setup_ready 是交接点，不是胜利。商店不由通用 autoplay 自动购买；用户授权后按余额与下一关需要购买，记录价格及余额变化。
