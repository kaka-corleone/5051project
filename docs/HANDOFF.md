# CFD 项目交接摘要

更新日期：2026-12-06（ASR补充）。供新 Codex 对话接续工作。先读本文件，再读项目根目录 README.md；模块清单见 docs/PYTHON_MODULES.md。

## 1. 目标与当前任务

用户在复现 CFD（Caption-once, Frames-on-Demand）长视频问答项目，已经完成多轮工程实验。最近任务是整理源码、相对路径、交付入口和依赖文件，让别人可以复现。

**当前优先事项：短视频完整分支和一条长视频的重构后离线全流程/三题在线回归已完成。长视频1/3正确，程序错误0；下一步建议诊断该视频800-1/800-3的证据缺口与检索/回看覆盖，不扩大测试。** 用户希望自己启动，通过报错再协助修复；目前没有授权启动新的大规模 benchmark 或额外调参实验。

论文：https://aclanthology.org/2026.emnlp-main.422.pdf 。原文提示词表：21事件描述、22片段描述、23答题、24定位、25路由。

## 2. 服务器与本地位置

最新连接（之前其他端口均为旧地址）：

```bash
ssh -p 47600 root@connect.westc.seetacloud.com
```

- 实际项目在远程 `/root/autodl-tmp/CFD`；近期所有源码、README、笔记本和依赖改动都在服务器完成。
- Codex 本地工作目录为 Windows `D:\CFD`，不能假定本地与服务器自动同步。本会话本地下载件主要在临时目录，不是服务器项目的镜像。
- 本会话已成功使用临时 SSH 身份连接新服务器。新对话不保证继承该认证；如无法连接，使用用户的现有 SSH 配置，或给用户终端命令。不要索取/输出 API Key 或读取其他进程环境以找 Key。
- SSH 地址是启动连接用的环境信息；代码和README内的项目文件引用应继续采用相对路径。
- 当前 Windows 客户端已确认可用的临时身份：PowerShell 中 `ssh -i "$env:TEMP\codex-autodl-18131-20261203" -p 47600 root@connect.westc.seetacloud.com`。只记录文件位置，不记录私钥内容；临时文件可能被清理。默认 `~/.ssh` 没有这把密钥，需显式传 `-i`。


- 2026-12-04切换到westc:47600后，SSH临时身份可用、项目源码及交接文档存在；但本次核查 `outputs/demo_long_20261204_180724/` 的summary/manifest/status与qa结果均未找到，不能仅凭目录存在认为实验文件迁移完整。继续诊断前先核对迁移/备份；不要用新实验覆盖或冒充旧结果。

## 3. 当前目录与启动入口

根目录只保留启动/路径支持 Python 文件：

- `run.py`：统一脚本入口，例如 `python run.py --list`、`python run.py test`。
- `project_paths.py`：按自身位置找项目根目录、读取 `module_paths.json`、配置模块和子进程搜索路径、定位解释器。
- `sitecustomize.py`：项目根目录启动 Python 时兼容导入。
- `module_paths.json`：旧模块名到分类后实际源码的映射。

67个 Python 文件已实际迁入 `modules/`：47个功能模块、20个测试文件；不是导航软链接。主要目录为 offline、online、monitoring、evaluation、experiments（caption/qa/time/sequence/batch）和 checks。

**新用户交互入口：根目录 `CFD_demo.ipynb`**，四部分依次是配置视频、生成记忆、运行问答、查看结果。需要从项目根目录启动 Jupyter，并选择 base 对应 Python 内核。更换源码布局后重启旧内核，避免缓存旧模块。

原16个编号笔记本已移到 `archive/notebooks/20261204_172314/`，文件和历史输出保留，manifest记录原位置及SHA256。归档笔记本仍按项目根目录解释相对路径；不是按序号全部执行的教程，尤其11号包含很多相互独立的历史实验。

