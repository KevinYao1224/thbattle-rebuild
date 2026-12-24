# Python 对局引擎与运行断点

基线：[`feisuzhu/thbattle` 的 Python master，a33993aa](https://github.com/feisuzhu/thbattle/tree/a33993aaf2919775f3a8c4332c7645516d806584)。本页路径均相对上游。只读源码和测试，不将静态推断当成运行日志。核心结论：**客户端缺失、环境不能按脚本复建、规则本身存在失败分支是三件不同的事**。应先让规则能在固定输入下独立执行，再恢复网络和展示。

## “跑不起来”要按入口区分

| 层级 | 上游证据 | 可据此判断什么 |
|---|---|---|
| 面向玩家的入口 | `README.md:6-9`、`AGENTS.md:1-3`、`src/client/parts/gate.py:33-110`、`src/client/parts/game.py:83-96,216-230` | 完整商业插件客户端未开源。这里的 Python client 是会话、镜像规则和外部界面桥。收到开局只构建数据，仍需调用者启动 runner、接管输入。起一个服务端进程不等于能玩。 |
| 环境 | `src/pyproject.toml:1-30`、`backend/pyproject.toml:1-40`、`Dockerfile:42-64`、`debug-run:1-6`、`src/start_server.py:35-81` | 对局包声明 Python ≥3.10，后端 ≥3.12，提交的是 uv 锁；Docker 仍复制不存在的 Poetry 锁，开发脚本混用 PDM、类 Unix 路径和固定延时。旧服务器还启动调试控制台；不宜原样部署。不能由此推出纯 Python 规则全部失效。 |
| 联机依赖 | `src/server/parts/auth.py:60-105`、`src/server/parts/room.py:513-516`、`src/server/parts/game.py:116-142` | 登录、分配房间号、归档/奖励/排名皆跨 GraphQL。进程存活不代表开房或结算可用。真实库存接口和测试替身不一致，见 [服务审计](services.md)。 |
| 对局本体 | `src/thb/thbkof.py:136-184,207-224`、`src/thb/inputlets.py:289-313`、`src/thb/thbrole.py:382-410,488-498` | 即使绕过服务，KOF 公池标记仍会使私人首发解析失败，后处理早于兜底访问空对象；回合计数误用席号。身份卡缩短参赛名单。详见[模式审计](modes.md)。这些是具体路径，不是所有模式开局必崩的结论。 |
| 状态与回放 | `src/thb/meta/view.py:162-194`、`src/thb/mode.py:67-68`、`src/client/parts/replay.py:37-75` | 部分模式没有实现身份面板接口；客户端回放依赖当前 Core 不提供的字段和方法。既不能把状态投影故障算作纯规则失败，也不能用能建房证明回放可用。 |

`src/` 的 229 个和 `backend/` 的 108 个 Python 文件都能由静态语法树解析。两棵目录未见未合并冲突标记。这里的主要冲突是**实际调用合同、触发顺序和规则描述**不一致。没有导入模块、启动服务器或恢复生产配置，不能据此断言某台机器的唯一故障原因。

## 从登录到结算：两层事件系统

```mermaid
sequenceDiagram
    participant C as Python 会话端
    participant S as 对局节点
    participant B as Django 后端
    C->>S: 连接、认证
    S->>B: 查玩家与权限
    C->>S: 建房、入座、准备
    S->>B: 分配房间 ID（建房时）
    S-->>C: GameStarted（不自动开跑）
    Note over C,S: 各自执行相同模式的 Bootstrap
    loop 每次选择和揭示
        C->>S: 带同步号的输入
        S-->>C: 输入结果、定向揭示
    end
    S->>B: 归档、奖励、排名
    B-->>S: 结算应答
    S-->>C: GameEnded
```

- **进程与服务事件。** `src/core.py:23-100` 的 `CoreRunner` 管理 greenlet 任务、错误和结束；`src/server/core.py:122-182` 装配 auth、lobby、room、game、matching、observe、invite、item、contest、管理及外围组件。消息类名是协议 `op`，由装饰器登记；传输是 TCP + MessagePack，批量再 zlib 压缩（`src/wire/msg.py:27-67`、`src/endpoint.py:36-68,92-169`）。改类名不是纯内部重构。
- **会话状态。** 典型路径 `initial → connected → authed → lobby → room → ready → game → finishing → lobby`；观战和离开走旁路。FSM 只验证目标名在集合内，不验证全部边。普通订阅者以注册点的文件路径和行号算优先级，显式优先级例外；事件的前一个返回值交给后一个。不能把当前机器碰巧的调用顺序视为跨环境合同（`src/utils/events.py:39-109`、`src/server/parts/lobby.py:41-89`）。房间满员就绪才建 runner，崩溃和正常返回都发结束事件；需另查中止和崩溃标志（`src/server/parts/room.py:118-147,279-316,394-443`）。
- **对局事件。** `Game.process_action` 直接嵌套执行；`GameViralContext.game` 取当前 greenlet 上下文，不是普通可独立调用的对象。元类会冻结类上的列表/集合为元组、改写方法名。状态散在 `Game`、玩家、角色、处理器、动作栈和各 Part 关联字典；不能只序列化玩家表当作完整存档（`src/game/base.py:41-54,151-204`、`src/server/parts/game.py:35-58`）。

## 一次动作真正发生了什么

| 窗口 | 何时发生、不能假定什么 |
|---|---|
| `can_fire` | 先 `is_valid`，再 `action_shootdown`，拒绝对象的布尔值为假。结束、已完成、已取消/无效、首验失败均可提前返回，不保证有 done。合法性可由 UI、输入后处理、外层及子动作重复查询，不应在这里扣费。 |
| `action_before` | 允许插入新动作、取消或改变动作；之后重验。取消与重验失败可以走到 `action_done` 而没有 `action_after`；收到 done 事件不等于 `action.done` 标志为真。 |
| `action_apply` | 在当前动作压栈前发出；监听看到的是父栈。此时可直接抛 `GameEnded`，因此末次击坠未必有死亡清理。 |
| 动作体 | 同时压入动作栈和混合栈；后者还包含事件处理器。`InterruptActionFlow` 逐层展开到指定动作，命中时取失败值；`finally` 弹栈不等于撤销已经改变的牌区。异常穿透的内层不保证收到尾事件。 |
| `action_after` / `action_done` | 正常离开动作体后已弹栈；即使返回假也可以发 after，处理器可再改结果。外层发动成功、子效果成功、实际命中和伤害量必须分别记录。 |

证据：`src/game/base.py:224-292,354-357,501-552,586-622`、`src/thb/actions.py:736-854`。`PlayerTurn` 维护可插入/移除的阶段队列：准备、判定、摸牌、出牌、弃牌、结束；回合计数按角色递增，退出时只清该角色当前计数的 `ttags`。按阶段、自己回合、整轮、整局限次不能共用一套重置逻辑（`src/thb/actions.py:34-43,1221-1256`）。

**时序并非固定优先级表。** 32 个 `@register_eh` 声明、当前模式的 `game_ehs`、在场角色的监听构成候选集合。分组仲裁、按名字去重，依赖只保留当前域里存在的名字；按类名排序后拓扑推进，有环会报错。临时监听优先；取消只停止当前组的遍历。换将重建 dispatcher 会丢掉未重新挂载的订阅。见 `src/thb/mode.py:22-31`、`src/game/base.py:381-429,466-490,523-546`。索引列出 [10 条找不到目标类的顺序约束](catalog.md#事件顺序缺口)，不能按名字相近擅自替换，例如 `AttackCardHandler` 可能指射程或干劲。先用具体同时触发的局面定先后，跨组、跨事件不能靠改名修复。

## 输入、信息隔离和重放

1. `src/server/base.py:119-259` 与 `src/client/base.py:119-248` 均按参与实体复制 Inputlet，分配同步号。单人 `single`、收齐 `all`、首个非 `None` 的 `any` 不是同一选择语义；`False` 不等于未提交。服务端按完成顺序处理，`any` 暂缓广播再补其余空结果，`all` 可逐人广播但按原顺序返回。超时依然走 `parse(None)` 和后处理；空值可能变为合法默认值。若改为座次优先、或让并发玩家提前看到他人选择，都是玩法变化。
2. `src/thb/inputlets.py:54-149` 的选择数据是技能下标、同步牌号、有序座位下标、参数。展示桥接还支持技能名和玩家 ID，不要混同。外层再做材料、技能、目标、距离、子动作校验；`ask_for_action` 存在先揭示后检查的路径。成功选择后牌可暂离原区，`LaunchCard` 最终清理，移牌事务退出即使有异常也可能提交（`src/thb/actions.py:74-157,265-363,753-812`）。拒绝输入应单独对照支付、信息和区域三项。
3. `src/server/base.py:264-293` 对指定玩家发 `Sync`，`src/client/base.py:29-61` 仅本人读取，其他人也推进同一计数；牌洗后重新编号且他人持占位符。服务端按局保存随机种子，客户端不是简单复用同一全局种子，而是消费同步事件。一个分支少一次揭示就可能让之后双方等不同标签。`GameData` 按 tag 去重并缓存；五秒是唤醒间隔而非总截止期（`src/game/base.py:647-683,789-907`）。
4. **旁观不是公开视角。** 观察端以被观察者为 `me`，转发其数据但不能替其提交。重连应重建同等授权的投影，而非发全量牌局。`src/server/parts/observe.py:122-196`、`src/client/parts/game.py:83-114`、`src/client/base.py:159-200`。
5. **接管不等于断线重连。** 同账号旧连接仍在时，`pivot_to` 复制关联数据，服务器重发加入、启动和该席已发送包；现有测试只覆盖第二连接挤入。已断开的路径会从在线表移除；`dropped_users` 有读取和清理，未见配套写入。`client_dropped` 的房间和大厅回调还会受顺序影响：若先转 `leaving`，房间按原状态的清理条件可能不再成立。需独立测试真实断线后再登录、等输入中掉线、主动退场、最后一人离开。证据：`src/server/endpoint.py:44-94`、`src/server/parts/lobby.py:30-38,81-95,117-149`、`src/server/parts/room.py:143-163`、`src/server/parts/game.py:84-104,293-306`、`src/tests/e2e/test_room.py:83-114`。
6. **三种档分开。** 服务端全局归档、客户端个人档和历史转换工具不是同一种格式。`Replay.dumps` 用 `core.warpgate`（当前客户端 Core 未装配）；`loads` 仍传旧 `encoding` 参数；`start_replay` 调 `create_game`，实际 Part 提供的是 `_make_game` 并另需绑定玩家、视角和启动。仅改函数名不能恢复协议。见 `src/client/parts/replay.py:37-75`、`src/client/core.py:128-172`、`src/client/parts/game.py:83-95,168-230`、`src/pyproject.toml:9-15`。`src/settings.py:4-5` 的版本常量与快照日期也不一致；后续另存规则版本、输入顺序、超时/离开等外部事件及每视角检查点，不发布真实牌局。

## 现有证据强度

- `src/tests` 静态计 30 个 test 前缀函数/方法：15 个在 e2e 之外，10 个普通 e2e、5 个 fuzz。`src/pytest.ini:1-2` 默认不递归 fuzz。`backend` 另有 49 个声明。不是通过数，亦不是覆盖率。
- `src/tests/conftest.py:1-19` 全局 patch gevent、替换 pytest 私有格式器、注入 Unit 模式并禁节流。`src/tests/e2e/mock.py:66-102` 使用回环 TCP 与服务替身，不能证明真实后端一致。判定测试主要验证继承、监听和仲裁器绑定，Meta 测试遍历已注册角色构造视图；都不足以证明实际结算（`src/tests/test_fatetell_result.py:15-41`、`src/tests/test_meta.py:15-28`）。
- `src/thb/bot.py:22-46,92-168` 仍调用展示翻译器并使用全局随机；`src/thb/meta/translator.py:133-149,262-280` 缓存上一次状态且依赖客户端投影。fuzz 使用活动流量监测卡死，不等于相同输入可复盘或保证正确胜者。应先用有界、可解释的场景，再让随机测试负责扩展边界。

下一步见[工程任务与验收](../work/plan.md)。
