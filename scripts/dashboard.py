"""쇼케이스 맨 아래 대시보드 자료(data/dashboard.json)를 만든다. 하루 1회 GitHub Actions에서 실행.

- GitHub Actions 사용량: BILLING_TOKEN (fine-grained 토큰, Account permissions → Plan: Read-only)
- Claude API 비용:       ANTHROPIC_ADMIN_KEY_LLOYDNAM, ANTHROPIC_ADMIN_KEY_VIENNANAM (계정별 Claude Console 조직의 Admin 키)
키가 없는 쪽은 건너뛰고 이전 값을 그대로 둔다. 키 값은 어디에도 적지 않는다.
"""
import json, os, sys, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "data" / "dashboard.json"
USER = "lloydknam"
RATE, INCLUDED = 0.006, 18.0   # Linux 1분 요금($), Pro 월 무료 한도($) = 3,000분
NOW = datetime.now(timezone.utc)
MONTH = NOW.strftime("%Y-%m")


def get(url, headers):
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
        return json.loads(r.read())


def public_repos():
    names, page = set(), 1
    while True:
        rows = get(f"https://api.github.com/users/{USER}/repos?per_page=100&page={page}",
                   {"Accept": "application/vnd.github+json", "Authorization": "Bearer " + os.environ["GITHUB_TOKEN"]})
        names |= {r["name"] for r in rows if not r["private"]}
        if len(rows) < 100:
            return names
        page += 1


def github(token, old):
    q = f"year={NOW.year}&month={NOW.month}"
    items = get(f"https://api.github.com/users/{USER}/settings/billing/usage?{q}",
                {"Accept": "application/vnd.github+json", "Authorization": "Bearer " + token})["usageItems"]
    items = [i for i in items if str(i.get("product", "")).lower() == "actions"]
    pub = public_repos()
    days, repos, priv, billed = {}, {}, {}, 0.0
    for i in items:
        d, repo, g = i["date"][:10], str(i.get("repositoryName") or "").split("/")[-1], float(i["grossAmount"])
        days[d] = days.get(d, 0) + g
        repos[repo] = repos.get(repo, 0) + g
        billed += float(i["netAmount"])
        if repo not in pub:
            priv[d] = priv.get(d, 0) + g
    # 레포를 공개↔비공개로 바꾸면 지난 날짜의 구분이 틀어지므로, 사흘 넘게 지난 날은 그때 적어 둔 값을 쓴다
    # (2026-12-25까지는 청구 화면의 실제 값 $4.01을 옮겨 적은 것이라 그대로 둔다)
    merged = dict(old.get("private_by_day", {})) if old.get("month") == MONTH else {}
    fresh_from = (NOW - timedelta(days=3)).strftime("%Y-%m-%d")
    for d, v in priv.items():
        if d > "2026-12-25" and (d not in merged or d >= fresh_from):
            merged[d] = v
    r2 = lambda m: {k: round(v, 2) for k, v in sorted(m.items())}
    out = {"updated": NOW.strftime("%Y-%m-%d"), "month": MONTH, "rate": RATE, "included": INCLUDED,
           "billed": round(billed, 2), "private_by_day": r2(merged), "days": r2(days),
           "repos": dict(sorted(r2(repos).items(), key=lambda x: -x[1])[:5])}
    return out


def claude(key):
    start, by, days, page = f"{MONTH}-01T00:00:00Z", {}, {}, None
    if NOW.day == 1:   # 1일에는 끝난 날이 아직 없다
        return {"updated": NOW.strftime("%Y-%m-%d"), "month": MONTH, "total": 0, "days": {}, "items": {}}
    while True:
        q = [("starting_at", start), ("ending_at", NOW.strftime("%Y-%m-%dT00:00:00Z")), ("group_by[]", "description"), ("limit", "31")]
        if page:
            q.append(("page", page))
        r = get("https://api.anthropic.com/v1/organizations/cost_report?" + urllib.parse.urlencode(q),
                {"x-api-key": key, "anthropic-version": "2026-10-21"})
        for b in r["data"]:
            for x in b["results"]:
                usd = float(x["amount"]) / 100   # 센트 단위 문자열로 온다
                name = x.get("model") or x.get("description") or "기타"
                by[name] = by.get(name, 0) + usd
                d = b["starting_at"][:10]
                days[d] = days.get(d, 0) + usd
        if not r.get("has_more"):
            break
        page = r["next_page"]
    return {"updated": NOW.strftime("%Y-%m-%d"), "month": MONTH, "total": round(sum(by.values()), 2),
            "days": {k: round(v, 2) for k, v in sorted(days.items())},
            "items": {k: round(v, 2) for k, v in sorted(by.items(), key=lambda x: -x[1])[:5]}}


def main():
    doc, bad = json.loads(OUT.read_text(encoding="utf-8")), False
    accounts = doc["claude"]
    for box, name, env, fn in ((doc, "github", "BILLING_TOKEN", lambda k: github(k, doc.get("github") or {})),
                               (accounts, "lloydnam", "ANTHROPIC_ADMIN_KEY_LLOYDNAM", claude),
                               (accounts, "viennanam", "ANTHROPIC_ADMIN_KEY_VIENNANAM", claude)):
        key = os.environ.get(env, "").strip()
        if not key:
            print(f"{name}: {env} 없음 → 이전 값 유지")
            continue
        try:
            box[name] = fn(key)
            print(f"{name}: 갱신")
        except urllib.error.HTTPError as e:
            bad = True
            print(f"::error::{name}: HTTP {e.code} {e.read().decode('utf-8', 'replace')[:200]}")
        except Exception as e:  # noqa: BLE001
            bad = True
            print(f"::error::{name}: {type(e).__name__} {e}")
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