其他历史源码备份：`archive/code_backups/20261204_083521/`；迁移前源码快照：`archive/layout_migration_20261204_084731/`。不删除旧 outputs/cache，实验启动器可能仍依赖它们。

## 4. 核心模块

| 文件 | 作用 |
|---|---|
| modules/offline/cfd_split_pipeline.py | TransNetV2镜头切分、事件合并、30秒片段区间和时间戳 |
| modules/offline/cfd_ktv_offline.py | 当前KTV离线总流程、特征、选帧、双层记忆、断点及监控 |
| modules/offline/cfd_caption_clips.py | 共用caption请求、复读/长度诊断、重试及片段记忆 |
| modules/offline/cfd_caption_events.py | 普通1FPS事件记忆 |
| modules/offline/cfd_offline_pipeline.py | 普通1FPS离线编排和本地服务检查 |
| modules/online/cfd_pipeline.py | 在线记忆优先、定位、补细粒度、路由和图片回看核心 |
| modules/online/cfd_original_answer_ktv_five.py | `install(run_dir)`为新视频安装当前原文答题配置；其launch是旧五视频入口 |
| modules/online/cfd_paper_router_test.py | 提供原文路由格式契约，不能因名字含test就删掉 |
| modules/online/cfd_json_output.py | JSON模式、有限格式重试、解析修复 |
| modules/online/cfd_time_normalization.py | 将问题里明确分秒表达补充为秒 |
| modules/monitoring/cfd_run_monitor.py | 阶段时间和逐秒本地GPU采样 |
| modules/monitoring/cfd_token_accounting.py | API token报告，保留usage缺失信息 |

`vendor/ktv/`保留已验证KTV选帧函数源码与来源记录，不再依赖埋在旧 outputs 的上游脚本。

## 5. 目前的实际配置

这是工程适配版，不能宣称完全复现论文实验条件。

- 本地离线：Qwen3-VL-8B-Instruct，BF16权重与KV，未量化KV。
- KTV：全视频1FPS候选缩略图（448px），DINOv2-Large特征、KMeans代表帧，选后按时间排序。30秒片段8帧，事件预算8×ceil(事件秒数/30)。不是完整KTV token pruning实现。
- 切分：30秒细粒度片段、60秒事件合并阈值，工程额外设置120秒事件上限。
- caption：temperature=0.7、top_p=0.8、top_k=20、seed=42、presence_penalty=1.5。有限重试的(max_tokens,repetition_penalty)依次为(2048,1.0)、(2048,1.05)、(4096,1.1)、(2048,1.2)、(2048,1.3)。
- 当前不启用“本地复读后转在线caption”的实验功能。
- 在线问答/定位/路由/图片回答：当前配置模型字符串为 `deepseek-flash`，图片支持依赖API端实际能力。
- 始终记忆优先；每题最多5次迭代、每事件8帧、画面FIFO容量16帧、回看候选0.1FPS、图片最长边896、max_output_tokens=4096。
- 使用原文答题/定位/路由主体和JSON格式适配；当前原文适配器不启用额外语义匹配、范围审查或强制双层记忆读取。直接实例化旧CFDPipeline或运行旧batch仍可能启用不同规则。
- 时间换算启用；不等于强制定位到正确事件。
- 最终预算兜底可给出选项且Confidence=false；不能把兜底答对当作已找到充分证据。
- 默认不使用ASR或外部字幕；可选ASR扩展见第11节，可见画面字幕也可能被caption读到。
- API Key通过getpass隐藏输入，只在进程内存保留；新内核需要重新输入。

## 6. 环境与服务

当前已记录环境：Ubuntu22.04，48GiB RTX4090/vGPU；主环境base Python3.12.3。此前核对的主解释器是 `/root/miniconda3/bin/python`。旧名为cfd的环境未装齐torch，不选它作为演示内核。

根目录 `requirements.txt` 已创建并固定主要直接依赖：torch2.8.0+cu128、torchvision0.23.0+cu128、vLLM0.11.0、transformers4.57.6、openai3.59.0、av19.0.2、NumPy2.2.6，以及KTV和Jupyter依赖。含PyTorch cu128额外索引。

