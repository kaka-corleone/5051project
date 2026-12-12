# CFD 复现项目：使用与交接说明

## 开发日志：功能演进与模型选择

这部分记录为什么引入各项改动，以及测试后保留或暂缓的原因。本项目是CFD的工程复现与适配，不是原论文所有模型和实验条件的完全复刻。

### 功能演进

| 阶段 | 功能 | 为什么添加 | 当前结论与状态 |
|---|---|---|---|
| 前期复现 | 离线双层记忆、在线按需回看 | 避免每道题重新处理整段视频，先检索文字，必要时再读图 | 已跑通完整流程，正式入口为CFD_demo.ipynb |
| 记忆生成优化 | KTV关键帧选择 | 相邻画面大量重复，增加生成负担，并可能诱发重复描述或复读 | 保留DINOv2＋KMeans代表帧选择；未使用原KTV完整视觉token剪枝。本轮没有无KTV对照，未单独量化效率增幅 |
| 2026-12-05起 | ASR语音文字证据 | 仅靠画面描述会漏掉对白、旁白、名称和原因等语言信息 | 已加入可选开关。300题中KTV＋ASR由193题提高到208题，兜底次数65→25；仍存在自信答错 |
| 2026-12-09 | 视觉工作记忆W跨轮传递 | 已看图片应参与下一轮定位与细记忆回答，避免后续探索丢失已有视觉线索 | 保留FIFO16跨轮携带；这会重复提交图片，重复输入仍产生API费用 |
| 2026-12-09 | event_id定位与已探索事件排除 | 模型生成时间段时可能返回非法区间，或反复选择同一事件 | 用合法事件ID查表取精确区间，并排除已探索事件；解决协议/循环问题，不保证语义定位一定正确 |
| 预算实验 | FR自适应视觉预算 | 不同问题需要的画面数量不同，尝试把预算分配给更需要视觉信息的问题 | Demo可选，默认关闭。当前按4／8／16个唯一源帧计数，重复携带同帧不扣额度，不强制回看 |
| 2026-12-11 | FR预算口径修正及300题复测 | 早期按图片提交次数计预算，重复携带会提前耗尽额度，与预期不符 | 改为唯一帧后，无ASR/有ASR的FR组为191/208题，对照为193/208题；仍未提高总体准确率，主要体现为画面预算控制 |
| 可靠性实验 | 自信答案的证据核验 | 尝试缓解过早自信停止、答案与理由矛盾等问题 | 本地实验增加调用与耗时，未稳定提高命中率，暂不作为正式Demo默认功能 |
| 吞吐量实验 | 多视频并发生成记忆 | 单视频顺序构建记忆吞吐量偏低，希望共享本地模型服务并发处理 | 已进行本地4/6路测试；本次公开Demo仍为单视频入口，并发实验未包含在本次FR发布中 |
| 2026-12-12 | Demo开关、文档与笔记本整理 | 让正式使用入口与历史测试分开，避免误启动已完成实验 | Demo保留USE_ASR、USE_FR可选开关；测试笔记本在服务器归档，不随本次代码发布 |

FR当前结果：KTV／KTV＋ASR／KTV＋FR／KTV＋ASR＋FR分别为 **193／208／191／208题**（各300题）。加入FR后图片提交减少约 **46.55%／20.13%**，但不能据此宣称总费用或运行时间同比下降。当前实验更支持优先采用KTV＋ASR，FR保留为可选的画面预算控制方案。

### 在线模型选择记录

| 在线模型与服务 | 测试目的 | 选择或放弃的原因 |
|---|---|---|
| DeepSeek Flash | 前期测试使用，先验证CFD流程、提示词、定位和回看接口 | 用于完成早期工程验证；后续为靠近论文的Qwen模型路线，转向Qwen系列。正式Demo目前仍保留这个客户端入口 |
| 百炼 qwen3.8-flash | 中途用于在线回答、全角色问答及思考模式开关的对照 | 作为阶段性实验配置保留记录，未作为最终300题实验配置 |
| 硅基流动 Qwen/Qwen3-VL-32B-Instruct | 尝试靠近原文Qwen3模型路线，并使用可调用的视觉接口 | 实测调用等待较长，且出现超时中断，影响整批测试效率，因此放弃继续采用该API方案；不据此判断模型本身能力不足 |
| 百炼 qwen3-vl-plus | 在视觉输入、Qwen模型路线与API运行效率之间取得折中 | 最终用于后续完整测试，采用非思考模式。它是相对接近论文模型路线的工程替代，不等于原文模型的严格复现 |

**最终实验模型与Demo默认客户端需区分：** 300题对照使用qwen3-vl-plus；当前公开Demo为兼容已有使用方式，仍默认DeepSeek Flash。本文记录模型选择过程，不表示Demo已自动切换百炼接口。

---

最后核对：2026-12-12（本次更新可选FR）。本文针对服务器实际代码编写。

新对话接续工作先读 [交接摘要与下一步](docs/HANDOFF.md)。

