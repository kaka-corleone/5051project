# Python 文件功能索引与清理说明

更新：2026-12-04。所有路径相对项目根目录。

## 当前整理方式

- 67个正式Python文件已从根目录真正迁入modules下的功能目录（47个功能模块，20个测试）。
- modules内不再使用源码软链接；根目录只保留project_paths.py、run.py和sitecustomize.py三个Python文件。
- 导入搜索目录、子进程PYTHONPATH、旧源码文件名解析统一由project_paths.py和module_paths.json处理，均相对于项目位置计算。
- 源码中的ROOT/root路径拼接、固定项目目录及固定解释器引用已适配；业务算法与提示词未主动更改。
- 完整旧源码保存在archive/layout_migration_*/source/；旧实验结果及其哈希不改写。旧冻结批次继续运行若报告源码变化，应保留拒绝，不要强行覆盖校验；新建批次会记录当前源码哈希。
- 147项逻辑测试、67个模块导入、项目外目录启动、复制到其他目录后的导入，以及最新五视频实验准备流程均通过；未重跑完整模型benchmark。

## 交接时优先阅读

`modules/offline/` → `modules/online/` → `modules/monitoring/`；新视频步骤见根目录README第5节。
原文问答的入口是 `cfd_original_answer_ktv_five.install(run_dir)`，不能仅凭某个文件名含original就推断所有规则已关闭。

## 哪些可删、哪些先保留

|类别|建议|原因|
|---|---|---|
|archive/code_backups中的旧快照|确认不需要回滚后可以删除|已检查当前整理前正式Python和tools辅助脚本没有按文件名直接引用这些备份；历史审计仍可需要它们|
|modules中的Python源码|保留|现在是唯一正式实现，已不再是快捷入口|
|checks中的测试及modules/checks中的test_*.py|保留|不参加推理，但能验证整理/改动没有破坏逻辑|
|实验脚本|本次不删除|部分互相导入、被笔记本使用或被历史结果哈希绑定；不属于当前默认流程不等于无依赖|
|核心模块|保留|构成切分、caption、问答、格式、时间及监控依赖链|
|outputs、cache、models、vendor|不要按旧文件直接删除|包含索引、结果、权重、源码副本及符号链接目标|

## 按功能查文件

### 离线索引与记忆生成

浏览目录：`modules/offline/`

|实际源码路径|功能|直接项目import（静态分析）|
|---|---|---|
|`modules/offline/cfd_split_pipeline.py`|TransNetV2镜头切分、事件合并、固定片段划分与时间分区校验。|无/不适用|
|`modules/offline/cfd_caption_clips.py`|细粒度描述与共享caption请求引擎；含缓存、失败诊断和事件TAGS限额。|无/不适用|
|`modules/offline/cfd_caption_events.py`|普通1FPS路线的粗粒度事件描述生成和字段完整性检查。|`cfd_caption_clips.py`, `cfd_split_pipeline.py`|
|`modules/offline/cfd_offline_pipeline.py`|普通离线流程编排及本地8B服务检查；也是KTV入口的依赖。|`cfd_caption_clips.py`, `cfd_caption_events.py`|
|`modules/offline/cfd_ktv_offline.py`|当前KTV离线主入口：1FPS候选帧、DINO特征、聚类选帧、双层记忆、监控与续跑。|`cfd_caption_clips.py`, `cfd_offline_pipeline.py`, `cfd_pipeline.py`, `cfd_run_monitor.py`, `cfd_split_pipeline.py`|

### 在线问答核心与原文适配

浏览目录：`modules/online/`

