# 可选 ASR：离线缓存、在线按事件读取

ASR 为工程扩展，默认关闭。开启后先用本地 faster-whisper large-v3 离线生成带时间戳的原始转写；在线全局检索相关短段，并在 CFD 自动定位事件后优先读取时间重叠的转写。在线阶段不加载 ASR 模型，不增加单独的 ASR/摘要 API 调用。原视觉描述、定位、路由和回看预算继续工作。

## 演示入口

从项目根目录打开 CFD_demo.ipynb，选择 base 内核。在第一部分设置：

~~~python
USE_ASR = True
ASR_MODEL = ROOT / "models/faster-whisper-large-v3"
~~~

运行离线单元格会生成或复用 RUN_DIR/asr/transcript.json。已有视觉记忆也可以补一个独立 ASR 缓存，无需重写原 caption；开启问答时若缓存缺失或视频不匹配，会在发起 API 前报错。默认 USE_ASR=False 的请求内容保持原行为。发布的演示笔记本不包含执行输出或历史实验快捷单元格；服务器个人实验笔记本仍保留。

已加载旧代码的笔记本内核应重启后使用新版 Config；本轮新样本在线实验入口会主动启动新子进程，因此不受旧内核模块缓存影响。

## 安装与模型准备

在已配置的CFD主环境中安装可选依赖：

~~~bash
python -m pip install -r docs/environment/requirements-asr.txt
~~~

模型需自行准备到models/faster-whisper-large-v3。本轮使用Systran/faster-whisper-large-v3的CTranslate2转换权重，固定revision edaa852ec7e145841d8ffdb056a99866b5f0a478；模型不随源码上传。需要ffmpeg/ffprobe，CUDA及动态库设置由独立子进程处理。依赖在现有服务器环境验证，尚未在全新机器安装验证。

## 单独准备转写

~~~bash
python run.py cfd_asr path/to/video.mp4 --cache-dir outputs/my_run/asr
~~~

可设置 --model、--device 和 --compute-type；默认使用项目 models/faster-whisper-large-v3、CUDA、float16。模型仅允许从本地读取，不自动下载。PyAV 19 与当前 faster-whisper 的 metadata_errors 接口差异由 FFmpeg 提取 PCM16 WAV、标准库读取音频绕开，不修改全局依赖。

固定推理设置为 beam_size=5、temperature=0、condition_on_previous_text=False、word_timestamps=True、VAD threshold=0.5。这里暂不采用单题诊断中的低阈值或补转写调优。

缓存以原视频 SHA256、路径、ASR 设置和本地模型文件身份为依据。相同输入复用 transcript.json；输入或设置不同会要求使用新缓存目录，不覆盖已有转写。无音轨视频生成空缓存并跳过模型加载。进程锁防止同目录并发生成。

音频以视频第一帧为时间原点，保留延迟音轨前的空白。自动 ASR 仍可能漏转、幻觉、识错人名或给出粗时间戳；它不是人工校对字幕。

## 离线编排

- KTV 运行目录 config.json 支持 asr_enabled 和 asr_model_path；开启时在视觉模型前执行 ASR，索引导出 asr_transcript 路径。
- 普通离线入口支持 python run.py cfd_offline_pipeline VIDEO --asr，可另指定 --asr-model。
- ASR 独立子进程结束后释放模型，在线只读 JSON。复用缓存的阶段耗时不代表初次生成费用；首次 ASR 开销见对应 asr/status.json 和 transcript.json 的 statistics。

## 在线配置

~~~python
config = Config(
    asr_enabled=True,
    asr_transcript_path=str(RUN_DIR / "asr/transcript.json"),
    asr_max_characters=12000,
    asr_global_windows=6,
)
~~~

全局检索仅使用问题文本，不用选项或参考答案扩展查询。按30秒起始时间桶做 BM25 并取相邻桶；桶中原转写区间可能超过30秒，因此不是严格的30秒截断。

自动选中事件后，优先读取当前事件及已读事件的转写，再补全局候选。证据总字符数受 asr_max_characters 限制，重复 segment 不会重复注入。定位调用只接收全局转写，避免把已搜索事件的证据当成可选事件。记录保存缓存哈希、实际提交的 segment ID/时间区间、读取耗时和字符数。

ASR 和视觉证据均可能出错。模型 Confidence=true 不等同于有证据答对，需单独核对原音频、画面和关键事实。

## 当前验证

新增11项 ASR 回归，覆盖默认关闭请求不变、缺失/不匹配缓存、视频变化、缓存复用、无音轨、延迟音频对齐、事件读取、问题隔离、文本预算、原文问答适配器兼容性。完整项目161项检查通过；已有短视频实际 GPU 转写及第二次缓存复用也已通过。

新泛化实验位于 outputs/asr_generalization_20261205_214512。按固定随机种子20261205，从未下载的长视频中按 Knowledge / Artistic Performance 两个预先指定类别各选一个，排除此前全部10个视频。两个新视频对应六道官方题，共12次成对完整问答；视觉记忆只生成一次，固定模型与预算。参考答案单独保存，全部预测落盘后评分。实际 API 响应可能多于12次。下节记录该轮实际在线结果，与原十视频回归分开报告。


## 新视频实测结论

新六题两组均2/6，ASR自信误答2→4；时间和token减少主要来自两道错误问题提前结束，未显示可靠性收益。604-2有题干/参考范围歧义，保留原评分，排除此题后的主要结论不变。默认ASR关闭；完整结果、证据审查和限制见 outputs/asr_generalization_20261205_214512/RESULTS.md。原四题诊断结果不能外推为整体提升。


### 原十视频30题回归（2026-12-06）

复用已有视觉记忆，8条KTV与2条早期1FPS分组；两组仅切换ASR，证据核查关闭。无ASR22/30，加ASR23/30；自信误答4→5，兜底12→3。在线耗时277.92→86.19秒，总token2515008→892053，未缓存输入691321→223591。一次性ASR准备另需630.66秒。原五视频本轮仍是9/15对9/15。ASR补充部分明确对白并减少搜索，但不能据此宣称已解决可靠性；默认保持关闭。完整报告：服务器 outputs/asr_long10_20261206_003709/RESULTS.md。样本为已见开发回归数据，独立音频证据核对未完成。


完整十视频回归结论和可核对的30题数据见 [ASR回归记录](experiments/ASR_REGRESSION_20261206.md)；原始输出目录、媒体和转写均保留在服务器，不随Git上传。运行python run.py test可执行包含新增11项ASR回归的完整检查；这些逻辑/模拟测试不加载真实转写模型，不需要在线Key。


ASR独立回归可执行 python modules/checks/test_cfd_asr.py，不加载真实模型、不需要在线Key，也不依赖历史outputs。完整测试套件中的两项旧一致性实验测试读取历史outputs/throne_30min_test/latest_full20_summary.json；缺少该历史数据时不能把完整套件描述为全新检出即通过。本次全量检查复用了服务器现有KTV依赖、该历史记录及其媒体／记忆路径，没有把它们上传。