```bash
conda activate base
python -m pip install -r requirements.txt
```

**TransNetV2是独立Python3.10环境**，不要把TensorFlow装进Python3.12主环境：

```bash
conda create -n transnet python=3.10 -y
conda run -n transnet python -m pip install -r docs/environment/requirements-transnet.txt
```

该文件固定tensorflow-cpu2.15.1和NumPy1.26.4。README已包含独立环境原因、安装、验证及内核选择。requirements是直接依赖版本清单，不是完整传递依赖锁文件，尚未在全新机器重装验证；现有环境正常则不要无故重装。

在独立终端先启动模型服务；已有正确服务则复用：

```bash
vllm serve ./models/Qwen3-VL-8B-Instruct \
  --served-model-name qwen3-vl-8b \
  --host 127.0.0.1 --port 8000 \
  --dtype bfloat16 --gpu-memory-utilization 0.85 \
  --max-model-len 32768 --max-num-seqs 1 \
  --mm-processor-cache-gb 0
```

最后的参数关闭图像预处理缓存，规避曾出现的cached mm_hash断言；与KV量化无关。当前ensure_service自动启动也包含该开关。HTTP models接口成功不等于模型一定能生成。

## 7. 已验证内容和证据边界

重构时：147个逻辑/模拟请求测试通过；67个模块导入通过；统一入口、独立路径启动及复制项目后的源码定位检查通过。新演示的单元格语法、nbformat、无执行输出、初始化目录和相对数据链接检查通过；16个归档笔记本文件哈希核对通过。README和16个旧笔记本代码中的固定项目路径已改为相对路径。

2026-12-04已检查用户实际运行结果：`outputs/demo_20261204_173444_703574/`，视频`test/test2.mp4`约55秒。离线status=complete，生成2条片段、1条事件记忆，耗时63.356秒。在线单题用时6.521秒，error=null，Confidence=true，Answer=A，返回Running；总在线token1202，图片提交0。计时/GPU/token/问答轨迹文件均存在。该测试说明离线到在线文字回答的基本链路已跑通；未触发定位补查/回看，不能声称图片分支本次已验证。问题“What activity is shown in the video?”较宽泛，只是接口冒烟测试，不作为准确率评测。新机器requirements尚未全新安装验证，未启动新benchmark。

历史实验中，最新“原文答题主体+KTV五个长视频”15题9对（60%），程序错误0；8题Confidence=true其中4题对，7题不确定其中5题兜底答对；8题触发回看，共16次视觉调用；问答约203.222秒，在线1,610,485tokens。这是很小的工程样本，不是论文全量结果。

结果指针：`outputs/videomme/latest_original_answer_ktv_five.json`。旧模板/索引JSON可能仍含绝对路径；不能假定搬服务器后可直接续跑旧冻结实验。不要为了绕过校验改写历史源码哈希。

2026-12-04后续验证：以指定临时SSH身份成功连接；核对vLLM运行参数含 `--mm-processor-cache-gb 0`。实际执行 `CFD_demo.ipynb` 配置、已完成记忆复用、结果展示单元格通过，证据在短视频运行目录的 `notebook_reuse_validation.json`；没有重新生成离线记忆。在线新增衣服颜色题在首次请求前失败，记录在 `qa/20261204_175837_395465/`，随后已从用户保存的notebook输出确认异常为 `Expected exactly one removable extra evidence guard`。独立模拟复现发现同一内核重复 `install()` 会叠加类并第二次删除同一guard，报 `Expected exactly one removable extra evidence guard`，零API请求。已修复为始终从原始基类创建适配器；增加重复安装、切换运行目录提示词快照、重复安装后视觉分支三项回归，`python run.py test` 共150项通过（逻辑/模拟测试，不是模型评测）。修复前文件备份及修复记录见 `outputs/notebook_install_fix_20261204_180125/`。现有用户内核须重启一次后重跑；该修复时真实定位/图片回看尚待验证；后续短视频实测已完成，见下段，长视频回归仍未执行。当前建议用原RUN_DIR问长发男子持枪坐在干草上时衬衫大花朵的颜色，选项 White/Red/Blue/Black；整件花衬衫包含多色，原“衬衫是什么颜色”题不够明确。人工核对画面保存在原RUN_DIR的 `review_frames.jpg`，参考判断不得放进模型提示词。

