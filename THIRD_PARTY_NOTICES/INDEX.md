第三方许可索引
==============

展品见本文件，字体见同目录 FONTS.md。本站使用 markdown-it 14.3.0 渲染回答，许可为 MIT，原文见 markdown-it-MIT.txt。

展品
----

规则：一件展品的权重许可由上游持有，本馆不再许可。本表逐件记录上游许可、出处、
权重 hash、核对日期与核对人。取不到一律写 null 并说明原因，不留空、不推测。

| 展品 | 上游许可 | 出处 URL | 权重 sha256 | 是否镜像 | 核对日期 | 说明 |
|---|---|---|---|---|---|---|
| qwen4-35b-a3b | null | null | null | 否 | 2026-12-28 | 自有部署，分两阶段采集 368/368，原生模板含推理强度系统头，上游许可未核实 |
| gpt-6.3-astra | null | null | null | 否 | 2026-12-30 | 闭源托管，订阅专用通路完成 368/368（含首轮 A06 保留 1 条），权重与许可均不可得 |
| gpt-6.2-astra | null | null | null | 否 | 2026-12-06 | 闭源托管，权重与许可均不可得 |
| gpt-6.2-sol | null | null | null | 否 | 2026-12-06 | 同上 |
| gpt-6-astra | null | null | null | 否 | 2026-12-06 | 同上 |
| flash-next | null | null | null | 否 | 2026-12-07 | 自有 GPU 上的开源权重部署，但本批未记录 hash，上游许可未核实。展品身份已于 2026-12-07 由 Owner 更正为 qwen3.8 flash next，exhibit_id 保持 flash-next 不变，更正过程记在展品清单里 |
| gpt-oss-20b | null | null | null | 否 | 2026-12-06 | 未采集，服务不可用 |
| qwen3.8-27b-q4 | null | null | null | 否 | 2026-12-06 | 未采集，服务不可用 |
| qwen3.6-35b-a3b | null | null | null | 否 | 2026-12-06 | 未采集，服务不可用 |
| deepseek-v4-pro | null | null | null | 否 | 2026-12-06 | 未采集，请求超时 |
| gpt-5.5 | null | null | null | 否 | 2026-12-06 | 未采集，上游不支持 |
| glm-5.3-flash | null | null | null | 否 | 2026-12-06 | 未采集，额度不足 |

一句话结论
----------

本仓库当前没有任何一件展品满足可复现标准。这不是遗漏，是本批采集方式的真实结果：
全部回答经本地 OpenAI 兼容端点取回，权重不可得，端点也不报引擎与精度。

要改变这一点，需要接入能拿到权重与运行环境的采集通路，也就是直接在自有 GPU 上跑开源权重
并记录 hash。相关展品已在 harness/exhibits.json 里以 status=unavailable 挂着，
等服务可用即可补采。
