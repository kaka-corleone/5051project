# 切分 Pipeline

入口：05_split_pipeline.ipynb，内核 Python (transnet)。
默认输入：test/test4(10min).mp4。

命令行：
/root/miniconda3/envs/transnet/bin/python /root/autodl-tmp/CFD/cfd_split_pipeline.py "/root/autodl-tmp/CFD/test/test4(10min).mp4"

参数：--threshold 0.5 --minimum-event-seconds 60 --clip-seconds 30。
可选 --max-event-seconds 120 为实用长度限制，明确偏离论文默认。
可选 --export events / clips / both 导出实际视频。默认只生成时间区间；导出视频不含音频，并重新编码以避免关键帧复制导致的切点偏移。

输出：cache/<视频名>/segmentation/ 下的 shots.json、events.json、clip_intervals.json、scenes_frames.txt、预测数组、时间戳和manifest。variants/<配置ID>/保存各配置的区间和可选视频。manifest记录视频和权重哈希、阈值、合并规则和转场帧归属。

模型推理使用CPU，不占本地8B的GPU。逐帧缩小至48x27检测边界；它不使用描述模型的1 FPS采样。原始帧时间戳用于映射边界，兼容可变帧率。转场空隙归入前段，最终区间连续覆盖全视频。

合并采用短于60秒的镜头并入前一个事件。首个短镜头先保留；连续短镜头可合并成一个长事件。该边界行为是当前实现对论文文字规则的解释，不等于已获得作者原始代码。

缓存按视频内容、路径、权重和ffmpeg版本校验；配置改变时复用预测但重新生成区间。更改区间后，需要重新生成相应描述记忆。

这是离线切分组件，不生成文字描述，不执行DeepSeek请求。
