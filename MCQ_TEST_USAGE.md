# 选择题索引测试

入口：06_mcq_index_test.ipynb，内核 Python (CFD reasoning)。
依次执行：初始化 → 题号选择 → API配置 → 问答 → 评分。
SELECTED_IDS=["Q01"] 测一道；设为None测试全部10道。
问答格会真实调用DeepSeek。程序创建阶段只做模拟与本地校验，没有发送这份索引给外部API。

提示词：使用prompt/answer_prompt_original.txt（用户保存的论文表23原文），仅替换两个占位符并归一化占位符内的换行。
输入：cache/test4(10min)/clip_memory.json，共23条片段记忆。
本次评估是片段文字索引测试，不是完整CFD三层记忆推理或正式数据集评测。

题目与参考答案分开。模型只收到question/options和索引；参考答案仅在score_run调用时读取。
Q09、Q10视频可答，但当前索引遗漏相关信息，应检验模型能否拒答。

结果：outputs/mcq_index_test/test4(10min)/run_<时间戳>/ 下的run.json、每题JSON与evaluation.json。
记录原始输出、解析答案、置信度、证据区间、耗时、token用量、响应模型名及输入哈希。

原文要求Python元组时间区间，模型可能混用JSON布尔值；解析器已兼容，且不使用eval。
错误会保存并默认停止，可仅选择失败题重试；不存在静默重新跑完整批次。