2026-12-04短视频真实回看验证已完成：用户重启内核后运行花朵颜色题，结果目录 `outputs/demo_20261204_173444_703574/qa/20261204_180318_707682/`。轨迹为事件记忆不确定 → 唯一剩余事件定位（`only_remaining_event`，无模型定位API）→ 读取2条片段记忆仍不确定 → 路由YES → 提交0/10/20/30/40/50秒共6帧 → `visual_confident`，B/Red、Confidence=true、Time Period=[[40,50]]、error=null。人工核对40秒画面一致，不是预算兜底；未强制路由或回看。4次API响应，7297总token（prompt7024、completion273），usage缺失0，问答7.852秒，监控7.857秒，全卡显存采样峰值35.963GiB。轨迹、token、计时和GPU文件完整，另保存 `validation_summary.json`。这是复用此前离线记忆的短视频分支验证，不是单次重新生成全流程；单事件未检验模型在多个事件中定位的能力，也不代表准确率评测。下一步由用户启动一条已有长视频样本回归，不启动新批次或全量测试。


2026-12-04下一步已执行单条长视频离线回归：纸牌视频 `Cb91B0wZYLE`（2016.63秒），新目录 `outputs/demo_long_20261204_180724/`，通过SSH后台进程读取当前CFD_demo.ipynb并执行实际配置/离线单元格；用户插入了单元格，验证驱动初次按编号选错、计算前退出，已改为按代码内容定位后重新启动。完整离线654.013秒、20条事件、68条片段、2017张候选；片段69次请求（1次token_limit后成功），事件20次请求无重试，采样显存峰值39.575GiB。索引校验、notebook记忆复用与结果展示均通过，记录在 `regression_manifest.json` / `notebook_reuse_check.txt`；未读取参考答案。在线固定官方800-3题，等待用户在原notebook运行第3部分隐藏输入Key；尚未验证该长视频多事件定位，也未启动其他视频。启动信息与问题选项保存在 `outputs/long_notebook_validation_current.json`。完成后先保存预测再评分。


2026-12-04长视频单题在线回归已完成：用户在notebook运行官方800-3，结果目录 `outputs/demo_long_20261204_180724/qa/20261204_182054_746587/`。完整轨迹为初始不确定→5次真实模型定位（20个候选事件逐步排除，探索15/16/12/19/14）→5次片段补充→路由YES/YES/NO/YES/NO→3次图片回答→预算兜底。24帧抽取、累计32张图片提交，20次API响应、141094token、39.890秒，error=null，无格式校正重试。最终D、Confidence=false；预测保存后才读参考答案C，评分0/1。程序执行/持久化和多事件定位调用验证通过，不代表定位选对或答案正确。原记忆哈希未变；另保存evaluation.json及更新regression_manifest.json。没有重跑或调参，也未跑该视频800-1/800-2；本次只是单题流程回归，不能报告为整视频三题成绩。建议下一步复用这次长视频记忆，按官方顺序补800-1、800-2，固定保留800-3已有预测，再汇总3题；之后才进入第10节诊断计划，仍不扩展其他视频。


已获用户同意补800-1/800-2；辅助脚本 `outputs/demo_long_20261204_180724/complete_remaining.py` 已准备，预检核对同一记忆/在线源码哈希，通过临时目录模拟两题持久化及重复启动保护验证。用户在当前notebook执行 `%run ./outputs/demo_long_20261204_180724/complete_remaining.py`，隐藏输入一次Key；脚本只运行剩余两题、不读参考答案、不重跑800-3，状态写入同目录 `remaining_questions_run.json`。运行结束后由Codex核查新预测、再读参考答案并汇总3题。目前准备就绪，未确认真实两题完成。