**路径约定：下文的项目文件路径均相对于本项目根目录（README.md 所在目录）。终端命令和Python/Jupyter示例都先在项目根目录运行；无需使用原服务器的固定项目路径。文档超链接相对于README.md解析。环境解释器由当前Conda环境或运行时自动确定。**

代码已分类：浏览 [modules/](modules/README.md) 或阅读 [完整Python功能索引](docs/PYTHON_MODULES.md)。正式源码已迁入功能目录，旧代码备份与迁移前快照均已归档。

本项目已经跑通「离线生成双层文字记忆 → 在线记忆优先问答 → 定位事件 → 读取细粒度记忆 → 视觉路由 → 有界回看 → 最终回答」流程。后续完整对照采用 **KTV 选帧生成记忆 + 原文问答/定位/路由主体 + 百炼 qwen3-vl-plus 非思考模式**；公开Demo当前保留DeepSeek Flash客户端入口。它是 CFD 的工程复现与适配版，不是论文模型、采样和全部实验条件的逐项等价实现。

论文：[Caption-once, Frames-on-Demand](https://aclanthology.org/2026.emnlp-main.422.pdf)。
原文提示词：Table 21 事件描述、Table 22 片段描述、Table 23 答题、Table 24 定位、Table 25 路由。


## 0. 整理后的启动方式

**新用户可选入口：[CFD_demo.ipynb](CFD_demo.ipynb)**。从项目根目录启动 Jupyter，选择 base 内核，依次执行配置视频 → 生成记忆 → 在线问答 → 查看结果。先按第3、4节准备环境并启动本地服务；在线问答隐藏输入 Key 并产生费用。笔记本创建独立运行目录，不依赖旧实验模板。

问答单元格支持同一内核重复运行，适配器安装不会叠加。若内核加载了2026-12-04本次修复前的代码，请重启一次内核，再设置原 `RUN_DIR` 复用记忆；不要覆盖历史运行结果。

2026-12-04演示入口实测：短视频离线记忆、文字直接回答及按需补片段/图片回看均已验证。花朵颜色题先两次不确定、路由YES，再提交6帧并正确回答，4次在线请求、7297 token、约7.85秒，程序错误0。该视频只有1个事件，定位直接选择唯一事件，尚未验证重构后多事件模型定位与长视频回归。详细证据见 `outputs/demo_20261204_173444_703574/qa/20261204_180318_707682/validation_summary.json`；单题不代表准确率评测。

长视频后续回归：`Cb91B0wZYLE`（约33.6分钟）新生成20条事件/68条片段记忆，离线约654秒。在线三题现已完成：1/3正确、程序错误0；800-2确定回答正确，800-1/800-3不确定兜底错误。共41次API响应、281489token、80.475秒，3次图片回答、累计提交32张图片。三题复用同一新记忆，保留首次结果，先保存预测再评分；这是单视频小样本回归，流程通过不能等同于答案正确。汇总见 `outputs/demo_long_20261204_180724/three_question_summary.json`。

原根目录16个编号笔记本已归档到 [历史笔记本](archive/notebooks/20261204_172314/README.md)，保留文件内容、输出和哈希，不作为正式入口。


所有正式源码均在modules下，可以直接浏览和运行，不必在根目录寻找cfd_*.py。根目录仅保留统一入口与路径支持。

```bash
# 工作目录：本项目根目录
python run.py --list
python run.py cfd_batch_status
python run.py cfd_split_pipeline ./data/example.mp4 --project-root .
python run.py test
```

也可直接执行 `python modules/offline/cfd_split_pipeline.py --help`；路径依赖按项目位置解析。笔记本（尤其整理前已开启的内核）请重启内核并先执行：

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path(".").resolve()))
from project_paths import bootstrap
bootstrap()
```

旧笔记本里直接执行根目录脚本的命令（例如 `python cfd_ktv_offline.py ...`）需要改为 `python run.py cfd_ktv_offline ...` 或新的modules实际路径。数据、权重、历史实验JSON没有被重写；tools下旧的指定样本runner不作为当前正式入口。

旧冻结运行记录的源码哈希与整理后不同，这是预期情况。不要修改旧结果伪装成同一版本；应新建运行记录。迁移前源码快照与对应哈希见archive/layout_migration_*/migration.json。

## 1. 先看哪些文件

不要按文件名中的 `original`、笔记本编号或修改时间推断整个流程采用了哪套配置。实际入口、附加规则和缓存目录共同决定行为。

| 功能 | 文件 | 实际职责与注意事项 |
|---|---|---|
| 镜头切分、事件合并、30 秒片段划分 | `modules/offline/cfd_split_pipeline.py` | 调用 TransNetV2；保留真实帧时间戳；短镜头向前合并；输出镜头、事件、片段区间和配置指纹。 |
| KTV 双层记忆离线主程序 | `modules/offline/cfd_ktv_offline.py` | 全视频抽取 1 FPS 候选帧；DINOv2-Large 提取特征；KMeans 选代表帧；本地 8B 生成片段与事件记忆；保存诊断、计时和断点。 |
| 普通 1 FPS 离线编排与模型服务检查 | `modules/offline/cfd_offline_pipeline.py` | 编排切分、细粒度、粗粒度记忆；提供 `ensure_service()`。普通 1 FPS 路线与 KTV 路线的采样、请求配置并非完全一致。 |
| 共享 caption 请求、片段记忆 | `modules/offline/cfd_caption_clips.py` | JPEG 编码、原提示词、生成请求、缓存校验、重试；`caption_request()` 也供 KTV 使用；事件 TAGS 有限截断。 |
| 普通 1 FPS 事件记忆 | `modules/offline/cfd_caption_events.py` | 读取事件区间，复用共享 caption 引擎，检查事件描述必需字段。 |
| 在线问答核心循环 | `modules/online/cfd_pipeline.py` | `CFDPipeline`、`Config`；加载双层记忆、定位、注入重叠片段、路由、回看、FIFO 画面缓存、校验和最终兜底。**直接实例化仍会附加工程证据规则。** |
| 最新原文答题配置适配器 | `modules/online/cfd_original_answer_ktv_five.py` | `install(run_dir)` 创建子进程/当前解释器内的原文答题配置：去掉新增语义匹配、额外证据 guard、范围审查与普通答题轮次提示。新视频示例使用此函数；该文件的 `launch()` 则是依赖历史结果的五视频实验入口。 |
| 原文路由格式契约与早期纸牌对照 | `modules/online/cfd_paper_router_test.py` | 最新适配器使用其 `FORMAT_ONLY` 常量。这个文件必须保留；它的 `launch()` 是历史纸牌实验，不是通用视频入口。 |
| JSON 输出适配 | `modules/online/cfd_json_output.py` | API JSON 模式、有限格式重试、审计、窄范围括号修复；路由与答题使用独立格式契约。不能保证答案语义正确。 |
| 时间表达换算 | `modules/online/cfd_time_normalization.py` | 把问题中明确的分秒表达补充为秒；不保证定位区间一定正确。 |
| GPU 与阶段计时 | `modules/monitoring/cfd_run_monitor.py` | `RunMonitor`：每秒写 GPU 样本，阶段完成写 span；输出阶段耗时、显存与 GPU 利用率。 |
| 在线用量统计 | `modules/monitoring/cfd_token_accounting.py` | 汇总每次 API 响应的 token、重复提交图片数、缺失 usage；不能把未知用量当作 0。 |
| 旧版完整批量测试 | `modules/experiments/batch/cfd_batch_ktv.py` | 顺序离线建索引、在线问答、重试表和 CSV 汇总。**依赖历史 TEMPLATE；仍使用语义匹配/范围审查，不是最新原文答题版本。** |
| 批次实时状态 | `modules/monitoring/cfd_batch_status.py` | 只读查询旧批量任务的当前视频、阶段、切分帧进度、日志和 GPU。比旧 `status()` 的静态阶段时间更实时。 |
| 通用实验问答评分 worker | `modules/evaluation/cfd_memory_qa_compare.py` | 按配置加载索引、运行选择题、记录 token 与评分；其各 `launch_*` 函数多数绑定旧实验。 |
| 可选全局证据审查 | `modules/experiments/qa/cfd_evidence_scope.py` | `ScopeGuardPipeline`：分类全局比较问题，审查证据范围。**最新原文答题版本不启用。** |
| 可选语义匹配实验 | `modules/experiments/qa/cfd_semantic_option_retest.py` | 放宽选项的非关键措辞；重测旧五视频。**最新原文答题版本不启用。** |

定位回答「接下来查哪一段」；路由回答「这一段是否值得看画面」。路由 NO 后会继续检索其他事件，而不是立即结束整道题。

## 2. 目录与交接范围

当前源码根据project_paths.py的位置计算项目根目录，模块路径登记在module_paths.json，分类目录里是真实源码，不再是软链接。旧平铺模块名仍可使用，导入与子进程搜索路径由bootstrap统一设置。

模型、视频、历史索引与实验JSON仍可能记录绝对路径：搬机器时不能只搬源码就假定旧实验可直接续跑。新视频流程按实际项目目录初始化即可。解释器可用CFD_RUNTIME_PYTHON和CFD_TRANSNET_PYTHON环境变量显式指定；默认根据当前解释器定位。Conda环境路径属于环境配置，不能假定为项目中的相对目录。

```text
./
  README.md
  requirements.txt             主环境依赖（Python 3.12 / Linux CUDA）
  CFD_demo.ipynb               新视频四步演示入口
  run.py                       统一命令入口
  project_paths.py              相对路径、模块定位与解释器解析
  module_paths.json             模块名到实际源码的映射
  sitecustomize.py              从项目根目录启动Python时的兼容导入
  prompt/                      提示词
  models/
    Qwen3-VL-8B-Instruct/       本地模型权重
    dinov2-large/              Transformers 格式 DINOv2-Large 权重
  tools/
    TransNetV2/                官方代码与 inference/transnetv2-weights
    ktv_deps/                  隔离安装的聚类依赖
  vendor/ktv/                  从已验证实验提取的 KTV 源码副本与来源记录
  modules/                     按功能分类的实际源码（含checks测试）
  archive/code_backups/         已移出根目录的旧源码快照
  docs/PYTHON_MODULES.md        完整模块功能及依赖说明
  docs/environment/            核对时的依赖版本
  outputs/                     实验与运行结果
  cache/                       早期普通 1 FPS 缓存
  benchmarks/Video-MME/        视频、无答案问题文件和单独参考答案
  movie/                       用户电影与字幕
