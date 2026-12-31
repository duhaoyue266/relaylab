# RelayLab 非指纹能力复盘与执行清单

对照 [原实施计划](implementation-plan.md) 的第 4–9 节、[内部验收清单](acceptance.md) 和当前实现。下表比较公开方法和代码能力，不是对不同平台做同一渠道盲测。玄石部分按公开文档导航复核，并与[前次阅读记录](xuanshi-review.md)交叉检查。未取得其私有题库、评分实现或用户样本。不能由公开功能列表推断谁的识别准确率更高。

## 外部方法与实现差距

| 参考 | 值得借鉴的做法 | 本轮开始前的差距 | 决定 |
|---|---|---|---|
| 玄石 [流式状态机](http://124.223.193.108:18084/docs/streaming-state-machine)、[用例目录](http://124.223.193.108:18084/docs/test-catalog) | 将物理请求、事件和多条判断分开 | 只记首文本和耗时，无法定位卡在首事件前、思考期还是正文后 | 本次补四协议时间线；断言关联图仍待做 |
| 玄石 [持续监测](http://124.223.193.108:18084/docs/continuous-monitoring)、[缓存与思考](http://124.223.193.108:18084/docs/thinking-and-cache) | 按检查目标组织观测，保留告警与恢复 | 原有监控仅单条文本，缓存只在测评内运行 | 本次增加独立流式监控；缓存周期复查、外发通知另排 |
| 玄石 [检测矩阵](http://124.223.193.108:18084/docs/detection-matrix)、[工具和结构化输出](http://124.223.193.108:18084/docs/tools-and-structure) | 声明能力、适用范围和失败原因关联 | 现有四协议和单次工具回执覆盖不等于对每个型号的所有能力都有要求 | 下一批引入按型号和业务要求配置的必测项 |
| [Artificial Analysis](https://artificialanalysis.ai/methodology/) | 面向实际用户区分输出速度、响应延迟及价格 | 三次短流式无法代表长输出吞吐；大模型与小模型的思考时间混入 | 保留首可见答案、完整耗时，字符速率与 Token 速率分开；不发布吞吐排名 |
| [OpenRouter](https://www.openrouter.ai/docs/guides/routing/provider-selection) | 以分位表现筛选时延、吞吐，并按参数能力筛选 | 只展示最近一次和总体耗时，协议混合影响可比性 | 本次按监控计划展示可比样本量、中位数及有条件 P95；路由推荐暂缓 |
| [vLLM](https://docs.vllm.ai/en/stable/benchmarking/cli/)、[GenAI-Perf](https://docs.nvidia.com/deeplearning/triton-inference-server/user-guide/docs/perf_analyzer/genai-perf/README.html)、[SGLang](https://github.com/sgl-project/sglang/blob/main/docs/cookbook/base/benchmarks/autoregressive_model_benchmark.mdx) | TTFT、逐 Token 时间、端到端体验和并发负载单独衡量 | SSE 片段可一次携带多个 Token，客户端无法从片段数恢复真实解码速度 | 只报告可观察片段间隔；授权压测另做独立任务包 |
| [Promptfoo](https://www.promptfoo.dev/docs/configuration/expected-outputs/) | 用确定性断言核对内容和结构 | 已有精确答案、JSON、工具检查，缺少用户自定义任务集及断言版本 | 先开发只读 JSON 声明，不加载用户代码；成本阈值与质量阈值分开 |
| [LangSmith](https://docs.langchain.com/langsmith/compare-experiment-results)、[Langfuse](https://langfuse.com/docs/evaluation/get-started/evaluate-experiments) | 按实验批次及样例定位退步和改善 | 历史报告有复测入口，但用户仍需人工找出变动项 | 本次自动对比上轮可比任务。后续加指定版本比较、任务级筛选 |
| [lm-evaluation-harness](https://github.com/EleutherAI/lm-evaluation-harness/blob/main/docs/interface.md) | 保存任务配置、样例与复跑条件 | 题库与随机种子已记录，缺少可独立复算的统一清单 | 补充方法版本、打分参数、预算、排除原因和脱敏 JSON 的离线复算 |
| [Ragas](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/) | 用给定材料核对回答依据 | 目前长文只验首中尾数字，不能说明回答有依据 | 先用内部合成资料做引用定位、缺证据拒答、干扰信息检查，避免额外裁判模型 |
| [Claude 缓存文档](https://platform.claude.com/docs/en/build-with-claude/prompt-caching) | 缓存读取、5 分钟写入、1 小时写入按不同用量核对 | 原账本遇到写入一律暂停，兼容尝试沿用最终协议 | 本次新增两档写入价卡并按实际协议核账；套餐阶梯、长文费率、独立媒体计费仍未覆盖 |

## 本次落地的口径

1. 时间从客户端发请求前起算。响应头、首个有数据的 SSE 事件、思考标记、工具增量、首可见文本、末段正文、终止事件和完整耗时独立记录。空白和心跳不计首答案。只保留计数与时间，不存推理正文。工具增量并不表示参数已完整可用。连接超时仍保留已经观察到的时间点。
2. 同一专项三次串行样本独立汇总。分母包括已结束的失败与超时，时延分布只用完整通过且有相应字段的样本。20 个样本以下不报 P95，20–99 个标探索性。速率按首段后的字符数除以首末段间隔，低于 100 ms 不报。网络缓冲、一次返回全部正文都可能影响结果，不能据此判断造假。
3. 仅比较同一渠道标识、型号、协议、题库、专项版本和时限的已完成真实批次。按开始时间找前一轮，排除模拟、未完成、原厂采集。功能项比较相同任务步骤的交付状态；能力题还要种子和题面摘要一致。双方至少两条有效测速才能展示中位差异。未执行不算退步。渠道标识只反映 URL，不区分同一地址下不同密钥的套餐与线路。
4. Claude 普通输入、缓存读、两档写、输出各自乘以每百万价格，合计再乘倍率。写入量与时长分项冲突、缺分项、正写入量缺单价均不出估价。仅响应计数器可核与账单相符是不同结论。
5. 新监控可选择流式，每轮一个新标识，原有监控保持普通模式。完整终止和准确回答都要满足，Chat 还要收到结束哨兵。监控结果不混入一键分数，沿用原来的上限、暂停与恢复逻辑。不会向第三方发送通知。

## 余下执行顺序

| 顺序 | 工作 | 可验收条件 |
|---|---|---|
| P0 | 适用性与采购门槛 | 明确必测、可选、不适用、未执行；区分网关拒绝、模型不支持、明确违约；目录缺失的必测型号保留记录。对照纯文本、工具、视觉三类合同回放 |
| P0 | 负向与异常统计、预算 | 本次已单列负向校验、普通 400、2xx 后异常、未完成步骤及兼容尝试。后续增加金额、输入 Token 和总时长预估上限，未确定价卡时不宣称金额封顶 |
| P0 | 账单完整性 | 对缺失 usage、明确零用量、未结算、退款、重复扣款、不同计价档位逐行给出原因。用同一供应商脱敏价卡和已知流水做端到端复核 |
| P1 | 业务用例与协议深测 | 加入双语指令、引用证据与应拒答题、深层 JSON Schema、工具并行调用、错误回执再规划。只模拟无副作用工具，逐项记录步骤 |
| P1 | 长期监控与性能验证 | 分时段观测、冷暖缓存分组、限流恢复、连续异常降噪、过期提醒。授权后独立运行小并发阶梯，禁止后台默认压测 |
| P1 | 可复算与复测 | 打包规则版本、题库摘要、逐行结论、分母及排除原因；离线复算总分一致。两名复核者独立验算并做五人可用性走查 |
| P2 | 对外运营 | 多用户隔离、脱敏快照到期和撤销、纠错与删除、数据保留期、明确对外分享权限；管理员单机模式不满足此项 |

回归入口包括 test_observations.py、test_audit.py、test_lab.py、test_desk.py 和 tests/check_pipeline.py。未使用真实付费额度、供应商账单或外部压力流量。
