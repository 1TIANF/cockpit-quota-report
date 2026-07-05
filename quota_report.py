#!/usr/bin/env python3
"""
quota_report.py — Antigravity Cockpit 号池额度监控，独立 CLI 入口。

用法：
    python3 quota_report.py              # 人类可读输出
    python3 quota_report.py --json       # JSON 输出
    python3 quota_report.py --no-tokscale # 跳过 tokscale（更快）
    python3 quota_report.py --help       # 帮助
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))

from combined_quota_report import read_cockpit, parse_tokscale_live, fmt_wan


def run_tokscale() -> tuple[list[dict], str] | None:
    import subprocess
    try:
        proc = subprocess.run(
            ["npx", "tokscale@latest", "stats", "--streaming"],
            capture_output=True, text=True, timeout=45
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return parse_tokscale_live(proc.stdout)
    except Exception:
        pass
    return None


def build_report(no_tokscale: bool = False) -> dict:
    cockpit = read_cockpit()
    tokscale = None if no_tokscale else run_tokscale()
    result = {"cockpit": cockpit, "tokscale": None}
    if tokscale:
        rows, total_cost = tokscale
        hermes_tokens = sum(r.get("token_count", 0) for r in rows if "hermes" in (r.get("platform") or "").lower())
        codex_tokens = sum(r.get("token_count", 0) for r in rows if "codex" in (r.get("platform") or "").lower())
        result["tokscale"] = {
            "rows": rows, "total_cost": total_cost,
            "hermes_tokens": hermes_tokens, "codex_tokens": codex_tokens,
        }
    return result


def print_human(report: dict):
    import datetime
    c = report["cockpit"]
    ts = report.get("tokscale")
    now = datetime.datetime.now().strftime("%m-%d %H:%M")
    print(f"额度情况｜{now}\n")
    print(f"消耗｜总 {c['total_tokens']}｜日号池 {c['daily_tokens']}｜缓存 {c['cache_hit_rate']:.0f}%")
    if ts:
        print(f"今日｜Hermes {fmt_wan(ts['hermes_tokens'])}｜Codex {fmt_wan(ts['codex_tokens'])}")
        print(f"成本｜{ts['total_cost']}")
    else:
        print("今日｜(tokscale 未配置)")
        print("成本｜(tokscale 未配置)")
    avail = sum(1 for r in c["rows"] if r["status"] == "✅")
    total = len(c["rows"])
    print(f"额度｜账号 {total}：✅{avail} 🔒{total - avail}\n")
    print(f"号池｜{c['total_tokens']} token\n")
    if ts and ts["rows"]:
        by_platform: dict[str, float] = {}
        for r in ts["rows"]:
            by_platform[r["platform"]] = by_platform.get(r["platform"], 0) + r["token_count"]
        active = {p: t for p, t in by_platform.items() if t > 0}
        if active:
            print("其他平台明细｜仅当前在用")
            for p, t in sorted(active.items(), key=lambda x: -x[1]):
                print(f"- {p}：约 {fmt_wan(t)} token")
            print()
    print("账号")
    for r in c["rows"]:
        print(f"{r['status']} {r.get('acct', r.get('label', '-'))}｜小时{r.get('hour', '-')}｜周{r.get('week', '-')}")


def main():
    parser = argparse.ArgumentParser(
        description="Antigravity Cockpit 号池额度监控",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例：
  python3 quota_report.py              # 人类可读输出
  python3 quota_report.py --json       # JSON 输出
  python3 quota_report.py --json | jq .cockpit.rows

环境变量：
  COCKPIT_HOME    Cockpit 数据目录（默认 ~/.antigravity_cockpit）
  HERMES_HOME     Hermes 配置目录（默认 ~/.hermes）
""")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--no-tokscale", action="store_true", help="跳过 tokscale 刷新")
    args = parser.parse_args()
    report = build_report(no_tokscale=args.no_tokscale)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2, default=str))
    else:
        print_human(report)


if __name__ == "__main__":
    main()
