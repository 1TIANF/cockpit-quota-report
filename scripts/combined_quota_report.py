#!/usr/bin/env python3
"""
Generate the user's compact combined account-pool quota + other-platform model usage report.

Sources:
- Cockpit account/quota live JSON under $COCKPIT_HOME (default ~/.antigravity_cockpit)
- tokscale live refresh via `npx tokscale@latest`; never silently falls back to stale cache

Never prints tokens/API keys/raw account JSON.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

BASE = Path(os.environ.get("COCKPIT_HOME", "~/.antigravity_cockpit")).expanduser()
HERMES_CONFIG = Path(os.environ.get("HERMES_HOME", "~/.hermes")).expanduser() / "config.yaml"
MIDNIGHT_BASELINE = BASE / "codex_local_access_midnight_baseline.json"

def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def fmt_num(n: Any) -> str:
    try:
        v = float(n or 0)
    except Exception:
        return "-"
    if v >= 1_000_000:
        return f"{v / 1_000_000:.1f}M"
    if v >= 10_000:
        return f"{v / 10_000:.1f}万"
    if v >= 1_000:
        return f"{v / 1_000:.1f}K"
    return str(int(v))


def fmt_wan(n: Any) -> str:
    try:
        v = float(n or 0)
    except Exception:
        return "未知"
    if v >= 100_000_000:
        return f"{v / 100_000_000:.2f}亿"
    if v >= 10_000:
        return f"{v / 10_000:.1f}万"
    return str(int(v))


def fmt_money(v: float) -> str:
    return f"${v:.2f}"


def parse_token_num(s: str) -> float:
    try:
        return float(str(s).replace(",", "").strip() or 0)
    except Exception:
        return 0.0


def pct(x: Any) -> str:
    if x in (None, ""):
        return "-"
    try:
        return f"{float(x):.0f}%"
    except Exception:
        return str(x)


def short_email(email: str) -> str:
    if not email:
        return "-"
    e = email.lower()
    name, _, domain = e.partition("@")
    if domain == "gmail.com":
        digits = "".join(ch for ch in name if ch.isdigit())
        return digits[-4:] if len(digits) >= 4 else name[-4:]
    if domain in {"hotmail.com", "outlook.com", "live.com"}:
        return name[:5]
    return name[:6]


def account_status_icon(account: dict[str, Any], detail: dict[str, Any]) -> str:
    qerr = str(detail.get("quota_error") or account.get("quota_error") or "").lower()
    suberr = str(detail.get("subscription_query_last_error") or account.get("subscription_query_last_error") or "").lower()
    combined_err = f"{qerr} {suberr}"
    reauth = detail.get("requires_reauth", account.get("requires_reauth", False))
    disabled = detail.get("disabled", account.get("disabled", False))
    if disabled or "ban" in combined_err or "封" in combined_err or "suspended" in combined_err:
        return "⛔"
    if (
        reauth
        or "refresh_token_reused" in combined_err
        or "reauth" in combined_err
        or "token_invalidated" in combined_err
        or "invalid_grant" in combined_err
        or "unauthorized" in combined_err
        or " 401" in combined_err
        or "401 " in combined_err
        or "not found" in combined_err
        or " 404" in combined_err
        or "404 " in combined_err
    ):
        return "🔒"
    return "✅"


def account_label(account: dict[str, Any], detail: dict[str, Any]) -> str:
    tags = detail.get("tags", account.get("tags", []))
    if isinstance(tags, list):
        return "/".join(str(t) for t in tags if str(t).strip())
    return str(tags) if tags else ""


def find_num(obj: Any, keys: set[str]) -> float | None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in keys and isinstance(v, (int, float)):
                return float(v)
        for v in obj.values():
            r = find_num(v, keys)
            if r is not None:
                return r
    elif isinstance(obj, list):
        for v in obj:
            r = find_num(v, keys)
            if r is not None:
                return r
    return None


def read_midnight_daily(totals: dict[str, Any], fallback_daily: dict[str, Any]) -> dict[str, Any]:
    """Use the midnight baseline cron as the user's day boundary.

    Cockpit's own daily bucket can drift from the user's reporting baseline.
    The report's “日消耗” must mean: current cumulative totals minus the
    baseline captured by cockpit-midnight-baseline at local 00:00.
    """
    today = __import__("datetime").datetime.now().strftime("%Y-%m-%d")
    if MIDNIGHT_BASELINE.exists():
        try:
            baseline = load_json(MIDNIGHT_BASELINE)
            if str(baseline.get("date") or "") == today:
                base_totals = baseline.get("totals") or {}
                daily_total = max(float(totals.get("totalTokens") or 0) - float(base_totals.get("totalTokens") or 0), 0.0)
                daily_cached = max(float(totals.get("cachedTokens") or 0) - float(base_totals.get("cachedTokens") or 0), 0.0)
                return {
                    "totalTokens": daily_total,
                    "cachedTokens": daily_cached,
                    "source": "midnight_baseline",
                    "baselineCapturedAt": baseline.get("capturedAt"),
                }
        except Exception:
            pass
    return {
        "totalTokens": fallback_daily.get("totalTokens") or fallback_daily.get("total_tokens") or 0,
        "cachedTokens": fallback_daily.get("cachedTokens") or fallback_daily.get("cached_tokens") or 0,
        "source": "cockpit_daily_fallback",
        "baselineCapturedAt": None,
    }


def read_cockpit() -> dict[str, Any]:
    required = [BASE / "codex_accounts.json", BASE / "codex_accounts", BASE / "codex_local_access_stats.json"]
    missing = [str(p) for p in required if not p.exists()]
    if missing:
        raise RuntimeError("缺少文件：" + ", ".join(missing))

    accounts = load_json(BASE / "codex_accounts.json")
    if isinstance(accounts, dict):
        accounts = accounts.get("accounts") or list(accounts.values())
    if not isinstance(accounts, list):
        accounts = []

    by_id: dict[str, dict[str, Any]] = {}
    for fn in (BASE / "codex_accounts").glob("*.json"):
        try:
            d = load_json(fn)
            if isinstance(d, dict):
                by_id[str(d.get("id") or fn.stem)] = d
        except Exception:
            continue

    stats = load_json(BASE / "codex_local_access_stats.json")
    totals = stats.get("totals") or stats.get("allTime") or stats.get("all_time") or {}
    daily_totals = (stats.get("daily") or {}).get("totals") or {}
    total_tokens = (
        totals.get("totalTokens")
        or totals.get("total_tokens")
        or find_num(stats, {"totalTokens", "total_tokens"})
        or 0
    )
    cached_tokens = (
        totals.get("cachedTokens")
        or totals.get("cached_tokens")
        or find_num(stats, {"cachedTokens", "cached_tokens"})
        or 0
    )
    daily = read_midnight_daily(totals, daily_totals)
    daily_tokens = daily.get("totalTokens") or 0
    daily_cached_tokens = daily.get("cachedTokens") or 0

    rows = []
    plus = 0
    for a in accounts:
        if not isinstance(a, dict):
            continue
        detail = by_id.get(str(a.get("id")), {})
        quota = detail.get("quota") or a.get("quota") or {}
        plan = detail.get("plan") or a.get("plan") or a.get("tier") or detail.get("plan_type") or a.get("plan_type") or ""
        if "plus" in str(plan).lower() or quota:
            plus += 1
        icon = account_status_icon(a, detail)
        rows.append(
            {
                "label": account_label(a, detail),
                "status": icon,
                "acct": short_email(a.get("email") or detail.get("email") or ""),
                "hour": pct(quota.get("hourly_percentage")),
                "week": pct(quota.get("weekly_percentage")),
            }
        )

    available = sum(1 for r in rows if r["status"] == "✅")
    return {
        "plus": plus or len(rows),
        "available": available,
        "invalid": len(rows) - available,
        "total_tokens_raw": float(total_tokens or 0),
        "cached_tokens_raw": float(cached_tokens or 0),
        "cache_hit_rate": (float(cached_tokens or 0) / float(total_tokens or 1) * 100) if float(total_tokens or 0) else 0.0,
        "daily_tokens_raw": float(daily_tokens or 0),
        "daily_cached_tokens_raw": float(daily_cached_tokens or 0),
        "daily_cache_hit_rate": (float(daily_cached_tokens or 0) / float(daily_tokens or 1) * 100) if float(daily_tokens or 0) else 0.0,
        "total_tokens": fmt_wan(total_tokens),
        "cached_tokens": fmt_wan(cached_tokens),
        "daily_tokens": fmt_wan(daily_tokens),
        "daily_cached_tokens": fmt_wan(daily_cached_tokens),
        "daily_source": daily.get("source"),
        "daily_baseline_captured_at": daily.get("baselineCapturedAt"),
        "rows": rows,
    }


def parse_money(s: str) -> float:
    m = re.search(r"\$\s*([0-9]+(?:\.[0-9]+)?)", s)
    return float(m.group(1)) if m else 0.0


def parse_tokscale_live(text: str) -> tuple[list[dict[str, str]], str] | None:
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
    rows: list[dict[str, str]] = []
    total_cost = None
    for raw in text.splitlines():
        line = raw.strip()
        if not (line.startswith("│") and line.endswith("│")):
            continue
        cells = [c.strip() for c in line.strip("│").split("│")]
        # Client Provider Model Resolved Input Output Cache Write Cache Read Total Cost Cost/1M
        if len(cells) < 11 or cells[0] in {"Client", "Total"}:
            if len(cells) >= 10 and cells[0] == "Total":
                total_cost = cells[9].replace(" ", "")
            continue
        if cells[0].startswith("─") or cells[0].startswith("┌"):
            continue
        cost = cells[9].replace(" ", "")
        input_tokens = parse_token_num(cells[4])
        output_tokens = parse_token_num(cells[5])
        cache_tokens = parse_token_num(cells[7])
        rows.append(
            {
                "platform": cells[1].replace(", ", "/"),
                "model": cells[2],
                "input": fmt_num(input_tokens),
                "output": fmt_num(output_tokens),
                "cache": fmt_num(cache_tokens),
                "token_count": input_tokens + output_tokens + cache_tokens,
                "cost": cost,
                "cost_float": parse_money(cost),
            }
        )
    if not rows:
        return None
    rows.sort(key=lambda r: float(r.get("cost_float", 0)), reverse=True)
    for r in rows:
        r.pop("cost_float", None)
    if not total_cost:
        total_cost = f"${sum(parse_money(r['cost']) for r in rows):.2f}"
    return rows, total_cost


def is_pool_gpt_row(row: dict[str, str]) -> bool:
    """Rows billed/represented by the cockpit Plus account pool."""
    platform = row.get("platform", "").lower()
    model = row.get("model", "").lower()
    if model.startswith("gpt-"):
        return True
    if platform in {"custom/openai", "openai", "custom, openai"}:
        return True
    return False


def split_tokscale_rows(rows: list[dict[str, str]] | None) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    if not rows:
        return [], []
    pool_rows = [r for r in rows if is_pool_gpt_row(r)]
    non_pool_rows = [r for r in rows if not is_pool_gpt_row(r)]
    return pool_rows, non_pool_rows


def sum_cost_value(rows: list[dict[str, Any]] | None) -> float:
    if not rows:
        return 0.0
    return sum(parse_money(str(r.get("cost", "0"))) for r in rows)


def sum_cost(rows: list[dict[str, Any]] | None) -> str:
    return fmt_money(sum_cost_value(rows))


def sum_tokens(rows: list[dict[str, Any]] | None) -> float:
    if not rows:
        return 0.0
    return sum(float(r.get("token_count") or 0) for r in rows)


def provider_usage(rows: list[dict[str, Any]] | None) -> list[tuple[str, float, float]]:
    totals: dict[str, dict[str, float]] = {}
    for r in rows or []:
        platform = str(r.get("platform") or "unknown")
        if platform not in totals:
            totals[platform] = {"cost": 0.0, "tokens": 0.0}
        totals[platform]["cost"] += parse_money(str(r.get("cost", "0")))
        totals[platform]["tokens"] += float(r.get("token_count") or 0)
    return sorted(((k, v["cost"], v["tokens"]) for k, v in totals.items()), key=lambda x: x[1], reverse=True)


def provider_costs(rows: list[dict[str, Any]] | None) -> list[tuple[str, float]]:
    return [(name, cost) for name, cost, _tokens in provider_usage(rows)]


def active_other_platforms() -> set[str]:
    """Providers currently configured outside the cockpit account pool.

    Used only for the detailed “其他平台” section. The total still includes all
    non-pool historical usage, but details should not spam old providers that
    are no longer part of the current Hermes model/fallback/auxiliary setup.
    """
    active: set[str] = set()
    try:
        import yaml  # type: ignore
        cfg = yaml.safe_load(HERMES_CONFIG.read_text(encoding="utf-8")) or {}
        model = cfg.get("model") or {}
        main_provider = str(model.get("provider") or "").strip().lower()
        if main_provider and main_provider not in {"cockpit-codex-api", "cockpit_codex_api"}:
            active.add(main_provider.replace("-", "_"))
        for item in cfg.get("fallback_providers") or []:
            if isinstance(item, dict):
                provider = str(item.get("provider") or "").strip().lower()
                if provider and provider not in {"cockpit-codex-api", "cockpit_codex_api"}:
                    active.add(provider.replace("-", "_"))
        aux = cfg.get("auxiliary") or {}
        if isinstance(aux, dict):
            for value in aux.values():
                if isinstance(value, dict):
                    provider = str(value.get("provider") or "").strip().lower()
                    if provider and provider not in {"auto", "cockpit-codex-api", "cockpit_codex_api"}:
                        active.add(provider.replace("-", "_"))
    except Exception:
        pass
    return active or {"xiaomi", "openrouter"}


def is_current_detail_provider(provider: str, active: set[str]) -> bool:
    p = provider.lower().replace("-", "_").strip()
    # Keep exact current providers only. Do not show stale aliases such as
    # openrouter_free just because the string contains "openrouter".
    return p in active


def read_tokscale() -> tuple[list[dict[str, Any]], list[dict[str, Any]], str, str, str]:
    # returns pool_gpt_rows, non_pool_rows, pool_cost, non_pool_cost, source_note
    try:
        live = subprocess.run(
            ["bash", "-lc", "npx tokscale@latest"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=90,
        )
        # Do not require returncode == 0 here: tokscale may print a complete table
        # and still exit oddly when the TTY/render layer is unhappy.
        parsed = parse_tokscale_live(live.stdout or "")
        if parsed:
            rows, _total = parsed
            pool_rows, non_pool_rows = split_tokscale_rows(rows)
            return pool_rows, non_pool_rows, sum_cost(pool_rows), sum_cost(non_pool_rows), ""
    except Exception as e:
        return [], [], "$0.00", "$0.00", f"（tokscale 实时刷新失败：{e}）"

    return [], [], "$0.00", "$0.00", "（tokscale 实时刷新失败，未使用缓存）"


def read_tokscale_today_clients() -> tuple[dict[str, dict[str, float]], str]:
    """Return today's local-client usage from tokscale, keyed by client.

    This is a different lens from cockpit's local-access counter: tokscale scans
    local client histories (Hermes Agent, Codex CLI, etc.) and can split the day
    by client. Use it to show Hermes vs Codex on the report panel.
    """
    try:
        live = subprocess.run(
            ["bash", "-lc", "npx tokscale@latest --today --json --no-spinner"],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=90,
        )
        data = json.loads(live.stdout or "{}")
        out: dict[str, dict[str, float]] = {}
        for row in data.get("entries") or []:
            client = str(row.get("client") or "unknown").lower()
            total = float(row.get("input") or 0) + float(row.get("output") or 0) + float(row.get("cacheRead") or 0) + float(row.get("cacheWrite") or 0)
            cost = float(row.get("cost") or 0)
            messages = float(row.get("messageCount") or 0)
            if client not in out:
                out[client] = {"tokens": 0.0, "cost": 0.0, "messages": 0.0}
            out[client]["tokens"] += total
            out[client]["cost"] += cost
            out[client]["messages"] += messages
        return out, "" if out else "（tokscale 今日客户端拆分为空）"
    except Exception as e:
        return {}, f"（tokscale 今日客户端拆分失败：{e}）"


def health_counts(rows: list[dict[str, Any]]) -> tuple[int, int, int]:
    normal = tight = invalid = 0
    for r in rows:
        if r.get("status") != "✅":
            invalid += 1
            continue
        try:
            hour_num = float(str(r.get("hour", "")).rstrip("%"))
        except Exception:
            hour_num = 100.0
        if hour_num < 20:
            tight += 1
            r["status"] = "🟡"
        else:
            normal += 1
    return normal, tight, invalid


def aggregate_quota(rows: list[dict[str, Any]]) -> tuple[float, float]:
    hour = week = 0.0
    for r in rows:
        if r.get("status") in {"🔒", "⛔"}:
            continue
        try:
            hour += float(str(r.get("hour", "0")).rstrip("%"))
        except Exception:
            pass
        try:
            week += float(str(r.get("week", "0")).rstrip("%"))
        except Exception:
            pass
    return hour, week


def render() -> str:
    import time
    started = time.perf_counter()
    cockpit = read_cockpit()
    pool_rows, non_pool_rows, pool_cost, non_pool_cost, note = read_tokscale()
    today_clients, today_note = read_tokscale_today_clients()
    elapsed = time.perf_counter() - started

    normal, tight, invalid = health_counts(cockpit["rows"])
    agg_hour, agg_week = aggregate_quota(cockpit["rows"])
    pool_tokens_raw = float(cockpit.get("total_tokens_raw") or 0)
    other_tokens_raw = sum_tokens(non_pool_rows)
    total_tokens_raw = pool_tokens_raw + other_tokens_raw
    total_cost_value = parse_money(pool_cost) + parse_money(non_pool_cost)
    hermes_today = today_clients.get("hermes", {}).get("tokens", 0.0)
    codex_today = today_clients.get("codex", {}).get("tokens", 0.0)

    from datetime import datetime
    lines = [
        f"额度情况｜{datetime.now().strftime('%m-%d %H:%M')}｜{elapsed:.1f}s",
        "",
        f"消耗｜总 {fmt_wan(total_tokens_raw)}｜日号池 {cockpit['daily_tokens']}｜缓存 {cockpit['daily_cache_hit_rate']:.1f}%",
        f"今日｜Hermes {fmt_wan(hermes_today)}｜Codex {fmt_wan(codex_today)}{today_note}",
        f"成本｜总 {fmt_money(total_cost_value)}｜号池 {pool_cost}｜其他 {non_pool_cost}{note}",
        f"额度｜5小时 {agg_hour:.0f}%｜周 {agg_week:.0f}%｜账号 {len(cockpit['rows'])}：✅{normal} 🟡{tight} 🔒{invalid}",
        "",
        f"号池｜{cockpit['total_tokens']} token",
        f"其他平台｜总 {fmt_wan(other_tokens_raw)} token｜{non_pool_cost}",
        "",
        "其他平台明细｜仅当前在用",
    ]
    if note:
        lines.append(f"未取得 tokscale 实时数据{note}")
    else:
        active = active_other_platforms()
        costs = [(provider, cost, tokens) for provider, cost, tokens in provider_usage(non_pool_rows) if is_current_detail_provider(provider, active)]
        if costs:
            for provider, cost, tokens in costs:
                lines.append(f"- {provider}：约 {fmt_wan(tokens)} token｜{fmt_money(cost)}")
        else:
            lines.append("- 无当前在用其他平台消耗")

    lines.extend(["", "账号"])
    for r in cockpit["rows"]:
        label = f"{r['label']} " if r.get("label") else ""
        lines.append(f"{r['status']} {label}{r['acct']}｜小时{r['hour']}｜周{r['week']}")

    return "\n".join(lines)


def main() -> int:
    try:
        print(render())
        return 0
    except Exception as e:
        print(f"额度查询失败：{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
