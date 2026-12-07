字体第三方许可
==============

本站零外部请求，不调任何 CDN 字体或脚本，两份字体都是自托管的子集。子集由
harness/build_fonts.py 生成，@font-face 写进 site/assets/memorial.css 的生成区
间，不要手改那一段。

OFL 要求许可证随字体一起分发，子集也算。所以本目录存着两份上游许可证原文，
按上游字节保存，未经改写。

Noto Serif SC 400
-----------------

| 项 | 值 |
|---|---|
| 字族 | Noto Serif SC |
| 字重 | 400 |
| 许可 | SIL Open Font License 1.1 |
| 许可证文件 | fonts/noto-serif-sc-OFL.txt，4350 字节，sha256 5e0da210fb04058a8c0087985d2d456b931c2579811a49655721d3cf0c36b6d6 |
| 上游文件 | https://raw.githubusercontent.com/notofonts/noto-cjk/main/Serif/SubsetOTF/SC/NotoSerifSC-Regular.otf |
| 上游文件 sha256 | e8f396decc1f0963a016a989c3d8852e863d1350996f573860a80767c83a1cd3 |
| 产物 | site/assets/fonts/noto-serif-sc-400.woff2 |
| 产物大小 | 476.7 KB |

JetBrains Mono 400
------------------

| 项 | 值 |
|---|---|
| 字族 | JetBrains Mono |
| 字重 | 400，由可变字体实例化而来 |
| 许可 | SIL Open Font License 1.1 |
| 许可证文件 | fonts/jetbrains-mono-OFL.txt，4399 字节，sha256 b2fe5e8987594e9ffd1d2ca52a2f5d73eb8335243893c5d6254b5ad69269591d |
| 上游文件 | https://raw.githubusercontent.com/google/fonts/main/ofl/jetbrainsmono/JetBrainsMono%5Bwght%5D.ttf |
| 上游文件 sha256 | 48715a42ec242c21e9f02692891e147d022299a52e48d5e413e1a942193ffeda |
| 产物 | site/assets/fonts/jetbrains-mono-400.woff2 |
| 产物大小 | 17.4 KB |

子集范围与边界
--------------

子集不是按常用字表切的，是按本站实际会渲染的字符切的。字符集来自 site/ 下的
静态文件加上 data/site.json 里的全部字符串，再加 ASCII 与一批中文标点。
2026-12-07 这次构建的字符集为 2502 个码位，其中汉字 2332 个。

由此得一条约束，数据重建会改变字符集，字体子集必须跟着重建。跑完
harness/build_data.py 紧接着跑 harness/build_fonts.py，否则新增的字会静默退回
系统字体，页面看着正常，字体已经不是选定的那款。

产物 sha256 不写在这里。子集内容随字符集变化，每次重建都会变，写死在这里下一
次构建就成了假信息。上游源文件的 sha256 是稳定的，pinned 在
harness/build_fonts.py 的 FONTS 表里，构建时会校验，对不上直接失败。

覆盖情况如实记一份。serif 子集覆盖这次字符集的 2471 / 2502 个码位，未覆盖的
是换行符、一个下标数字，以及一批表情符号。表情符号来自模型回答原文，本站不清
理展品文字，这些码位由 CSS 字族栈的下一档即系统字体承担，这是设计而不是缺陷。
构建脚本的硬约束是按角色划分的，承载正文的 serif 子集必须覆盖中文与中文标点，
缺一个就中止，Latin-only 的 mono 子集不被要求有汉字。

上游源文件不入仓库
------------------

Noto Serif SC 单个源文件 11 MB，仓库只带 494.1 KB 的子集。源文件下载到
fonts-src/，该目录已在 .gitignore 里。零构建的静态站必须带子集，因为部署时没
有人替你跑构建。