|实际源码路径|功能|直接项目import（静态分析）|
|---|---|---|
|`modules/online/cfd_pipeline.py`|记忆优先问答、事件定位、细粒度注入、视觉路由、限额抽帧和最终兜底。|`cfd_json_output.py`, `cfd_time_normalization.py`|
|`modules/online/cfd_json_output.py`|JSON模式、字段契约、有限格式重试、窄范围括号修复与原始响应审计。|无/不适用|
|`modules/online/cfd_time_normalization.py`|问题中明确分秒表达的确定性换算；不保证选中的事件覆盖目标时间。|无/不适用|
|`modules/online/cfd_original_answer_ktv_five.py`|最新原文答题适配器install()；launch()另外负责绑定历史五视频的重测。|`cfd_json_output.py`, `cfd_memory_qa_compare.py`, `cfd_paper_router_test.py`, `cfd_pipeline.py`|
|`modules/online/cfd_paper_router_test.py`|原文路由格式契约和原文定位/路由适配；同时包含纸牌对照实验，仍被最新问答适配器导入。|`cfd_evidence_scope.py`, `cfd_json_output.py`, `cfd_memory_qa_compare.py`, `cfd_pipeline.py`, `cfd_semantic_option_retest.py`|

### 性能与运行监控

浏览目录：`modules/monitoring/`

|实际源码路径|功能|直接项目import（静态分析）|
|---|---|---|
|`modules/monitoring/cfd_run_monitor.py`|阶段计时和逐秒全卡GPU/显存采样。|`modules/offline/cfd_caption_clips.py`|
|`modules/monitoring/cfd_token_accounting.py`|在线API用量汇总，区分缺失usage与真实零用量。|无/不适用|
|`modules/monitoring/cfd_batch_status.py`|实时读取旧批次的阶段、切分进度、子进程、GPU与最近日志。|无/不适用|

### 评测与评分

浏览目录：`modules/evaluation/`

|实际源码路径|功能|直接项目import（静态分析）|
|---|---|---|
|`modules/evaluation/cfd_memory_qa_compare.py`|通用选择题实验worker、token记录、预测保存与评分；若使用其launch函数，会绑定历史实验。|`cfd_caption_clips.py`, `cfd_evidence_scope.py`, `cfd_json_output.py`, `cfd_pipeline.py`, `cfd_run_monitor.py`, `cfd_token_accounting.py`|
|`modules/evaluation/cfd_mcq_test.py`|早期基于文字索引的选择题测试及评分，旧笔记本仍可能使用。|`modules/online/cfd_pipeline.py`|
|`modules/evaluation/cfd_mcq_visual.py`|早期文字不确定后的单轮视觉验证，与当前完整问答循环不同。|`cfd_mcq_test.py`, `cfd_pipeline.py`|
|`modules/evaluation/cfd_videomme_single.py`|早期Video-MME单视频离线、在线、评分及计时编排。|`cfd_caption_clips.py`, `cfd_json_output.py`, `cfd_offline_pipeline.py`, `cfd_pipeline.py`, `cfd_run_monitor.py`, `cfd_token_accounting.py`|
|`modules/evaluation/cfd_long_video_test.py`|电影长视频自建诊断题测试器。|`cfd_caption_clips.py`, `cfd_json_output.py`, `cfd_pipeline.py`|
|`modules/evaluation/compare_throne_runs.py`|仅比较已保存的蜘蛛巢城结果，不调用模型。|`cfd_caption_clips.py`, `cfd_pipeline.py`|

### caption、复读和采样对照

浏览目录：`modules/experiments/caption/`