2026-12-04该长视频剩余两题已完成，三题汇总已保存 `outputs/demo_long_20261204_180724/three_question_summary.json`。800-1预测B/参考D，Confidence=false预算兜底错误，5轮检索、5次路由全部NO、图片0、116838token、36.773秒；800-2预测B/参考B，Confidence=true、clip_confident，1轮检索、图片0、23557token、3.812秒；保留先前800-3预测D/参考C、Confidence=false错误、3次图片回答、141094token、39.890秒。合计1/3（33.3%），程序错误0，确定回答1题且答对，不确定兜底2题均错；41次API响应、281489token、在线80.475秒，24帧抽取/累计32张图片提交，无usage缺失。运行顺序800-3→800-1→800-2，均使用同一新记忆/配置，哈希复查未变；没有重跑挑选结果。预测先保存再读各题参考答案，辅助脚本不读答案。800-1有一次额外定位尝试（6次模型定位调用、5轮检索），程序最终正常完成，不能把模型定位调用次数等同检索轮次。用户要求的单长视频三题回归已完成；下一步建议只诊断800-1/800-3的证据与定位/回看覆盖，不扩展其他视频，也不调参混入当前回归结果。

## 8. 下一步按顺序做

1. **已完成短视频基本链路，保留该结果作回归基准。后续复测时** 从项目根目录打开CFD_demo.ipynb，选base内核，第一格用`sys.executable`确认解释器。把VIDEO改成存在的短视频（此前建议test/test2.mp4，约55秒；先确认存在），填写实际问题与选项。
2. 检查本地8B服务已用正确参数启动，执行第2部分生成记忆。记录它打印的RUN_DIR；不要反复运行配置格创建新目录。如果失败，先看status.json、offline.log及具体traceback，只修复实际故障。
3. **短视频本项已完成（见第7节最新记录）；长视频仍需回归**：复用同一RUN_DIR的记忆，对确实需要细节补充或画面的新问题执行第3部分，用户隐藏输入Key。验证文字读取、定位/路由/必要回看与结果持久化。简单题可能直接从记忆回答，这是正常情况；要验证回看分支，再选确需视觉细节的题，不能伪造或强制把路由YES算作正常流程。
4. 执行第4部分，检查阶段耗时、显存采样峰值、重试统计、问答轨迹及token_usage.json。模型输出须和视频人工核对，程序不报错不等于答案正确。
5. 若短视频完整跑通，再选一条已有Video-MME样本做重构后的回归。参考答案只在预测保存后评分，不能进入模型提示词。是否扩大测试由用户决定，不直接启动剩余视频或900视频全量。
6. 记录这次真实验证结果和任何修复，再更新README/本交接摘要。当前不优先新增ASR、开放题、模型替换、并发或进一步采样优化。

## 9. 已知注意事项

- 本地caption曾重复生成；现有检测与有限重试会增加耗时，不无限重试。
- 在线模型也曾复读，转在线不保证自动解决；当前离线不启用在线fallback。
- 多道题缺少对白/因果证据；稀疏选帧也可能漏掉动作。正确区分记忆缺证据、检索选择错误、路由拒绝、模型理解错误和JSON格式错误。
- 早停、严格证据约束和兜底会影响准确率；不要把历史不同配置混成一次对比。
- --resume只适用于已完成候选/特征/选帧缓存的任务，更早中断不能盲目续跑。已完成的同一RUN_DIR直接复用索引。
- GPU统计是整张本地卡，含常驻vLLM；峰值是采样最大值，无法观测在线模型服务器GPU。
- 模型文件、TransNet代码和LFS权重、ffmpeg/ffprobe属于另外准备的运行资源，pip requirements不下载这些内容。
- 原16个笔记本与源码备份已经归档，无需重新整理或再删除。只有CFD_demo.ipynb应在根目录作为新用户演示入口。