```

**只跑新视频的核心交接文件**：上表所列核心 Python 文件（包括普通离线模块、共享 caption 模块及原文路由 helper）、`prompt/`、`vendor/ktv/`；模型/TransNetV2 权重和视频另行准备。建议把全部当前 `modules/` 正式源码，以及根目录三个Python支持文件与module_paths.json一并保留，避免遗漏动态 import。权重、视频、API Key 不要作为普通源码附件公开分发。

旧实验启动器依赖历史结果；如果希望别人直接复查旧 15 题，需保留其使用的索引目录、实验配置和 `latest_*.json` 指针，以及其中引用的模板目录。只交付启动脚本不够。

## 3. 已核对环境

硬件实测：Ubuntu 22.04、48 GiB 显存的 RTX 4090/vGPU；BF16 模型和 KV，未启用 KV 量化。不同任务的全卡显存采样峰值约 41–44 GiB，其中包含常驻 vLLM 分配，不等于模型权重大小。

| 用途 | 实际解释器/环境 | 核对版本 |
|---|---|---|
| KTV、vLLM、问答、监控 | `python`，先激活 base | Python 3.12.3 |
| TransNetV2 CPU 切分 | `conda run -n transnet python` | Python 3.10.22、tensorflow-cpu 2.15.1、NumPy 1.26.4 |
| 名为 cfd 的旧环境 | Conda 环境 `cfd` | 核对时没有装齐 torch，不是当前实际运行环境 |

base：torch 2.8.0+cu128、torchvision 0.23.0+cu128、vLLM 0.11.0、transformers 4.57.6、openai 3.59.0、PyAV 19.0.2、Pillow 11.3.0、NumPy 2.2.6。具体记录见 `docs/environment/`。

新机器的安装参考如下；这是按现有依赖整理的步骤，未在空白机器上重新完整安装验证。已配置好的服务器无需重装。

```bash
conda activate base
apt-get update
apt-get install -y ffmpeg git git-lfs
python -m pip install -r requirements.txt
conda create -n transnet python=3.10 -y
conda run -n transnet python -m pip install -r docs/environment/requirements-transnet.txt
```

### TransNetV2 必须单独安装

主环境 `requirements.txt` 用于 Python 3.12 下的本地模型、KTV 和问答；**不要把 TransNetV2 的 TensorFlow 依赖装进主环境**。TensorFlow CPU 2.15.1 使用独立 Python 3.10 环境和 NumPy 1.26.4，避免与主环境的 Python 3.12、NumPy 2.2.6 冲突。

从项目根目录执行（若前面的安装步骤已完成，无需重复）：

```bash
conda create -n transnet python=3.10 -y
conda run -n transnet python -m pip install -r docs/environment/requirements-transnet.txt
```

验证独立环境：

```bash
conda run -n transnet python -c "import tensorflow as tf, numpy as np; print('TensorFlow:', tf.__version__, 'NumPy:', np.__version__)"
```

预期版本为 TensorFlow 2.15.1、NumPy 1.26.4。这一步只安装 Python 依赖；还需按下文准备 `tools/TransNetV2/` 官方代码及 LFS 权重。

运行 `CFD_demo.ipynb` 时仍选择 **base 对应内核**；离线 pipeline 会通过独立解释器调用 TransNetV2，不需要把整个笔记本切换到 transnet 内核。如果环境不在默认 Conda 布局下，可用 `CFD_TRANSNET_PYTHON` 指定其 Python 解释器路径。

驱动 `nvidia-smi` 显示 CUDA 13 不代表需要手工安装 CUDA 13 版 PyTorch。

### 模型与辅助代码

- 本地模型：Qwen/Qwen3-VL-8B-Instruct，放入 `models/Qwen3-VL-8B-Instruct/`。
- 特征模型：facebook/dinov2-large 的 Transformers 权重，放入 `models/dinov2-large/`。
- TransNetV2：官方仓库 `https://github.com/soCzech/TransNetV2`，代码放入 `tools/TransNetV2/`，并完成 Git LFS 权重下载。三个权重文件必须是真实文件，不能是 LFS 指针。
- KTV：来源 `https://github.com/hktk07/KTV`。本工程只复用视觉特征聚类选代表帧部分，不实现完整 KTV token pruning 流程。交接所需源码已单独放在 `vendor/ktv/`，来源和 SHA256 见其中的 `PROVENANCE.json`；遵守上游许可证。