|实际源码路径|功能|直接项目import（静态分析）|
|---|---|---|
|`modules/experiments/caption/cfd_penalty_experiment.py`|复读惩罚系数的固定样本对照，并提供其他caption实验使用的辅助函数。|`cfd_caption_clips.py`, `cfd_run_monitor.py`|
|`modules/experiments/caption/cfd_presence_penalty_experiment.py`|固定原提示词下的presence penalty对照。|`cfd_caption_clips.py`, `cfd_penalty_experiment.py`, `cfd_run_monitor.py`|
|`modules/experiments/caption/cfd_prompt_penalty_experiment.py`|防重复提示词结合惩罚系数的对照。|`cfd_caption_clips.py`, `cfd_penalty_experiment.py`, `cfd_run_monitor.py`|
|`modules/experiments/caption/cfd_prompt_repetition_experiment.py`|只调整防复读提示词的对照。|`cfd_caption_clips.py`, `cfd_penalty_experiment.py`, `cfd_run_monitor.py`|
|`modules/experiments/caption/cfd_caption_fallback_ab.py`|本地caption失败后转在线模型的时间/token对照。|`cfd_caption_clips.py`, `cfd_cloud_caption_guard.py`, `cfd_videomme_single.py`|
|`modules/experiments/caption/cfd_cloud_caption_guard.py`|在线caption流式复读检测及最多一次重试；当前离线主流程不启用。|`modules/offline/cfd_caption_clips.py`|
|`modules/experiments/caption/cfd_cloud_guard_retest.py`|对特定690–720秒片段复测在线复读保护。|`cfd_caption_clips.py`, `cfd_cloud_caption_guard.py`, `cfd_penalty_experiment.py`, `cfd_run_monitor.py`|
|`modules/experiments/caption/cfd_ktv_sampling_experiment.py`|原30帧、均匀8帧、KTV8帧的小样本比较。|`cfd_caption_clips.py`, `cfd_penalty_experiment.py`, `cfd_run_monitor.py`|
|`modules/experiments/caption/cfd_repair_event_structure.py`|对单个事件做有限视觉结构修复；保留原响应。|`cfd_caption_clips.py`, `cfd_run_monitor.py`|

### 问答策略和视觉回看实验

浏览目录：`modules/experiments/qa/`

|实际源码路径|功能|直接项目import（静态分析）|
|---|---|---|
|`modules/experiments/qa/cfd_evidence_scope.py`|全局比较分类与证据范围审查；最新原文答题版本不启用，但旧实验worker仍导入。|`modules/online/cfd_pipeline.py`|
|`modules/experiments/qa/cfd_semantic_option_retest.py`|放宽选项非关键措辞的五视频问答对照；部分旧原文路由实验调用其rewrite函数。|`cfd_evidence_scope.py`, `cfd_memory_qa_compare.py`|
|`modules/experiments/qa/cfd_paper_prompts_ktv_five.py`|Table24/25原文定位路由的五视频重测，仍保留语义匹配和范围审查。|`cfd_memory_qa_compare.py`, `cfd_paper_router_test.py`, `cfd_pipeline.py`|
|`modules/experiments/qa/cfd_uniform_card_test.py`|纸牌完整1FPS记忆重建及KTV对照，非通用主入口。|`cfd_evidence_scope.py`, `cfd_memory_qa_compare.py`, `cfd_semantic_option_retest.py`|
|`modules/experiments/qa/cfd_localization_retest.py`|指定Video-MME问题的定位候选过滤对照。|`cfd_caption_clips.py`, `cfd_json_output.py`, `cfd_monitored_retest.py`, `cfd_pipeline.py`, `cfd_run_monitor.py`, `cfd_token_accounting.py`|
|`modules/experiments/qa/cfd_cloud_frame_first.py`|指定Q15的在线关键帧优先实验。|`cfd_caption_clips.py`, `cfd_consistency_visual_retry.py`, `cfd_long_video_test.py`, `cfd_pipeline.py`, `cfd_run_monitor.py`, `cfd_time_normalization.py`|
|`modules/experiments/qa/cfd_consistency_visual_retry.py`|答案解释不一致后的有限回看重试实验。|`cfd_caption_clips.py`, `cfd_json_output.py`, `cfd_long_video_test.py`, `cfd_pipeline.py`, `cfd_run_monitor.py`, `cfd_time_normalization.py`|
|`modules/experiments/qa/cfd_online_description_answer.py`|在线模型只读独立局部视觉描述的实验。|`cfd_caption_clips.py`, `cfd_json_output.py`, `cfd_long_video_test.py`, `cfd_pipeline.py`, `cfd_time_normalization.py`|
|`modules/experiments/qa/cfd_timestamp_perception.py`|生成独立时间点描述，诊断多画面汇总问题。|`cfd_caption_clips.py`, `cfd_consistency_visual_retry.py`, `cfd_long_video_test.py`, `cfd_run_monitor.py`|

### 时间换算对照

浏览目录：`modules/experiments/time/`

