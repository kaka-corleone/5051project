# 一次启动离线索引

/root/miniconda3/bin/python /root/autodl-tmp/CFD/cfd_offline_pipeline.py "/root/autodl-tmp/CFD/test/test4(10min).mp4" --max-event-seconds 120

或打开07_offline_pipeline.ipynb，运行唯一代码单元格。

cfd_caption_events.py是独立粗粒度模块；统一入口自动执行切分、服务检查、细粒度描述和粗粒度描述。使用CPU的TransNet环境和base中的8B客户端，无需切换环境。

默认不启用额外事件上限。120秒上限明确为工程变体。所有配置在cache/<视频名>/experiments/<配置ID>/隔离保存。文字描述均从画面以1 FPS生成，不用音频。

模型服务自动启动时使用32K上下文；如果服务已运行，会检查模型ID和上下文，不会强制停止用户已有服务。

中断后重新执行同一命令会复用有效缓存。源视频或提示词改变会拒绝错误复用。使用新的提示词时应保留旧缓存后更换配置目录。

在线问答不在此离线命令中调用。完整问答模块cfd_pipeline.py可使用最终index_manifest.json中的cache_dir作为双轨记忆输入。

事件TAGS按原文最多60项约束处理：流式达到完整60项后停止；已有正文完整、仅TAGS溢出的诊断可恢复并截取60项，原始输出保留在_diagnostics。stop之外的tags_limit/tags_limit_recovered标记在记录中明确区分。
