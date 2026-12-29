# 复评和自检

适用于 compare.py v0.5。日常小任务直接比对成品，确认测试输出和最终文件。仅在已有成对 JSON 记录、需要核算时使用以下步骤。使用 Python 3.10 或更新版本的标准库。

## 重新评审

1. 确认目标、条件、实际输入、判据和本次交付版本。文本成品放入场景的 `output`。非文本成品填 `artifact` 标识并显式传入本次文件。依据有可能更新时，须在 `references` 按场景提供原文 `text` 或文件标识 `artifact`。多文件交付可传实际交付包，或每次根据当前文件重建内容清单再传入。仅给路径、名称或版本号无法验证文件。
2. 运行核算。遇到评审项缺证或过期，先检查文件参数。用 `--request` 导出待评项。原来的分数和评语不会自动带入。每项保留 candidate（旧版为 null）、task、criterion、subject，逐次评审还须保留从 1 开始的 sample，对照当前成品、原始依据和判据重新填写 score、evidence。指出复现结果、文件位置或可查差异。没有证据就不填，不得给旧评语批量换摘要。部分复评可只提交已核实的行，遗漏项仍不能通过。
3. 用 `--record` 提交复评表，`--out` 只能指定不存在的新文件。核算新文件，以核算退出码判断。表单导出或新建副本成功只表示该动作完成。成品在填表期间变化，旧表会被拒绝，重新导出并复核。避免把同一版本重复录入。评语本身需纠正时，在工作副本中删除对应旧评审项，再走同一流程。

在技能根目录运行。将文件名换成自己的数据路径，示例中的重定向目标须为空闲路径。Windows PowerShell 5 用 `| Set-Content -Encoding UTF8 -LiteralPath .\draft.json` 代替重定向。

```sh
python -I -B -X utf8 scripts/compare.py input.json --json
python -I -B -X utf8 scripts/compare.py input.json --request > draft.json
# 对照成品复评后，填写 draft.json
python -I -B -X utf8 scripts/compare.py input.json --record draft.json --out reviewed.json
python -I -B -X utf8 scripts/compare.py reviewed.json --json
python -I -B -X utf8 scripts/compare.py --self-test --json
```

指定单一候选时，前三个数据处理步骤及最终核算使用同一 `--candidate 名称`。例如目标任务为插件包，可在该候选的 target 里写 `"artifact": "plugin"`，顶层写 `"references": {"target":{"artifact":"spec"}}`。在每条处理数据的命令后、重定向之前加 `--asset plugin=build.zip --asset spec=requirements.txt`，旧版文件另用独立标识。仅传入有权核对的本地普通文件。脚本按块读取指定文件，不将 JSON 中的字符串当作路径。普通文字类检查只核算 output，文件成果还需 rubric 评审。

## 逐次成品

如果每次测量产生不同成品，在场景的 `runs` 数组中按 ms 的顺序记录各次的 `correct`、`output`、`artifact` 和 `review`，输入与条件仍使用场景及版本的公共字段。不要为不同成品复制同一评审。每次单独导出和回填评审表；`sample` 是从 1 开始的标识，也绑定在对应快照中，不能跨次搬用。只有产物确实一致时，才使用旧格式的一份成品代表多次测量；旧格式绑定继续有效。每次缺文件、成品或评审记录都应补齐，已知退化不因其他样本缺证而减轻。即使只有文本判据，已声明的参考文件也必须通过 `--asset` 提供。

## 有效范围

- 每条评分的 binding 同时覆盖任务类型、环境条件、输入、该场景全部判据和底线、已声明的参考内容、最终文本、已声明附件的文件内容、评审项名称、分数和证据。时间、用量和成本预算独立核算。仅更改这些数值不会要求复评。
- 旧版无绑定的 rubric 项、绑定不符或缺文件时，不用过期分数推断好坏。补齐前判 WARN，仍有明确错误时 FAIL 优先。不可读或不合法的显式文件参数会返回输入错误。equals、contains、excludes 每次重算。
- SHA-256 可发现提交内容与评审时不一致，不能鉴定评语真实性、评审人身份或未声明的外部变化。核算只覆盖当次快照。部署前再次比对实际交付件，中途改动须重评。
- 每次核算先运行固定正反例，包含旧评语错用、缺证、已确认错误、改分、改判据、混合成品、逐次退化、波动、独立 Token 目标、单次预算和有效对照。自检失败会停止核算和录入。可独立运行 `--self-test` 复现。无定时进程，不需要网络或额外模型。
- 核算退出码为 0 通过，1 已确认失败或自检失败，2 输入错误，3 证据不足。审计时保留原始数据和新副本，不外发私有材料。
