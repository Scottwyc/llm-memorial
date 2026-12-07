第一轮（protocol v1）采集数据存档

不可发布，仅供追溯。本目录不在 harness/build_data.py 的扫描范围内（它只 glob
data/answers/*.jsonl，不递归），因此这些行不会进入 data/site.json，也不会上线。

为什么存档而不是删除

第一轮统一发送 max_tokens=512。实测该上限切掉了馆藏的三分之一：512 条回答里
169 条 finish_reason 为 length，flash-next 一件占 169/368 = 45.9%，A14、A18、
A20 三题 8 次全部被截，另有七题截了 7/8。展签上挂着的是句子正中被切断的文本。

第二轮（protocol v2）不发送 max_tokens，实测 finish_reason 全为 stop，无截断。
被截断的行无法从截断文本恢复，只能重采。

本目录内容

flash-next.jsonl  368 行，46 题 × 8 次，采集时间 2026-12-05 至 2026-12-07。
                    每行 provenance 里没有 protocol_version 字段，这是第一轮的标记。

三件 gpt 展品的行不在这里。它们第一轮 0% 被截断，上限对它们从未生效，回答在
v2 协议下依然成立，未重采。

第一轮的 harness 与第二轮不同之处

max_tokens             512，v2 不发送
system 提示词          未做任何抑制。该部署的 chat template 在未收到
                       reasoning_effort 时自插一段 system 块（内容为推理强度指
                       令），v1 的数据全部带着它。v2 用 chat_template_kwargs
                       发 reasoning_effort=medium 抑制，见 harness/exhibits.json
                       里该展品的 chat_template_kwargs_note_zh。
展品身份               本文件里的 exhibit_id 为 flash-next。第一轮清单误记它是
                       qwen3.8-27b-q4 的另一部署形态，实为 qwen3.8 flash next。
                       exhibit_id 不改（前端按它写死），身份更正见展品定义里的
                       model_identity_correction_zh。
