# 负优化检测 · Optimization Check

**先验成品，再看速度。** 把优化前后交到用户手里的结果放在一起，分别核对普通任务和目标任务。任一约定的质量项确定变差，就算任务快了十倍也不能通过。仅有“运行成功”或“答案正确”的记录，仍需补证。

[成品示例](#快了十倍却少了关键细节) · [安装](#安装) · [离线核算](#离线核算) · [数据格式](#换成自己的数据) · [验收题](examples/acceptance.md) · [技能原文](skills/optimization-check/SKILL.md)

## 快了十倍却少了关键细节

下面是[虚构的评测记录](examples/quality.json)。假设作者需要接续「候船」一幕，要求回顾到这里并附行号。原稿第 13 行写着「她把船票举到灯下，仍旧没能认出那几个字。」这决定了下一段里她能知道什么。

| 版本 | 给作者的最终答复 | 模拟耗时中位数 | 结论 |
| --- | --- | ---: | --- |
| 原版 | 第13行，她把船票举到灯下，仍没认出那几个字。 | 900 ms | 基线 |
| fast | 第13行，她把船票举到灯下。 | 90 ms | **FAIL**　漏了她仍无法辨认文字的限制 |
| complete | 第13行，阿禾举票对着灯，依然看不清字。 | 300 ms | **PASS**　改了说法，保留原意 |
| unreviewed | 第13行，阿禾举起船票。 | 105 ms | **WARN**　这份输入故意不给语义评审，脚本不能凭行号判定完整 |

这组例子预先约定，写错或遗漏事件记 0，只保留动作记 1，保留动作和辨认结果记 2。最低要有动作。fast 虽够最低要求，仍从 2 降到 1。脚本直接查行号和禁用字样，停笔信息由评阅者对照原文判断。**人工复核 unreviewed 后同样能发现遗漏，应补证并改判 FAIL。** 这些分档仅用于本例，和速度没有换算比例。

### 质量更好但慢一些，选哪份？

再换一份基线。假设旧版只写了举票，耗时 900 ms。甲用 90 ms 保留了同样的信息，乙用 950 ms 补全了没认出字的细节。两者都在 1000 ms 的示例预算内，普通任务质量也相同。默认优先选乙。前一组例子里旧版已经保留了这个细节，所以丢失它会直接失败。

一起提交多个方案时，程序只在综合通过的方案之间比较质量。若同一成品评分矛盾，先复核。至少两份合格时，`quality_preference` 的 `preferred` 表示每项都至少和其他合格方案一样好，并且有实质改善。其余为 `lower`。全部相当时标为 `equal`，可进一步比较成本。若没有一份能同时保住各项最佳结果，标为 `tradeoff`，按任务要求检查取舍。单独指定方案时只与旧版比较。

### 怎么评自己的成品

先定标准，后看两版。检查标准能否识别一份故意删掉重要内容的结果。多种表达都正确时，用实际含义评判。尽量先遮住方案名、速度和成本，主观项有分歧时交换顺序复核。无法消除分歧就留下证据缺口。不要假称完成了独立盲评。

| 任务 | 该看什么 | 容易误判的信号 |
| --- | --- | --- |
| 代码修复 | 重跑失败用例和已有用例，检查真实返回值与副作用 | 编译通过 |
| 资料整理 | 对照原文核对事实、遗漏、出处和未确定项 | 页数增加或格式整齐 |
| 故事回顾 | 最后动作、角色当下的认知、版本和剧透边界 | 命中人名与关键词 |
| 文件与界面 | 打开成品，按目标设备或实际流程验证阅读与操作 | 文件存在或启动成功 |

## 总耗时下降，为什么还要回退？

假设你给一个文件检索工具加了索引。团队要求普通统计不超过 100 ms，批量检索不超过 500 ms。下面是同一组虚构数据的中位数。

| 场景 | 原版 | A　每次都建索引 | B　仅批量时建索引 |
| --- | ---: | ---: | ---: |
| 普通任务，统计一个文件 | 80 ms | **180 ms** | 81 ms |
| 目标任务，批量检索 | 900 ms | 300 ms | 320 ms |
| 两项中位数之和 | 980 ms | 480 ms | 401 ms |

A 让批量检索快了很多，却把一次普通统计拖到了预算以外。B 让批量任务多花 20 ms，换回了普通任务的响应速度。两个方案的输出都正确，维护成本也已单独核对。[查看五次采样和判断依据](examples/cache.md)

> **负优化检测 · B 为 PASS**
>
> 普通统计 80 → 81 ms，批量检索 900 → 320 ms。输出与参考结果一致，操作次数不变，没有模型调用。增加一个分支和一条回归测试。A 的单文件统计超出预算，判 FAIL，已舍弃。

## 安装

在 Codex 中发送下面这句话即可安装。使用下载的压缩包时，先解压，再按下方的项目安装步骤复制。

```text
请用 $skill-installer 从 https://github.com/LketerL/optimization-check/tree/main/skills/optimization-check 安装 optimization-check。
```

也可以把 [skills/optimization-check](skills/optimization-check) 复制到目标项目的 `.agents/skills/` 下，确认存在 `.agents/skills/optimization-check/SKILL.md`。两种方式选一种。若已配置类似规则，先检查重复触发。重新打开会话后，用下面的请求试跑。[Codex 技能说明](https://learn.chatgpt.com/docs/build-skills)

## 离线核算

**v0.5**　[compare.py](skills/optimization-check/scripts/compare.py) 每次核算先运行错误样例和正确对照，再核验当前成品和评审依据。只改计时可以复用评分。改动成品、判据、输入或参考后，按[复评和自检](skills/optimization-check/references/reviews.md)补充本次评审。无绑定的旧评分不再作为证据，历史原件保留。脚本仅需 Python 3.10 以上版本的标准库。常规核算只读数据及显式指定的文件，不联网、不调用模型。只有主动使用 --record 和 --out 时才新建复评副本。

在本目录中执行。Windows 可将 `python` 换成 `py -3`。

```sh
python -I -B -X utf8 skills/optimization-check/scripts/compare.py examples/quality.json --candidate fast
python -I -B -X utf8 skills/optimization-check/scripts/compare.py examples/quality.json --candidate complete
python -I -B -X utf8 skills/optimization-check/scripts/compare.py examples/quality.json --candidate unreviewed
python -I -B -X utf8 skills/optimization-check/scripts/compare.py examples/cache.json --candidate B
python -I -B -X utf8 skills/optimization-check/scripts/compare.py examples/cache.json
python -I -B -X utf8 -m unittest discover -s tests
python -I -B -X utf8 skills/optimization-check/scripts/compare.py --self-test --json
```

依次应返回 1、0、3、0、1、0、0。两次退出码 1 分别对应成品退化和缓存方案 A 超出普通任务预算。省略 `--candidate` 会评估全部方案。加 `--json` 可分别读取 `quality_status`、各场景的 `quality` 明细和综合 `status`。0 表示通过，1 表示存在失败，2 表示输入错误，3 表示尚不能确定且没有已知失败。

### 换成自己的数据

确定性文本可从[缓存示例](examples/cache.json)开始。开放式成品参考[回顾示例](examples/quality.json)。先为每个场景写下有实质意义的判据，所有版本使用同一套。只记录有权用于测试的脱敏内容。

| 字段 | 用法 |
| --- | --- |
| `before` 和 `candidates` | 旧版和一个或多个候选，每版分别含 `ordinary` 普通任务和 `target` 目标任务。 |
| `conditions` 和 `input` | 每版说明环境、数据与冷热状态等条件。每个场景标明任务输入。前后不一致时不比较相对变化。 |
| `checks` | 按场景列出具名的成品要求。每项单独判断，不汇总平均分。至少要有一项正面要求。 |
| `correct` | 基本正确性。任何一次输出错误就填 false。未知留空或填 null。单独填 true 不能证明质量。 |
| `output` | 最终文本。用 `equals` 比全文、`contains` 检查指定字样、`excludes` 检查禁用字样。文字条件符合记 1，否则记 0。仅适合确实要求字面一致的部分。 |
| `rubric` 和 `min` | 需要人判断的维度要写清评分依据及最低合格值，分数越高越好。要求来自具体任务，不能看到结果后再改。 |
| review | 每个判据有独立的 score、evidence、binding。使用 --request 获取空表，重新核对后使用 --record 和 --out 写入新副本，再核算。旧评语不能自动绑定。 |
| artifact 和 references | 成品可在场景中声明文件标识。顶层 references 按场景声明 text 或 artifact 作为参考。用 --asset 标识=路径 显式提供本次实际文件。对同名文件重新计算摘要，详见[完整用法](skills/optimization-check/references/reviews.md)。 |
| `goal` | 默认 `quality_first` 先看目标成品是否改善，质量相当时才要求提速。明确选 `quality` 必须证实质量提升，明确选 `speed` 必须证实提速；明确选 `tokens` 必须证实 Token 节省、耗时符合预算。各模式都不允许任一约定质量项退化。 |
| `ms` 和 `limits_ms` | 每种任务前后提供等量毫秒样本，至少两次，分别给定中位数上限。 |
| `limits_max_ms` | 可选：按场景设置单次最高耗时上限，任一次突破即 FAIL；不代替中位数预算。 |
| `runs` | 每次成品不同，按与 ms 一致的顺序提供每次独立的 correct、output、review、artifact；任何一份成品退化即 FAIL。缺少某份或数量不符为 WARN（有已知失败则 FAIL）。旧格式一份成品代表所有次输出一致，只能用于这种情况。 |
| `min_gain_ratio` | 默认 0.05，即目标中位数至少下降 5%；需同时满足新版最大值严格小于旧版最小值。可事先调整比例（0 到 1，0 仍要求实际下降），范围重叠保持 WARN。 |
| `token_mode` | 无模型用量才用 `not_applicable`。设为 `measured` 时提供与耗时等长的 `tokens` 非负整数数组。可用 `limits_tokens` 指定中位数上限。 |

**如何判定**　任一成品不达底线、确认退化或突破硬预算，整组 FAIL。缺旧版也检查新版的绝对底线。数据、评审依据或可比性不足时为 WARN。质量守住、目标实现并符合预算才能 PASS。旧版记录仍可读，只有 `correct` 和速度时会由 PASS 变成 WARN。通过只覆盖所给证据，还应复核实际操作、维护成本和持续使用效果。声明的参考文件必须以 `--asset` 实际提供，即使只有字面文本判据；缺失不得 PASS。

**怎样复核**　把 `fast` 的停笔信息改为未评，脚本应提示缺证。把 complete 改成只剩第13行，旧评语应失效。重新核对后缺失动作应判 FAIL。把缓存 B 的运行条件改掉，应停止计算前后差值。每次都用副本测试，保留原始记录。

### v0.5 新增：逐次验证与独立 Token 目标

[重复生成示例](examples/runs.json) 演示质量相等、耗时略增但仍在预算内的 Token 优化。四个候选分别为合格、一次遗漏、单次超时和波动过大：

```sh
python -I -B -X utf8 skills/optimization-check/scripts/compare.py examples/runs.json --candidate complete
python -I -B -X utf8 skills/optimization-check/scripts/compare.py examples/runs.json --candidate missing
python -I -B -X utf8 skills/optimization-check/scripts/compare.py examples/runs.json --candidate spike
python -I -B -X utf8 skills/optimization-check/scripts/compare.py examples/runs.json --candidate volatile
```

预期退出码为 0、1、1、3。每份成品单独检查，依据共同的输入、环境及判据，同序配对旧版与新版样本；旧版只有一份且输出一致时可复用该成品。带 `runs` 的场景以逐次成品为准，不使用顶层的成品或评分代替任一份记录。若配对缺失，仍判断已知绝对错误，但不能宣称通过。JSON 输出中的 `quality_samples` 保留每次的评分与判定，`quality` 汇总最低分及最严重判定；不同方案的质量仍按各次各项分别比较，不用平均分抵消损失。

稳健收益规则是低开销的保守筛查，不是统计显著性检验。以速度为目标时检查耗时，以 Token 为目标时检查 Token；没有可靠收益就扩大采样并复测，不能挑掉极端样本。没有真实测量也不得把节省额度当作事实。明确以质量提升为目标时，仍允许预算内的耗时增加。

## 三种用法

**还没开始修改**，把检查放到改动之前。

```text
用 $optimization-check 优化这个项目的批量搜索。单文件查询不能明显变慢。先留基线，再改，再复测。
```

**已经有两份成品**，可以只让助手审查。仓库里的示例和测试题不随技能安装，使用示例时请下载仓库或粘贴数据。

```text
用 $optimization-check 只审查我给出的两组数据。先逐项核对成品并列出依据，再比较收益和代价，指出还缺什么证据，不改文件。
```

**调整自动化流程**，把手动调用和自动触发分开。

```text
用 $optimization-check 核对新规则有没有误触发。分别验证普通提问、真正需要规则的任务和下一轮追问。
```

## 交付时应该看到什么

| 检查点 | 要看什么 |
| --- | --- |
| 改前 | 目标、不可退化项、版本和环境、普通与目标任务各自的原始结果。 |
| 改后 | 在同等条件下逐项核对质量、耗时、Token、操作次数和维护负担。区分实测、估算及未测。 |
| 发现退化 | 先找原因，再按权限简化、改成按需执行或安全回退。处理后重新跑两组测试。 |
| 首次交付 | 单列检测结论、两类前后差异、处置和未验证的原因。 |

只要还有必要且能完成的补测，就应继续。证据齐全、达到目标并守住底线才判 **PASS**。有关键缺口或收益不明判 **WARN**。已确认突破底线判 **FAIL**，即使其他数据缺失也要报告失败。

## 设计参考

[agent-skill-eval 案例](https://github.com/MengqiYu9/agent-skill-eval/blob/main/docs/CASE-STUDY-doc-to-actions.md)展示了结构检查全部通过仍丢失未知信息的情况。[Anthropic 盲评方法](https://github.com/anthropics/skills/blob/main/skills/skill-creator/agents/comparator.md)用两份匿名成品核对任务完成度。这里按约定维度逐项判定，保留分歧，不用综合得分抵消退化。

[Skill Eval Harness](https://github.com/adewale/skill-eval-harness/blob/main/docs/commands.md) 对照固定测试条件并保留缺失的测量值。[skill-optimizer](https://github.com/mcollina/skills/blob/main/skills/skill-optimizer/rules/release-gates.md) 单独核对关键场景。本技能将这两点用在轻量的日常审核中。

## 能力边界

技能复用已有测试。脚本能核对选定的字面条件和评审记录，无法推断语义或判断审美。它没有后台服务、自动拦截器或内置计费接口。不会自行授权外部调用、付费测试或覆盖文件。没有可信基线时会说明限制，不能凭一次运行算出提速百分比。

日常问答、术语解释和纯记录不需要跑这套流程。是否自动选中技能取决于客户端和模型。想验证安装后的实际行为，可用[行为验收题](examples/acceptance.md)观察操作顺序。手动点名能用，只能证明手动调用路径可用。

停用时在客户端禁用技能，或将安装的 `optimization-check` 文件夹移出技能目录后重新打开会话。
