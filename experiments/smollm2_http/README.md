# SmolLM2 CPU 端到端网关实验

一个请求沿两条路径访问同一个本地预训练模型进程。一条由客户端直接访问模型 HTTP 接口，另一条经过本仓库的 admission 和 SSE relay。问题是网关能否保留模型实际输出、usage、结束原因，以及同一工作负载下的客户端延迟如何变化。

## 权重和输入

使用 HuggingFaceTB/SmolLM2-135M base，revision 为 `93efa2f097d58c2a74874c7e644dbc9b0cee75a2`。启动时核对 pin.json 中所有文件的 SHA-256。生成采用 CPU、FP32、eager attention、greedy、batch size 1、2 个计算线程。每条请求最多生成 8 个 token，遇到 EOS 提前结束。

base 模型接受单条 user 消息。适配器使用消息的原始 content 作为文本补全输入，通过 add_special_tokens=False 编码。它只实现本实验所需的 GET models 与 POST chat/completions 子集。流中附加 lab_token_id 供逐 token 核验，正常文本、finish_reason 和 usage 字段通过常规协议传输。

reference.py 在独立进程中使用 Transformers generate(use_cache=False) 对每个 prompt 完整重算。HTTP 后端使用逐步 forward 与 KV cache。三个 prompt 的实际 input IDs、参考输出 IDs、文本及结束原因位于 experiment.json 的 reference.workloads。

## 测量方法

先执行既有 benchmarks.backend_contract 对两条路径进行模型列表、非流式及流式验收。随后为每个 prompt 和路径各做一次非流式正确性检查和一次流式预热，再做 6 对串行流式计时。每轮轮换 prompt 顺序，交替 direct/gateway 先后。客户端保持 HTTP 连接，两条路径共享后端模型。这里测到的是单并发、环回网络、热模型条件下的请求延迟。

首段延迟取客户端发出请求至第一个非空文本增量之间的时间。E2E 到整个响应读取结束。每次回传 token ID 的客户端到达时间另外保存。预先设定实验 SLO 为首段 ≤600 ms 且 E2E ≤3 s，分母为该条件下提交的全部测量请求。每个条件样本数为 6，报告中位数与成对差值范围。衡量高并发容量、尾延迟或不同硬件时，需要相应的到达过程与样本规模。

analyze.py 可使用标准库独立核对原始结果，检查各轮次和路径、参考 IDs 与文本、usage 算术、SSE 结束、时间戳和网关计数。输出的 E2E 差值按同一轮次的 gateway 减 direct 计算。实验包含模型前向、进程调度和网络波动，差值可以为负。

## 复现

运行环境为 Linux 与 Python 3.12，CPU PyTorch 2.8.0、Transformers 4.55.4。运行器也会将实际使用的软件版本写入结果。使用仓库根目录为当前目录，先在独立环境安装 CPU torch、transformers 及本仓库依赖。HTTP 两端使用自动分配的回环端口。用以下两个入口可分别获取并验证 snapshot、复核现成的结果。

- Snapshot 准备工具与固定版本说明在[配套 Inference 实验](https://github.com/yezhen0524/llm-inference-lab/tree/b8dfe58adc18492580a7bb3ecf17138d1a217156/experiments/smollm2_cpu)。
- 仅复核已归档结果时执行以下第 2 条命令。执行第 1 条时指定完整模型目录及新的输出目录。

~~~sh
PYTHONPATH=. python experiments/smollm2_http/run.py --model-dir /absolute/path/to/snapshot --out artifacts/smollm2_local
python experiments/smollm2_http/analyze.py experiments/smollm2_http/experiment.json
~~~

本次网关基线为 [8d1229e](https://github.com/yezhen0524/llm-serving-lab/tree/8d1229e6f657f84c5cb7ababd45174ca926e2b85)，AMD EPYC 9V74 CPU。原始结果与分析仅覆盖这个本地 Transformers 后端和选定的三条 prompt。GPU、vLLM、SGLang 及并发负载属于另行测试的条件。

## 固定到达率与排队

另起一个模型进程和网关，限制 active=1、pending=1、排队超时 200 ms。对最短 prompt 先预热一次，再按 1、8、8、1、1、8 req/s 的次序做 6 轮，每轮 10 个计划到达，请求发出时间独立于上一个请求是否完成。每轮结束时等待响应全部返回。首次内容和 E2E 均把负载发生器的 launch lag 加入 SLO。429 对应等待队列已满，503 对应等待入场超时。统计分母包括全部提交。goodput 取各轮 SLO 达标请求数之和除以相应轮次含排空时间的总时长。此项是有限工作负载实验。

~~~sh
PYTHONPATH=. python experiments/smollm2_http/load_trial.py --model-dir /absolute/path/to/snapshot --reference-report experiments/smollm2_http/experiment.json --out artifacts/load_new.json
python experiments/smollm2_http/load_analysis.py experiments/smollm2_http/load.json
~~~

原始记录保留每次响应、计划到达偏差、使用量和每轮网关计数。CI 复核已归档的 JSON，重新测量需按上述命令启动真实模型。

## 实测结果

| 输入 token | 直连 E2E 中位数 ms | 网关 E2E 中位数 ms | 成对差中位数 ms | 成对差范围 ms |
|---:|---:|---:|---:|---:|
| 9 | 495.2 | 484.1 | +2.1 | -55.2 至 +11.1 |
| 67 | 600.1 | 632.4 | +1.8 | -37.1 至 +170.7 |
| 133 | 769.4 | 729.6 | -37.4 | -67.3 至 +52.0 |

36 个正式流式响应全部符合独立参考输出与两个时延阈值。

| 到达率 req/s | 提交 | HTTP 200 | HTTP 429 | HTTP 503 | SLO 达标 | goodput req/s |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 30 | 30 | 0 | 0 | 30 | 1.05 |
| 8 | 30 | 9 | 12 | 9 | 9 | 1.84 |

在高到达率下，等待队列已满和入场超时解释了全部失败。每轮结束时 active 和 pending 均归零。