## 10. 流程回归之后的诊断与优化计划

以下是用户要求保留的后续计划，尚未执行；先完成第8节的回看分支验证及长视频回归，再开展诊断。保留当前无ASR视觉配置作为对照，不用新实验覆盖历史结果。

1. **固定当前问答版本。** 使用原文答题、定位和路由主体，保留JSON格式与有限重试保障，作为后续对照基线。记录源码哈希、提示词、记忆、模型、采样和预算；不要把旧语义匹配或范围审查混入当前版本。
2. **对历史六道错题做“指定正确片段”的诊断。** 从 `outputs/videomme/latest_original_answer_ktv_five.json` 指向的比较结果中核对六道错题，人工确认相关视频时间段。直接让在线模型看该段画面，暂时跳过自动定位和路由。只提供问题、选项及视觉证据，不把参考答案或答案暗示送入模型。保存指定区间、取帧时间、模型输入输出、token和耗时。
3. **根据诊断结果区分原因。** 指定片段后答对，优先检查自动检索、定位或回看覆盖；仍答错，先核对采样是否足以呈现关键动作，再检查是否需要对白/旁白，或属于模型理解问题。单次答对或答错只是诊断线索，不能单独断言唯一原因。这些人工指定片段实验不计入正常自动流程准确率。
4. **针对信息来源补证据。** 影视动机、纪录片科学解释等题，可优先测试带时间戳的字幕或ASR；纸牌魔术应检查连续动作和解说，而不是只增加相似静态帧。ASR属于后续扩展版，用户此前以继续复现为主；到执行阶段确认实验范围，单独记录资源开销与结果，不与原文无字幕视觉配置混报。
5. **再做小规模对照。** 比较关键事实是否进入证据、是否减少自信误答，并同时报告覆盖率、回看、token和时间。随后使用未参与调参的视频检验，避免只修好这六题；不直接启动全量benchmark。

参考历史六题ID：800-1、615-1、703-1、703-3、877-2、660-1。执行前以保存的comparison和题目/答案文件核对，不能只凭本摘要重建题干或参考答案。


## 11. 2026-12-06 可选 ASR 接入与回归

ASR已接入，默认关闭。新增 modules/offline/cfd_asr.py、modules/online/cfd_asr_memory.py 和11项逻辑/模拟回归；可选依赖在 docs/environment/requirements-asr.txt，配置与时间／缓存边界见 [ASR说明](ASR.md)。

离线先生成指纹化转写缓存，在线只按问题和模型选择的事件读取，最多12,000字符。普通1FPS和KTV入口均支持；不重写既有视觉记忆。演示 notebook 保留配置、生成记忆、问答、结果四部分，发布件清除执行输出及历史实验快捷单元格。服务器个人实验笔记本另行保留，未被发布版本覆盖。

原十视频30题两组对照已完成：无ASR22/30，有ASR23/30；自信且正确14→22、自信误答4→5、兜底12→3。在线277.92→86.19秒，总token2,515,008→892,053；一次性ASR准备630.66秒另计。8条KTV的24题17→18正确，2条早期1FPS的6题5→5。原五视频本轮仍9/15。360次实际响应，1次格式重试恢复，程序错误0。

所有60份新预测保存后评分，参考答案不进入检索或模型；源码、媒体和记忆指纹复查通过。样本为已见开发回归，原音频尚未逐段独立听证。完整记录、30题配对摘要与解释见 [ASR回归](experiments/ASR_REGRESSION_20261206.md)。研究中的通用证据核查器不属于本次发布，未参与这轮ASR对照。

后续优先验证选项与理由对齐、对白人物和因果定位；不要仅因更多Confidence=true或更少token认定已解决可靠性。ASR继续保留可选开关，视觉基线仍可单独使用。
