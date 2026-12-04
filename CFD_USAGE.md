# CFD 当前实现

入口：04_full_pipeline.ipynb，内核 Python (CFD reasoning)。
1. 运行路径配置单元格，默认 test/test2.mp4。
2. 输入 DeepSeek API Key，初始化流程。
3. 修改 question/options，手动运行完整问答单元格。
4. outputs/<视频名>/ 下保存每次运行的 JSON 轨迹。

运行真实问答会向 DeepSeek 发送问题、事件/片段文字、以及视觉路由触发后的视频帧。初始化不发送请求。

已实现：第一轮早停、事件定位、累计片段注入、文本重答、视觉需求路由、0.1 FPS 抽帧（事件上限8）、FIFO16、视觉重答、最多5轮、强制回答、结果和成本日志。
单个候选事件时直接选择，省去定位调用。

提示词：answer_prompt_original.txt 使用用户提供原文。当前没有定位/路由原文文件，默认提示词为改写版，不应标为严格原文复现。可在 prompt/ 下添加 localization_prompt_original.txt（论文表24）及 router_prompt_original.txt（表25）自动切换；保留原文花括号占位符。

当前视频的离线缓存使用1 FPS、最大448x448缩略图；视觉取证默认保留原分辨率并编码JPEG。它们是当前预处理选择，需要在正式复现实验中记录和对齐。

指标：frames_extracted 是整题累计抽取帧数；frames_submitted 是所有回答调用实际提交图片数量之和，含重复提交。FIFO16不是整题累计取帧上限。论文表格的帧数口径应单独核对，不能直接混用。

长视频：先上传到 test/，在切分/描述笔记本生成对应 cache/<视频名>/segmentation、events_original_prompt、clips_original_prompt，再修改入口VIDEO。多事件定位需要 events.json 实际含多个事件；长视频也可能因合并规则只剩一个事件。

本次验证：模拟调用覆盖所有控制分支；真实视频验证仅在本机抽帧和缓存加载，不执行外部API。尚需用户手动进行真实模型整链测试，再进行数据集评测与消融。

本地测试命令：
/root/miniconda3/bin/python -m unittest -v test_cfd_pipeline
