# 退货分诊

客服侧的退货工单分流工具。输入一批真实退货工单，输出可复核的**退货分办单与待确认客服回复**。

## 它解决什么

客服每天收到的退货申请长得都差不多：「坏了」「发错了」「不想要了」。真正需要判断的是：这张单该进哪个队列、谁担责、退多少钱、运费谁出、多久内必须回、回复怎么写才不越权。本仓把这件事拆成两半：

- **程序算硬事实**：按原因码套退货窗口（质量类 15 天、无理由 7 天），算签收天数与剩余天数；判定责任归属（商家/买家/物流/待定）、退款类型与金额、运费承担、允许进入的队列、优先级带与 SLA；识别超窗、缺凭证、高频退货、高价值、物流超时等风险。
- **模型做语义分流**：先通过 7 个只读工具查总览、风险、工单、队列、SLA 与来源，再在允许集合里选定队列与优先级、写分流依据、起草每条待确认客服回复；最多 5 步，final 前必须至少成功查一次证据。

模型不得改写责任、退款类型和金额；队列与优先级只能从该单允许的集合里选；七类门禁不过就不产出。确认时会从原始 `case` 重建硬事实与阶段 A 草稿，逐工具重放观测内容与 SHA-256，校验唯一末步 final 等于原模型稿，并重跑同一套门禁。

## 分流规则（程序固定）

| 原因码 | 责任 | 方案 | 队列 | 优先级 |
| --- | --- | --- | --- | --- |
| 运输破损（有照片） | 物流 | 全额退款 | 物流理赔 | P0 |
| 运输破损（无照片） | 物流 | 待补证 | 待补证 | P1 |
| 发错货 | 商家 | 换货 | 仓库复核 | P0 |
| 质量问题（历史退货 ≥3） | 待定 | 待核实 | 风控复核 | P0 |
| 质量问题（无照片） | 商家 | 待补证 | 待补证 | P1 |
| 质量问题（有照片） | 商家 | 全额退款 | 标准退货；金卡/黑卡且 ≤¥500 时加「极速退款」 | P1/P2 |
| 尺码不符 / 七天无理由 | 买家 | 全额退款 | 标准退货 | P1/P2 |
| 空包或调包 | 待定 | 待核实 | 风控复核 | P0 |
| 物流超时 | 物流 | 部分退款 ¥20 | 物流理赔 | P1 |
| 任何原因超窗 | 买家 | 拒退 | 拒绝受理 | P1 |

金额 ≥¥500 或剩余窗口 ≤1 天 → 仅 P0（超窗单不参与该判定）；有风险标记 → 仅 P1。SLA：P0 24 小时，其余 48 小时。

## 七类门禁

| 门禁 | 拦截什么 |
| --- | --- |
| G1 结构 | summary 80-500 字；decisions/replies 键集、枚举与 basis 40-260、回复 40-300 字 |
| G2 覆盖 | 决策与回复都必须恰好覆盖全部工单，不重不漏 |
| G3 合规 | 队列∈允许集合、优先级∈允许带、责任与退款类型等于程序值、金额误差 ≤0.01 |
| G4 数字 | 输出里每个数字都能回溯到该单事实或汇总，不得跨单借用 |
| G5 一致 | 拒退须提政策且不得承诺退款；待补证须要材料；待核实不得承诺全额；换货须说换货；部分退款须说补偿 |
| G6 引用 | 提到的工单号必须存在 |
| G7 措辞 | 禁止百分百、绝对、删评价、返现、私下转账、威胁、骚扰、人肉等 |

## 快速开始

```bash
python -m venv .venv
. .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

# 只做输入校验与硬事实测算（不调模型）
python -m return_triage intake --input examples/return-triage-case.json --out draft.json

# 配置模型后生成正式分办单
export LLM_BASE_URL=https://your-endpoint/v1
export LLM_MODEL=your-model
python -m return_triage run --input examples/return-triage-case.json --out review.json
python -m return_triage agent --input examples/return-triage-case.json --out agent-review.json
python -m return_triage show --review RT-XXXXXXXXXXXX
python -m return_triage history

# 本地 BYOK（不写入 shell 环境）
python -m return_triage settings-set --base-url https://your-endpoint/v1 --model your-model --api-key sk-...
python -m return_triage settings-probe

uvicorn return_triage.iface.web:app --reload
```

Web 提供 7 页：落地、工作台、分办单详情、分诊方法、模型助手、BYOK 设置、可靠性说明。工作台支持载入样例、先查证据再生成分办单、查看规划轨迹与历史；详情页可改写回复（保存时重跑门禁）、确认定稿、导出 Markdown。BYOK 只回末四位掩码。

## 输入结构

`facts` 必填：`store`（`name`、可选 `channel`）、`tickets`（`ticket_id`、`order_id`、`sku`、`title`、`paid_amount`、`delivery_date`、`request_date`、`reason_code`，可选 `reason_text`、`has_photo`、`opened`、`repeat_returns`、`member_level`）。顶层还需 `case_id`、`title`、`context`、`sources`。

`examples/return-triage-case.json` 为合成样例（10 张工单，5 张 P0，退款合计 ¥1645.00），只用于契约与门禁测试，不代表真实业务记录。

## 失败行为

- 未配置 `LLM_BASE_URL` / `LLM_MODEL`：直接失败，不生成分办单。
- 超时、非 2xx、非 JSON、键集不符：显式报错，CLI 退出码 3，Web 返回 502。
- 门禁不通过：抛出门禁报告，逐条列出失败规则，不落库。
- 已确认的分办单不可再改写；确认时从 `case` 重建事实与草稿、重放计划工具、重跑门禁并重算摘要，内容被改过则拒绝。
- 改写只允许改回复；原模型稿、编辑终稿和 `before/after` 日志分开保存，队列、优先级、责任与金额由程序与模型分流结论锁定。
- 模型配置每次调用实时解析：非空环境变量逐字段优先，其次 SQLite 保存值；清除 Key 不会删除外部显式环境值。

## 目录

```text
return_triage/
  domain/       spec（校验/词表/策略）· facts（硬事实）· model（模型客户端）
                tools（7 个只读证据工具）· plan（tool-or-final 与重放）
                ai_settings（BYOK）· gate（七类门禁）· engine（编排）
                render（分办单）· store（SQLite）
  iface/        Typer CLI / FastAPI Web
  templates/    7 页界面
  static/       CSS 与工作台/详情/设置脚本
examples/       合成输入
docs/           能力边界、构建状态、商用标准、页面与自检、截图
tests/          契约、硬事实、模型、门禁、阶段 C 规划与端到端流程
```

## 开发边界

- Python 3.10+；依赖见 `pyproject.toml`，开发用 `.[dev]`。
- 不在仓库提交真实 Key；`.env.example` 只有占位。
- CI 用合成 HTTP 端点跑真实模型调用路径，证明协议与门禁集成；真实模型效果需接入自己的模型另测。
- 不在本机跑项目 pytest，测试以远端 CI 的 JUnit 为准。
- 运费承担目前只作为分办信息展示，不进退款金额计算，属于已知技术债。

## 作者

Alistair Monroe · GitHub @wushiyi105-jpg · ValterRandy@outlook.com