可选权重下载示例（需要能访问对应服务）：

```python
from huggingface_hub import snapshot_download
snapshot_download("Qwen/Qwen3-VL-8B-Instruct", local_dir="./models/Qwen3-VL-8B-Instruct")
snapshot_download("facebook/dinov2-large", local_dir="./models/dinov2-large")
```

## 4. 启动本地 8B 服务

在一个终端运行，保持服务存活。端口已有正确服务时不要重复启动。

```bash
conda activate base
vllm serve ./models/Qwen3-VL-8B-Instruct \
  --served-model-name qwen3-vl-8b \
  --host 127.0.0.1 --port 8000 \
  --dtype bfloat16 --gpu-memory-utilization 0.85 \
  --max-model-len 32768 --max-num-seqs 1 \
  --mm-processor-cache-gb 0
```

```bash
curl http://127.0.0.1:8000/v1/models
```

最后一个参数关闭**图像预处理缓存**，用于规避曾发生的 `Expected a cached item for mm_hash` 断言；没有关闭或量化 KV cache。HTTP 200 只能说明接口可访问，不能单独证明引擎仍能生成。

`cfd_offline_pipeline.ensure_service()` 的自动启动现也包含此缓存开关，仍可用上面的命令预先启动服务。

## 5. 新视频完整流程：不依赖历史 outputs 模板

