# RelayLab · 分享、渠道档案和外部接入

## 管理员操作

完成的综合测评可以点击「分享脱敏报告」，检查预览后选择 1 小时、24 小时或 7 天。分享页显示日期、模式、协议、评分版本、总分、判定、覆盖和分项。不会返回型号、渠道、批次 ID、密钥、原始回答、私有题库、账单或诊断正文。模拟有明确标记。快照按创建时的结果冻结，后续监控和对账不改变已分享内容。

凭链接即可读取。凭证置于 # 后，由分享页向同源接口提交，完整链接只显示一次。浏览器历史、剪贴板及接收端仍可能保留完整链接。专业工具 → 分享与接入，可查看创建记录、到期时间及撤销链接。撤销阻止后续加载，已打开或保存的内容不能收回。过期快照不可再读取，清理在下次授权管理或快照请求时执行。备份可能仍有副本。

专业工具 → 渠道质量档案，按近 30 天真实报告聚合。相同渠道标识、型号、协议、测评版本、验收模式、性能设置、私有题库版本归为一档。展示最近十份记录、合格及完整评分数、分数中位数、最近两份有分记录的分差、首答案中位数、异常分类、返回名称不一致轮数和对账一致轮数。相同地址的不同密钥或套餐可能归入同档。

## REST v1

管理员在「分享与接入」创建 24 小时、7 天或 30 天令牌。默认为只读，可读取全部内部报告摘要和渠道档案。执行令牌还可以查询目录、启动任务和停止它自己创建的任务。两个权限均不能管理令牌或分享。仅将令牌交给可信客户端。可随时撤销，已在执行的付费请求不会因撤销自动取消。先取消任务，再撤销。

基础地址为部署根路径加 /v1/。请求使用 Authorization: Bearer 令牌，JSON 格式。不要把凭据放在 URL 或源代码里。

| 方法 | 相对路径 | 用途 |
|---|---|---|
| GET | openapi.json | 机器可读接口描述 |
| GET | reports?limit=20&offset=0 | 报告列表，最多 100 条 |
| GET | reports/{id} | 单份摘要和执行状态，未完成时 score 为空 |
| GET | channels | 近 30 天的内部渠道档案 |
| POST | models | 执行令牌，用 url 和 key 获取 HTTPS 渠道型号和请求上限 |
| POST | assessments | 执行令牌，异步提交单型号任务，返回 202、id、ids 和 group |
| POST | assessments/{group}/cancel | 仅停止该令牌创建且仍运行的任务 |

以下 Python 例子默认仅查报告。只有设置 RUN_PAID=yes 且填写目标配置时才发起真实测评。

```python
import os, httpx
env = os.environ
base = env["RELAYLAB_URL"].rstrip("/") + "/v1/"
with httpx.Client(base_url=base, timeout=45, trust_env=False,
                  headers={"Authorization": "Bearer " + env["RELAYLAB_TOKEN"]}) as api:
    print(api.get("reports").raise_for_status().json())
    if env.get("RUN_PAID") == "yes":
        target = {"url": env["RELAYLAB_TARGET"], "key": env["RELAYLAB_TARGET_KEY"]}
        models = api.post("models", json=target).raise_for_status().json()["models"]
        model = next(m for m in models if m["id"] == env["MODEL"])
        task = api.post("assessments", headers={"Idempotency-Key": env["REQUEST_ID"]},
                        json={**target, "model": model["id"], "profile": "auto",
                              "maxRequests": 150, "confirm": True,
                              "limits": {"inputs": 2000000, "minutes": 90}})
        print(task.raise_for_status().json())
```

每次新任务自行生成 12–96 位字母、数字、下划线或短横线作为 REQUEST_ID。重试复用相同令牌、幂等键和请求体。相同键不同请求返回 409。幂等记录按令牌区分，跨令牌重新提交会产生新任务。maxRequests 为 1–500 的正整数，限制生成请求次数，查询目录另计。profile 可为 auto、text、tool、vision。limits 支持 inputs、minutes，以及一起提供的 amount、currency、input、output，分别代表预估金额上限、USD/CNY、每百万输入和输出最高价格。第三方实际扣款以渠道结算为准。API 不开启并发和长期监控。400 表示输入无效，401 令牌失效，403 权限不足，404 资源不可用，409 任务冲突或超过授权请求数。

## MCP 本地进程

使用独立 Python 3.12 或 3.13 环境，在仓库目录执行 pip install -r requirements-mcp.txt。将 MCP 客户端的 command 设为该环境的 Python 绝对路径，args 为脚本绝对路径。Windows 示例：

```json
{"mcpServers":{"relaylab":{"command":"E:/ceping/relaylab/.venv-mcp/Scripts/python.exe","args":["E:/ceping/relaylab/relaylab_mcp.py"]}}}
```

在客户端的机密配置中注入 RELAYLAB_URL（例如 https://117.72.160.21/relaylab/）和 RELAYLAB_TOKEN。默认工具为 list_reports、get_report 和 channel_profiles。密钥不进入模型工具参数。仅在需要执行时配合执行令牌设置 RELAYLAB_ENABLE_RUN=1、RELAYLAB_TARGET、RELAYLAB_TARGET_KEY 和 RELAYLAB_MAX_REQUESTS（默认 150）。此时额外提供 list_models、start_assessment 和 cancel_assessment。启动工具需传 model、request_id、max_requests、confirm_paid=true。建议客户端为付费工具启用人工确认。

仅在隔离测试环境使用 tests/check_mcp.py，需先启动 tests/ui_fixture.py。服务端无需安装 MCP 依赖。
