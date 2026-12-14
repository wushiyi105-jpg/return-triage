# 构建状态

- 阶段：C（四能力 + 7 个只读工具 + tool-or-final + 7 页 UI + BYOK）已完成
- 建仓时间：2026-12-10T01:12:12+08:00
- 版本：0.4.1
- 核心模型闭环：完成（三键输出 + 12 项门禁 + 证据规划与确认重放）
- 当前可运行：`intake` 硬事实草稿、`run` 直接分诊、`agent` 先查证据再分诊、`show`/`export`、`revise` 回复改写、`confirm` 摘要与工具重放校验、`history`；`settings-show/set/clear/probe`；Web 7 页同能力
- 测试：阶段 B 的 5 个测试文件 + 阶段 C `test_agent.py` 6 项 + 新增 `test_hardening.py`、`test_settings.py`、`test_evidence.py`；随 CI 在 Python 3.10 / 3.12 各跑一遍
- 样例：10 张合成工单，P0 5 张，待补证 1 张，风控复核 2 张，退款合计 ¥1645.00
- 阶段 C 证据：4 步 3 工具，12 项门禁全过；合成 HTTP 4 次决策；7 页截图 9 张
- 0.4.1 整改：确认时从 case 重建事实、原稿/编辑终稿/日志三分离、plan 逐工具重放并绑定唯一末步 final、实时 effective_config、15 文件原始字节 manifest 与篡改检查
- 下一步：以同 SHA CI 结果和证据索引送 Codex 复验