以下示例是普通新视频入口，不调用绑定旧五视频的 `launch()`。先把视频放入 `data/`，文件名不要包含不便于辨认的特殊字符。

### 5.1 建立独立运行目录

在服务器终端执行。把 VIDEO 改成实际文件。每次创建新目录；后续使用这次打印出的 RUN_DIR。

```bash
# 工作目录：本项目根目录
export VIDEO=./data/example.mp4
export RUN_DIR=./outputs/custom_$(date +%Y%m%d_%H%M%S)
python - <<'PY'
import os, json, shutil
from pathlib import Path
root = Path(".").resolve()
from project_paths import bootstrap
bootstrap()
video = Path(os.environ["VIDEO"]).resolve()
out = Path(os.environ["RUN_DIR"]).resolve()
assert video.is_file(), video
out.mkdir(parents=True, exist_ok=False)
iso = out / "offline_project"
iso.mkdir()
for name in ["models", "tools"]:
    (iso / name).symlink_to(os.path.relpath(root / name, iso), target_is_directory=True)
shutil.copytree(root / "prompt", iso / "prompt")
(out / "official_source").mkdir()
for name in ["cluster_keyframe_and_order.py", "keyframe_select_new.py"]:
    shutil.copy2(root / "vendor/ktv" / name, out / "official_source" / name)
# install(run_dir) 将从这一份快照读取三个在线提示词。
(out / "prompt").mkdir()
for name in ["answer_prompt_original.txt", "localization_prompt_original.txt"]:
    shutil.copy2(root / "prompt" / name, out / "prompt" / name)
from cfd_paper_router_test import clean_copy
from cfd_pipeline import normalize_template
route = normalize_template(clean_copy((root / "prompt/route_prompt.txt").read_text()))
(out / "prompt/router_prompt_original.txt").write_text(route, encoding="utf-8")
cfg = {
    "video": str(video), "sampling": "KTV DINOv2-Large + KMeans chronological representatives",
    "candidate_sampling_fps": 1, "clip_budget": 8,
    "event_budget": "8*ceil(event_duration_seconds/30)",
    "max_event_seconds": 120, "temperature": 0.7, "top_p": 0.8,
    "top_k": 20, "seed": 42, "presence_penalty": 1.5,
    "local_retry_policy": [[2048,1.0],[2048,1.05],[4096,1.1],[2048,1.2],[2048,1.3]],
    "online_fallback": False, "caption_cache_reused": False,
}
(out / "config.json").write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
print("RUN_DIR =", out)
PY
```

上述 JSON 用于记录实际运行配置。`modules/offline/cfd_ktv_offline.py` 当前将许多参数写在代码中，包括切分、帧预算与解码策略；**只修改 JSON 不会自动修改这些行为**。

### 5.2 切分、选帧和生成记忆

```bash
python -u modules/offline/cfd_ktv_offline.py "$RUN_DIR" > "$RUN_DIR/offline.log" 2>&1
```

需要后台运行时，可在上条命令前加 `nohup`，并在末尾加 `&`；在另一终端查看：

```bash
tail -f "$RUN_DIR/offline.log"
```

正常结束时 `status.json` 的 state 为 complete，并生成 `offline_index.json`。只生成切分结果不代表已经生成了记忆。

中断后，如果已完成候选帧、特征和选帧阶段，使用同一目录：

```bash
python -u modules/offline/cfd_ktv_offline.py "$RUN_DIR" --resume >> "$RUN_DIR/offline.log" 2>&1
```

`--resume` 依赖完整的候选帧和选帧缓存，不是任意位置都能恢复。若在切分/特征阶段中断，先保留失败目录，再新建运行目录；不要直接覆盖已完成的记忆。

