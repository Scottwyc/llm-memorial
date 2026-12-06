exhibits/ 展品档案
==================

当前状态：本目录只有这份说明。展品元数据现在集中在 harness/exhibits.json，
采集到的回答在 data/answers/。

将来一件展品一个子目录，形如

  exhibits/flash-next/
    exhibit.json          display_name、tier、status、发布日期、许可、权重 hash
    runtime.json          引擎、版本、精度、采样参数
    EXHIBIT_LICENSING.md  这一件能否镜像、能否实时交互、依据哪条条文、谁核的、哪天核的

之所以要把许可判断按展品单独写一份：展品权重的许可由上游持有，本馆不再许可。
MIT 与 Apache-2.0 可以直接展出，license 标 other 的要把条文逐条读完再定，
需要申请才能下载权重的（例如 Llama、Gemma 那一类）只展行为与模型卡，不存权重。
这些判断每件都不同，不能合并成一份全局声明。

门槛是许可，不是算力。可自由展出的模型大多落在较小的参数区间，单卡甚至 CPU 跑得动；
真正跑不动的大参数模型多有闭源 API，本来就不该进馆藏。
