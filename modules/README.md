# 按功能组织的实际源码

这里的Python文件现为真实源码，不再是软链接。

- offline：镜头切分、候选选帧、双层记忆生成。
- online：问答循环、JSON适配、原文答题与路由适配、时间换算。
- monitoring：GPU、耗时、token、实时状态。
- evaluation：评测、评分和结果对照。
- experiments：caption、问答、时间、排序和旧批量实验。
- checks：测试。

可以直接运行这里的脚本，也可以从项目根目录使用 `python run.py 模块名 [参数]`。
跨目录的旧模块名导入由根目录project_paths.py统一配置。新笔记本首次运行时先调用project_paths.bootstrap()。
详见根目录README与docs/PYTHON_MODULES.md。