### 5.3 原文主体问答：复用现成记忆

在 base 环境对应的 Jupyter 内核运行下面的单元格。修改 RUN_DIR、问题和选项即可。它直接调用 `install()`，不依赖任何历史 latest 指针。

```python
import sys, json
from pathlib import Path
from getpass import getpass

ROOT = Path(".").resolve()
RUN_DIR = ROOT / "outputs/替换为本次运行目录"
sys.path.insert(0, str(ROOT))
from project_paths import bootstrap
bootstrap()

from openai import OpenAI
from cfd_original_answer_ktv_five import install
from cfd_json_output import JSONConstrainedClient
from cfd_pipeline import Config
from cfd_run_monitor import RunMonitor
from cfd_token_accounting import token_report

index = json.loads((RUN_DIR / "offline_index.json").read_text())
assert json.loads((RUN_DIR / "status.json").read_text())["state"] == "complete"
PaperPipeline = install(RUN_DIR)  # 普通答题去除额外证据 guard、语义匹配；不使用 ScopeGuardPipeline。
client = JSONConstrainedClient(OpenAI(
    base_url="https://api.deepseek.com",
    api_key=getpass("DeepSeek API Key: "),
    timeout=600,
    default_headers={"Accept-Encoding": "identity"},
), retries=1)
config = Config(
    max_iterations=5, frames_per_event=8, working_memory_frames=16,
    visual_fps=0.1, max_output_tokens=4096, max_frame_side=896,
    disable_thinking=True, normalize_question_times=True,
    require_clip_read=False,
)
pipeline = PaperPipeline(
    client, "deepseek-flash", index["video"], index["cache_dir"],
    ROOT / "prompt", RUN_DIR / "qa_queries", config=config,
)
question = "替换为问题"
options = {"A": "选项A", "B": "选项B", "C": "选项C", "D": "选项D"}
monitor = RunMonitor(RUN_DIR / "qa_monitor").start()
try:
    with monitor.span("question_total"):
        result = pipeline.run(question, options)
    print(json.dumps(result["answer"], ensure_ascii=False, indent=2))
finally:
    performance = monitor.close()
    (RUN_DIR / "qa_token_usage.json").write_text(
        json.dumps(token_report(client.format_attempts), ensure_ascii=False, indent=2))
```

说明：

- `install()` 在当前 Python 进程里替换类和路由格式契约。比较不同配置时使用独立进程/内核，避免混用已导入的类。
- 原文 Table 23 的「普通、无图片」用户提示词只填入记忆和问题；格式层仍使用 JSON 系统约束。
- 附图阶段保留允许使用画面的说明；达到预算后保留强制选项兜底。它们都是明确记录的 API/流程适配。
- 不确定时普通阶段输出 No Answer；最终兜底仍须输出选项，但可能 Confidence=false。
- API 端需支持该模型的图片输入及当前请求参数；本地 8B 负责离线 caption，在线回答与视觉回看都由 deepseek-flash 承担。
- 不要把真实 Key 写进 README、启动命令、配置文件或提交到版本库；分享笔记本前清理输出并检查是否含敏感信息。

## 6. 数据与选择题评测

已有 Video-MME 数据位于 `benchmarks/Video-MME/`：

- `videos/*.mp4`：视频。
- `long10_questions.json`：模型问题及选项，不含参考答案。
- `long10_answers.json`：单独保存的参考答案。
- `long10_annotations.json`、`long10_manifest.json`：下载样本信息。
- `download_long10.py`：此前抽取十条长视频的下载工具，不是全量下载器。

参考答案只用于模型预测保存后的评分，不能放入提示词、定位器或路由器。错误/未作答在选择题命中率中记错。应同时报告：选项命中率、程序错误、Confidence=true 的覆盖率与准确率、Confidence=false 的兜底命中、回看题数/次数、token 和耗时。不要把多轮中各题最好的答案拼成一次准确率。

当前十个下载视频都是 long 分组，不代表 Video-MME 的完整测试集。

## 7. 复查已有五视频结果

这些是**固定历史实验**，适用于本机保留 outputs 的情况；不建议新交接者先读它们。

| 入口文件 | 条件/用途 |
|---|---|
| `modules/experiments/batch/cfd_batch_ktv.py` | 首次完整五视频离线+问答，包含较多工程规则 |
| `modules/experiments/qa/cfd_semantic_option_retest.py` | 放宽非关键选项措辞，仍有范围审查 |
| `modules/experiments/qa/cfd_paper_prompts_ktv_five.py` | 恢复 Table 24/25，保留语义匹配与范围审查 |
| `modules/online/cfd_original_answer_ktv_five.py` | 最新：原文普通答题主体，关闭上述附加规则 |
| `modules/online/cfd_paper_router_test.py` | 纸牌视频 KTV/完整1FPS 的原文定位路由对照 |
| `modules/experiments/qa/cfd_uniform_card_test.py` | 纸牌完整1FPS重建记忆与问答 |
| `modules/experiments/caption/cfd_ktv_sampling_experiment.py` | 原30帧、均匀8帧、KTV8帧小样本选帧对照 |
| `modules/experiments/caption/cfd_cloud_caption_guard.py`、`modules/experiments/caption/cfd_cloud_guard_retest.py` | 在线caption复读检测与有限失败实验，当前主流程不启用 |

