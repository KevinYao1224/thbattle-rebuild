# THBattle · Python 规则研究与重建工作区

本仓库用于整理[东方符斗祭 Python 版](https://github.com/feisuzhu/thbattle/tree/a33993aaf2919775f3a8c4332c7645516d806584)的规则、设计分歧和回归证据，维护后续新代码及 agent 协作流程。**当前是静态分析基线，不是可运行的游戏发行版。** 不含前端、游戏素材或上游源码副本。

建议先做能复盘的无界面对局，而不是先恢复生产部署。上游缺少完整游戏客户端；旧部署依赖、KOF 首发选择、身份卡开局和回放接口又各有独立断点。直接照搬实现会保留错误，只照展示文案重写则会丢掉关键时序。遇到矛盾，由人类裁决。

## 从这里开始

| 想解决的问题 | 入口 |
|---|---|
| 现在为何不能直接玩，服务与规则如何协作？ | [启动、引擎、双端同步与回放](analysis/engine.md) |
| 有哪些内容？哪些是变体或未启用设计？ | [自动生成的源码索引](analysis/catalog.md)：5 个正式模式、61 个角色类（59 个登记）、45 种实体牌；标准 156 张，KOF 104 张。 |
| 开局、胜负、退场、选将和道具怎样运作？ | [逐模式审计](analysis/modes.md) |
| 用牌、响应、判定、装备、濒死有哪些例外？ | [卡牌与结算](analysis/cards.md) |
| 哪些技能的文案、实际作用域和触发顺序冲突？ | [角色与联动](analysis/characters.md) |
| 哪些外部服务需要替换或单独恢复？ | [后端、部署与历史工具](analysis/services.md) |
| 哪些问题不能由开发者擅自修定？ | [人类裁决队列](decisions/README.md) · [提交裁决申请](https://github.com/KevinYao1224/thbattle-rebuild/issues/new?template=ruling.yml) |
| 下一步如何参与？ | [修复优先级与验收路线](work/plan.md) · [Agent 协作约定](AGENTS.md) |

## 本地复核

需要 Git、Python 3.12+，分析工具只用标准库。在本仓库根目录执行，第二条指向包含 [upstream.sha](upstream.sha) 指定提交的上游 Git 仓库：

```sh
python -m unittest discover -s tests -v
python -m src.catalog ../thbattle
```

若尚无参考副本，可先执行 `git clone --filter=blob:none --no-checkout --single-branch --branch master https://github.com/feisuzhu/thbattle.git ../thbattle`。部分克隆首次访问可能需要联网。工具用 `git archive` 读取固定提交的 `src/` 和 `backend/`，不导入上游、不读取其未提交改动，也不切换分支。默认比对已提交索引；审查生成器变动后才用 `python -m src.catalog ../thbattle --write` 更新。

CI 运行本仓库工具测试并重新计算索引，不运行上游游戏或访问业务服务。索引反映静态声明，不代表角色均可入场、技能均有效或原有测试均通过。专题中 `src/…:行号` 等证据指向上游固定提交，而不是本仓库同名路径。

## 来源与使用边界

非官方项目。上游作者及贡献者见 [feisuzhu/thbattle](https://github.com/feisuzhu/thbattle)。[上游说明](https://github.com/feisuzhu/thbattle/blob/a33993aaf2919775f3a8c4332c7645516d806584/README.md)与 [LICENSE](https://github.com/feisuzhu/thbattle/blob/a33993aaf2919775f3a8c4332c7645516d806584/LICENSE) 指向 GPLv3，两份 Python 项目元数据标注 `GPL-3.0+`。如迁入上游代码，须按具体文件核对授权、保留声明并履行适用的源码与许可义务。代码许可不能代替角色、美术、声音、商标或商业插件的授权。当前只发布分析、定位索引和独立工具，未替权利人授予其他许可。