|实际源码路径|功能|直接项目import（静态分析）|
|---|---|---|
|`modules/experiments/time/cfd_time_notes_ab.py`|问题前是否补充分秒换算注释的对照。|`cfd_caption_clips.py`, `cfd_json_output.py`, `cfd_long_video_test.py`, `cfd_pipeline.py`|
|`modules/experiments/time/cfd_istanbul_time_ab.py`|早期十分钟样本Q04时间换算对照。|`cfd_caption_clips.py`, `cfd_json_output.py`, `cfd_mcq_test.py`, `cfd_time_normalization.py`|

### 排序辅助工具

浏览目录：`modules/experiments/sequence/`

|实际源码路径|功能|直接项目import（静态分析）|
|---|---|---|
|`modules/experiments/sequence/cfd_sequence_tool.py`|确定性排序证据匹配，本身不看图片、不调用模型。|无/不适用|
|`modules/experiments/sequence/cfd_sequence_adapter.py`|把显式选项列表转换成排序工具的结构化输入。|`modules/experiments/sequence/cfd_sequence_tool.py`|
|`modules/experiments/sequence/cfd_sequence_demo.py`|指定电影Q15的排序工具演示。|`cfd_caption_clips.py`, `cfd_long_video_test.py`, `cfd_run_monitor.py`, `cfd_sequence_adapter.py`, `cfd_sequence_tool.py`, `cfd_time_normalization.py`|

### 旧批量或指定样本启动器

浏览目录：`modules/experiments/batch/`

|实际源码路径|功能|直接项目import（静态分析）|
|---|---|---|
|`modules/experiments/batch/cfd_batch_ktv.py`|旧五视频全流程批量启动器，包含历史模板依赖和较多附加规则。|无/不适用|
|`modules/experiments/batch/cfd_next_video.py`|早期单个新视频问答排队启动器。|`modules/evaluation/cfd_memory_qa_compare.py`|
|`modules/experiments/batch/cfd_monitored_retest.py`|电影20题全流程重测，包含计时、GPU与JSON适配。|`cfd_caption_clips.py`, `cfd_json_output.py`, `cfd_long_video_test.py`, `cfd_pipeline.py`, `cfd_run_monitor.py`, `cfd_time_normalization.py`, `cfd_token_accounting.py`|
|`modules/experiments/batch/cfd_memory_first_online.py`|电影20题记忆优先、在线模型负责回看的旧启动入口。|`modules/experiments/batch/cfd_monitored_retest.py`|
|`modules/experiments/batch/start_throne_deepseek.py`|交互输入Key后启动蜘蛛巢城诊断的旧入口。|无/不适用|

### 逻辑与模拟测试

浏览目录：`modules/checks/`