在已有内存 Key 的笔记本中重跑最新五视频问答：

```python
import sys
from pathlib import Path
sys.path.insert(0, str(Path(".").resolve()))
from project_paths import bootstrap
bootstrap()
import cfd_original_answer_ktv_five
job = cfd_original_answer_ktv_five.launch(_deepseek_key)
```

这条 `launch()` 依赖 `latest_paper_prompts_ktv_five.json` 指向的历史实验、原有索引和问题；源文件/记忆哈希不同会拒绝运行。新机器没有这些结果时使用第5节。

最近一次原文主体问答实测：五个 KTV 长视频共15题，9/15（60%）、程序错误0；8题确定回答，其中4题正确；7题不确定；8题触发回看，共16次；问答约203秒，在线1,610,485 token。这是小样本工程诊断，不能当作论文全量成绩。结果定位入口为 `outputs/videomme/latest_original_answer_ktv_five.json`，对应目录保存 `comparison.json` 和各视频详细记录。

## 8. 输出文件怎么看

| 文件/目录 | 含义 |
|---|---|
| `config.json` / `experiment.json` / `router_profile.json` | 配置、源码/记忆/提示词指纹及对照条件，具体名称随入口变化 |
| `status.json` | 当前状态；部分 stage 的 elapsed 是进入/更新阶段时的历史值，不一定实时增长 |
| `offline_index.json` | 视频与双层记忆路径、条数，在线问答读取它 |
| `offline_project/cache/<视频名>/ktv_candidates/` | 全视频1FPS候选缩略图 |
| `.../ktv_timestamps.npy` / `ktv_features.npy` | 实际时间戳与 DINO 特征 |
| `.../ktv_index/clips_original_prompt/` | 片段记忆与每段选帧记录 |
| `.../ktv_index/events_original_prompt/` | 事件记忆与每段选帧记录 |
| `.../_diagnostics/` | 失败生成原文与重试参数，不能当有效记忆 |
| `all_caption_attempts.json` | 每次本地请求耗时、预算、finish_reason、usage与失败原因 |
| `monitor*/gpu_samples.jsonl` | 逐秒显存、GPU利用率、阶段及时间 |
| `monitor*/stage_timings.json` | 已结束的阶段 span；中途硬杀可能没有最终汇总 |
| `monitor*/performance_summary.json` | GPU/阶段耗时汇总 |
| `qa_queries/query_*.json` | 问答完整轨迹，包括实际提示词哈希、定位、路由和画面时间 |
| `token_usage_summary.json` / `qa_token_usage.json` | API报告的在线用量；名称取决于运行方式 |
| `evaluation.json` / `comparison.json` | 评分和条件对照 |
| `retry_details.csv` / `stage_times.csv` / `batch_summary.csv` | 旧批量入口导出的逐段重试、阶段与批次表 |

记录频率：GPU每秒一次；每次 caption 请求返回后记录 attempt；每条有效记忆生成后保存；阶段结束后记录阶段耗时；每道题结束保存预测和累计用量。硬杀进程可能丢失未返回请求的 usage 和最终阶段总计，不能把这些开销当0。

「复读/输出上限」统计中的 length 是可观测结束原因；是否语义复读还需检查失败原文。不要仅凭没触发长度上限认定描述正确。

## 9. 已知差异与问题

1. 论文默认在线模型为 Qwen3-VL-32B-Instruct；本工程当前为 DeepSeek Flash，不能直接归因比较论文准确率。
2. 论文离线1FPS与当前KTV稀疏选帧不同；每30秒8帧，事件预算为 `8*ceil(duration/30)`。未做完整KTV算法复现。
3. 当前KTV入口使用最短60秒合并规则并额外设120秒事件上限；上限是工程扩展。
4. 本地生成固定温度0.7、top_p0.8、top_k20、seed42、presence_penalty1.5；repetition_penalty按1.0/1.05/1.1/1.2/1.3有限重试，输出预算依次2048/2048/4096/2048/2048。惩罚和有限重试属于记录在案的适配。
5. 默认关闭ASR，不输入外部字幕；可按第12节启用离线ASR缓存。可见画面文字仍可能由caption读取，转写也可能漏掉对白或识别错误。
6. 回看不是自动解决问题：定位可能选错，稀疏帧可能看不到关键变化，模型也可能把相关画面推断成原因。
7. Confidence是模型判断，不是校准过的概率；正确兜底不等于找到充分证据。
8. 最新原文主体配置已关闭语义匹配与范围审查；直接调用旧 `CFDPipeline` 或旧批量脚本仍可能启用不同规则。
9. 相同记忆重跑也可能改变答案、定位及路由；在线生成随机性与服务缓存会使时间/token波动。
10. 本机主要串行请求；未复现论文8-worker硬件并发环境。

