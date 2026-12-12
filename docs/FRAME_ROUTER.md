# 可选FrameRouter（唯一帧预算）
在项目根目录打开 CFD_demo.ipynb。配置格默认 USE_FR=False；设置True启用，无需测试笔记本。

- 同一道题按源时间戳计不同画面，重复携带同一帧不扣4/8/16预算，但每次图片提交仍产生API输入费用。
- 保留每事件最多8帧和FIFO16工作记忆；用完唯一帧额度后可携带已有画面继续有界文字检索；不强制看图。
- FR_QUESTIONS=None时只对当前问题评分，单题批次固定分配中档8帧。要按难度排名自适应，提供多题列表，每项为question_id、question、options，当前问题必须出现且仅出现一次。
- 多题按高档优先、低档补偿分配，平均预算8帧；分配上限不保证实际看图数量。可以与USE_ASR组合。
- 在线评分每题一次，会产生额外费用；每次执行问答格会重新评分。QA_DIR保存fr_scoring.json、fr_allocation.json和token_usage.json，评分与问答用量分别统计。
- FR使用现有在线客户端；本Demo沿用DeepSeek Flash。百炼Qwen的300题成绩是独立实验，不等于此Demo配置效果。
- 当前100视频300题实验：KTV/ASR/FR/ASR+FR为193/208/191/208题；FR图片提交分别减少46.55%/20.13%，没有总体准确率提升。冻结排名/共享前缀、单次试验，不声称稳定提速或省费用。

核心接口：cfd_frame_router_demo.prepare_routes、select_route；cfd_frame_router_unique.with_unique_frame_router。
cfd_frame_router.py保留评分/配额以及旧提交额度兼容实现；Demo只使用唯一帧适配器。
支持画面W跨轮携带和event_id定位协议，避免重复选取已探索事件。

第三方来源：https://github.com/bingjunluo/FrameRouter
本适配是CFD局部回看4/8/16唯一帧策略，非原文整视频48/64/96复现。
仓库只携带必需的原始评分提示词、MIT LICENSE及CITATION，不下载模型或完整上游代码。

断网测试：
    python modules/checks/test_cfd_frame_router_unique.py
    python modules/checks/test_cfd_frame_router_demo.py
