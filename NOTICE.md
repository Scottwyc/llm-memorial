NOTICE
======

本文件给出本仓库的许可总图与路径映射。根目录故意不放一个笼统的 LICENSE 文件，
目的是避免有人只拷走一个根文件就误以为整个仓库可以商用。


三层许可
--------

  层          许可                全文或指向
  代码        AGPL-3.0            LICENSE-CODE
  题库        CC BY-SA 4.0        LICENSE-DATA
  回答与快照  CC BY 4.0           LICENSE-DATA
  内容        CC BY-NC-SA 4.0     LICENSE-CONTENT


路径映射
--------

  AGPL-3.0
    harness/            采集工具
    scripts/            构建与校验脚本
    service/            二期后端（当前仅为占位说明）

  CC BY-SA 4.0
    corpus/             甲集题库原句与轴划分

  CC BY 4.0
    data/               模型回答、运行环境快照、采集统计

  CC BY-NC-SA 4.0
    content/            展签文案、导语、说明牌
    site/               站点视觉表达（代码本身按 AGPL-3.0）
    README.md NOTICE.md CONTRIBUTING.md 以及各 *.md 文档


本仓库不含任何模型权重
----------------------

一件展品的权重许可由上游持有，本馆不再对其作出许可，也不把它写进任何 LICENSE 的适用范围。
每件展品的权重来源、许可、hash 与核对记录集中在 THIRD_PARTY_NOTICES/INDEX.md。

当前批次里所有展品的 weights_sha256 均为 null、weights_mirrored 均为 false。原因是本批
展品全部经本地 OpenAI 兼容端点取回，权重不可得。展签上如实标注了这一点。


关于 AGPL-13 的一条诚实说明
---------------------------

AGPL-3.0 第 13 条的触发原文条件是 if you modify the Program。也就是说，一个人一行不改地
把整站原样部署出去开服，AGPL 不要求他开放任何东西。

本仓库仍然选 AGPL-3.0，因为它把最常见的"改一改自己开服"纳入了回馈义务，而它挡不住的那部分
本来就没有任何开源许可挡得住。防整站复制的期望放在内容层的 NC 许可上，见 LICENSE-CONTENT。


一个未查实的前提
----------------

模型输出文本是否受著作权保护，本仓库没有查实。若不受保护，回答层的 CC BY 约束不了任何人，
届时该许可的实际含义是本馆单方放弃主张权利。详见 LICENSE-DATA 末尾。
