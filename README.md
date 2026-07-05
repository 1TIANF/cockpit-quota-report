# cockpit-quota-report

Antigravity Cockpit 号池额度监控工具。终端输出，手机可读。

## 功能

- 总消耗 / 日消耗 token 统计，含缓存命中率
- 每个账号状态：✅ 正常 / 🟡 紧张 / 🔒 不可用 / ⛔ 封禁
- 小时 / 周剩余额度百分比
- 可选：tokscale 成本拆分（按平台）

## 依赖

- Python 3.10+
- [Antigravity Cockpit](https://github.com/anthropics/antigravity-cockpit) 已安装并配置
- `npx`（可选，用于 tokscale 成本追踪）

## 快速开始

```bash
# 人类可读输出
python3 quota_report.py

# JSON 输出（可管道给 jq、脚本、仪表盘）
python3 quota_report.py --json

# 跳过 tokscale 刷新（更快，无成本数据）
python3 quota_report.py --no-tokscale
```

## 配置

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `COCKPIT_HOME` | `~/.antigravity_cockpit` | Cockpit 数据目录 |
| `HERMES_HOME` | `~/.hermes` | Hermes 配置目录（用于 provider 检测） |

```bash
# 自定义 Cockpit 路径
COCKPIT_HOME=/opt/cockpit python3 quota_report.py
```

## 输出示例

```
额度情况｜07-05 23:45

消耗｜总 47.18亿｜日号池 7048.2万｜缓存 86%
今日｜Hermes 6564.8万｜Codex 3.2万
成本｜$0.00
额度｜账号 8：✅2 🔒6

号池｜47.18亿 token

账号
🔒 acct-01｜小时99%｜周1%
🔒 acct-02｜小时99%｜周8%
✅ acct-03｜小时99%｜周0%
✅ acct-04｜小时99%｜周0%
```

## 状态图标

| 图标 | 含义 |
|---|---|
| ✅ | 正常可用 |
| 🟡 | 小时额度剩余 <20%，仍可路由 |
| 🔒 | Token 过期 / 需重登 / 当前不可路由 |
| ⛔ | 封禁 / 停用 |

## Hermes Agent 集成（可选）

如果你使用 [Hermes Agent](https://github.com/NousResearch/hermes-agent)，可以作为 skill 安装：

```bash
cp -r hermes-skill/ ~/.hermes/skills/cockpit-quota-report/

# 然后在聊天中触发：
# "额度情况" / "号池情况" / "cockpit额度"
```

Hermes skill 在独立 CLI 基础上增加了对话触发、手机格式规则和诊断参考。

## 开源说明

本工具是 [Antigravity Cockpit](https://github.com/anthropics/antigravity-cockpit) 的社区配套工具，非官方项目。

## 许可证

MIT
