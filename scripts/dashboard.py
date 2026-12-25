"""쇼케이스 맨 아래 대시보드 자료(data/dashboard.json)를 만든다. 하루 1회 GitHub Actions에서 실행.

- GitHub Actions 사용량: BILLING_TOKEN (fine-grained 토큰, Account permissions → Plan: Read-only)
- Claude 남은 크레딧(claude.계정.balance): 공개된 조회 API가 없어 Claude Console 화면의 값을 손으로 옮겨 적는다. 여기서는 건드리지 않는다.
키 값은 어디에도 적지 않는다.
"""
import json, os, sys, urllib.error, urllib.request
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
    days, repos, priv, cell, billed = {}, {}, {}, {}, 0.0
    for i in items:
        d, repo, g = i["date"][:10], str(i.get("repositoryName") or "").split("/")[-1], float(i["grossAmount"])
        days[d] = days.get(d, 0) + g
        repos[repo] = repos.get(repo, 0) + g
        billed += float(i["netAmount"])
        cell.setdefault(d, {})[repo] = cell.get(d, {}).get(repo, 0) + g
        if repo not in pub:
            priv[d] = priv.get(d, 0) + g
    # 레포를 공개↔비공개로 바꾸면 지난 날짜의 구분이 틀어지므로, 사흘 넘게 지난 날은 그때 적어 둔 값을 쓴다
    # (2026-12-25까지는 청구 화면의 실제 값 $4.01을 옮겨 적은 것이라 그대로 둔다)
    merged = dict(old.get("private_by_day", {})) if old.get("month") == MONTH else {}
    fresh_from = (NOW - timedelta(days=3)).strftime("%Y-%m-%d")
    for d, v in priv.items():
        if d > "2026-12-25" and (d not in merged or d >= fresh_from):
            merged[d] = v
    r2 = lambda m: {k: round(v, 3) for k, v in sorted(m.items())}
    top = sorted(repos, key=lambda k: -repos[k])[:5]
    # 날짜마다 상위 5개 레포의 사용액(top 순서)과 그 외 합계
    by_day = {d: [round(c.get(k, 0), 3) for k in top] + [round(sum(v for k, v in c.items() if k not in top), 3)]
              for d, c in sorted(cell.items())}
    return {"updated": NOW.strftime("%Y-%m-%d"), "month": MONTH, "rate": RATE, "included": INCLUDED,
            "billed": round(billed, 2), "private_by_day": r2(merged), "repos": top,
            "others": len(repos) - len(top), "by_day": by_day}


def main():
    doc, bad = json.loads(OUT.read_text(encoding="utf-8")), False
    key = os.environ.get("BILLING_TOKEN", "").strip()
    if not key:
        print("github: BILLING_TOKEN 없음 → 이전 값 유지")
        return 0
    try:
        doc["github"] = github(key, doc.get("github") or {})
        print("github: 갱신")
    except urllib.error.HTTPError as e:
        bad = True
        print(f"::error::github: HTTP {e.code} {e.read().decode('utf-8', 'replace')[:200]}")
    except Exception as e:  # noqa: BLE001
        bad = True
        print(f"::error::github: {type(e).__name__} {e}")
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