## 10. 备份与历史文件如何处理

已将26个明确旧代码备份从根目录移入 `archive/code_backups/`，未删除；正式源码另已迁入modules；实验结果未移动。每个归档目录附带恢复所需manifest。原位置和SHA256见manifest。其余历史文件可先忽略：

- `*.bak`、`*.before_*`、`*.before_*`后附时间戳、`*retry_backup*`、`*timing_backup*`：旧代码快照。
- `*.backup-*.ipynb`、`.ipynb_checkpoints/`：旧笔记本快照。
- `archive/notebooks/`：归档的01到16号开发和对照实验笔记本，附原路径与哈希；新用户使用根目录 `CFD_demo.ipynb`。其他 Untitled 笔记本也不是正式入口。
- `modules/experiments/caption/cfd_penalty_experiment.py`、`modules/experiments/caption/cfd_presence_penalty_experiment.py`、`cfd_prompt_*experiment.py`：惩罚和提示词调参实验。
- `cfd_*throne*`、`cfd_*istanbul*`、`cfd_sequence_*`、`modules/experiments/qa/cfd_consistency_visual_retry.py` 等：特定样本诊断或可选工具，不是最新新视频流程的入口。
- `__pycache__/`：Python字节码缓存。

**不要按“旧”直接删除整个 outputs、cache 或任何被符号链接引用的目录。** 其中包含模板、KTV原始源码快照、记忆及重现依据。现在KTV最小源码已另存vendor，但其他历史脚本仍可能依赖旧路径。清理前应检查 `latest_*.json`、实验manifest、配置内绝对路径及符号链接目标。

## 11. 不调用真实模型的快速检查

```bash
# 工作目录：本项目根目录
python run.py test
```

这些是逻辑/模拟请求测试，不代表端到端模型结果正确。另检查：模型与TransNet权重完整、ffmpeg/ffprobe可用、GPU可见、本地服务模型名为qwen3-vl-8b、原文占位符可填充、索引对应同一个视频。

交付时建议同时说明：代码版本/哈希、运行入口、记忆生成方式、在线模型、启用的附加规则、结果路径和依赖版本。优先让接收者按第5节跑一个新视频，再复查历史实验。


## 12. 可选 ASR：离线转写、在线读取

默认保持 USE_ASR=False。需要对白或旁白时，安装可选依赖，并在 models/faster-whisper-large-v3 准备本地模型：

~~~bash
python -m pip install -r docs/environment/requirements-asr.txt
python run.py cfd_asr path/to/video.mp4 --cache-dir outputs/my_run/asr
~~~

在 CFD_demo.ipynb 中设置 USE_ASR=True；离线阶段生成或复用带时间戳的转写，在线只读缓存，不在提问后加载ASR模型。已有视觉记忆可以单独补转写，原caption无需重建。缓存指纹校验、视频时间原点、无音轨处理和按所选事件读取均已实现。

配置、模型来源、字符预算与已知限制见 [ASR使用说明](docs/ASR.md)。本次发布的演示笔记本只保留四步流程，无执行输出或依赖历史outputs的快捷单元格。

原十视频30题回归中，无ASR22/30、有ASR23/30；自信且正确14→22，自信误答4→5，兜底12→3。平均在线耗时9.26→2.87秒，总token2,515,008→892,053；一次性ASR准备另需630.66秒。原五视频本轮仍9/15对9/15。这些是已见样本的一次回归，不是泛化或人工核实的证据准确率。详见 [对照记录与配对数据](docs/experiments/ASR_REGRESSION_20261206.md)。


## 可选 FrameRouter：按唯一帧分配预算

在 [CFD_demo.ipynb](CFD_demo.ipynb) 配置格设置 `USE_FR=True`，默认关闭，可与 `USE_ASR` 组合使用。FR按问题分配4／8／16个唯一画面额度；同一帧重复携带不扣额度，但仍计API输入费用。不强制回看，保留每事件8帧、FIFO16和最多5轮检索。

`FR_QUESTIONS=None`时单题使用中档8帧；提供包含当前题目的多题列表后，按全批排名分配预算，平均为8帧。每项包含 `question_id`、`question`、`options`。打分会调用在线API；评分、配额与问答用量均保存在本次QA目录。详见[FR说明](docs/FRAME_ROUTER.md)。

100视频300题的一次共享前缀对照中，KTV／KTV+ASR／KTV+FR／KTV+ASR+FR分别答对193／208／191／208题。FR减少图片提交，但未证明总体准确率或时间费用优势。Demo继续沿用DeepSeek客户端，实验成绩来自独立Qwen API配置。

代码同步包含视觉工作记忆W跨轮传递及event_id定位校验；旧时间输出协议可通过 `Config(localization_protocol="time_period")` 使用。

提交仅包含正式Demo、源码、Python回归测试和必要文档，不包含实验笔记本、结果、视频或权重。