|实际源码路径|功能|直接项目import（静态分析）|
|---|---|---|
|`modules/checks/test_cfd_answer_contract.py`|逻辑/模拟请求测试；验证 cfd_answer_contract 相关行为。|`cfd_pipeline.py`, `test_cfd_pipeline.py`|
|`modules/checks/test_cfd_cloud_caption_guard.py`|逻辑/模拟请求测试；验证 cfd_cloud_caption_guard 相关行为。|`modules/experiments/caption/cfd_cloud_caption_guard.py`|
|`modules/checks/test_cfd_cloud_frame_first.py`|逻辑/模拟请求测试；验证 cfd_cloud_frame_first 相关行为。|`cfd_cloud_frame_first.py`, `cfd_run_monitor.py`|
|`modules/checks/test_cfd_consistency_visual_retry.py`|逻辑/模拟请求测试；验证 cfd_consistency_visual_retry 相关行为。|`cfd_consistency_visual_retry.py`, `cfd_run_monitor.py`, `test_cfd_pipeline.py`|
|`modules/checks/test_cfd_evidence_scope.py`|逻辑/模拟请求测试；验证 cfd_evidence_scope 相关行为。|`cfd_evidence_scope.py`, `cfd_pipeline.py`|
|`modules/checks/test_cfd_json_output.py`|逻辑/模拟请求测试；验证 cfd_json_output 相关行为。|`cfd_json_output.py`, `cfd_pipeline.py`|
|`modules/checks/test_cfd_ktv_offline.py`|逻辑/模拟请求测试；验证 cfd_ktv_offline 相关行为。|`modules/offline/cfd_ktv_offline.py`|
|`modules/checks/test_cfd_long_video_test.py`|逻辑/模拟请求测试；验证 cfd_long_video_test 相关行为。|`modules/evaluation/cfd_long_video_test.py`|
|`modules/checks/test_cfd_mcq_test.py`|逻辑/模拟请求测试；验证 cfd_mcq_test 相关行为。|`modules/evaluation/cfd_mcq_test.py`|
|`modules/checks/test_cfd_mcq_visual.py`|逻辑/模拟请求测试；验证 cfd_mcq_visual 相关行为。|`cfd_mcq_test.py`, `cfd_mcq_visual.py`|
|`modules/checks/test_cfd_offline_pipeline.py`|逻辑/模拟请求测试；验证 cfd_offline_pipeline 相关行为。|`cfd_caption_clips.py`, `cfd_caption_events.py`, `cfd_offline_pipeline.py`|
|`modules/checks/test_cfd_pipeline.py`|逻辑/模拟请求测试；验证 cfd_pipeline 相关行为。|`modules/online/cfd_pipeline.py`|
|`modules/checks/test_cfd_router_contract.py`|逻辑/模拟请求测试；验证 cfd_router_contract 相关行为。|`cfd_json_output.py`, `test_cfd_pipeline.py`|
|`modules/checks/test_cfd_run_monitor.py`|逻辑/模拟请求测试；验证 cfd_run_monitor 相关行为。|`modules/monitoring/cfd_run_monitor.py`|
|`modules/checks/test_cfd_sequence_adapter.py`|逻辑/模拟请求测试；验证 cfd_sequence_adapter 相关行为。|`cfd_sequence_adapter.py`, `cfd_sequence_tool.py`|
|`modules/checks/test_cfd_sequence_tool.py`|逻辑/模拟请求测试；验证 cfd_sequence_tool 相关行为。|`modules/experiments/sequence/cfd_sequence_tool.py`|
|`modules/checks/test_cfd_split_pipeline.py`|逻辑/模拟请求测试；验证 cfd_split_pipeline 相关行为。|`modules/offline/cfd_split_pipeline.py`|
|`modules/checks/test_cfd_time_normalization.py`|逻辑/模拟请求测试；验证 cfd_time_normalization 相关行为。|`modules/online/cfd_time_normalization.py`|
|`modules/checks/test_cfd_token_accounting.py`|逻辑/模拟请求测试；验证 cfd_token_accounting 相关行为。|`cfd_json_output.py`, `cfd_token_accounting.py`|
|`modules/checks/test_start_throne_deepseek.py`|逻辑/模拟请求测试；验证 start_throne_deepseek 相关行为。|无/不适用|

## 依赖分析的边界

表格来自AST扫描，覆盖函数内的普通import，但不保证覆盖动态import、脚本命令字符串、笔记本代码、旧manifest中的绝对路径和源码哈希。不能仅因为没有静态入边就删除文件。

本轮迁移并修改了源码的路径适配部分；没有改写历史结果，也没有移动权重、记忆或笔记本。完整旧源码可从迁移快照恢复。机器可读清单见 `docs/python_modules.json`。


## 可选 ASR（2026-12-06）

| 模块 | 职责 |
|---|---|
| modules/offline/cfd_asr.py | 本地转写、视频时间原点、指纹缓存、无音轨处理、独立子进程 |
| modules/online/cfd_asr_memory.py | 只读转写、问题BM25、已选事件读取、字符预算与审计 |
| modules/checks/test_cfd_asr.py | 关闭请求等价、缓存、时间对齐、原文问答适配器兼容回归 |

本节列出新增模块；上方机器扫描记录属于此前源码整理快照，当前入口以module_paths.json为准。配置见 [ASR说明](ASR.md)。
