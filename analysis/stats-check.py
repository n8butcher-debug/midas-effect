"""Independent audit of the downloaded season data. Python 3.9+ with no dependencies.
Run python stats-check.py [path to the complete CSV or original JSON].
"""
from itertools import combinations, product
from pathlib import Path
from statistics import mean, median
from math import sqrt
import csv
import json
import sys

def read_export(path):
    """Rebuild the measures from the names, checking the exported counts."""
    rows = []
    with path.open(encoding="utf-8-sig", newline="") as source:
        for row in csv.DictReader(source):
            if row["Status"] != "Completed":
                continue
            boss = {}
            for field, column in [("names", "Boss_names"), ("guest", "Crossover_names"),
                                  ("both", "Both_names"), ("launch", "Launch_names")]:
                boss[field] = row[column].split(" | ") if row[column] else []
            names, guests, pairs, launch = (set(boss[k]) for k in ("names", "guest", "both", "launch"))
            if (guests | pairs | launch) - names:
                raise ValueError(f'Unknown boss in {row["Season"]}')
            checks = {"Boss_count": names, "Crossover_count": guests, "Mythic_and_vault_count": pairs,
                      "Crossover_both_count": guests & pairs, "Launch_boss_count": launch,
                      "Launch_both_count": launch & pairs, "Launch_crossover_both_count": launch & guests & pairs}
            for key, group in checks.items():
                if len(group) != int(row[key]):
                    raise ValueError(f'{row["Season"]} has an inconsistent {key}')
            rows.append(dict(n=row["Season"], title=row["Name"], c=int(row["Release_chapter"]),
                             rating=float(row["Score_100"]), boss=boss))
    return rows


here = Path(__file__).resolve().parent
default = here / "raw.json"
if not default.exists():
    default = here / "seasons.csv"
path = Path(sys.argv[1]) if len(sys.argv) > 1 else default
data = read_export(path) if path.suffix.lower() == ".csv" else json.loads(path.read_text(encoding="utf-8-sig"))
if len({d["n"] for d in data}) != len(data):
    raise ValueError("Each season must appear only once")

def seasons(launch):
    result = []
    for r in data:
        b = r.get("boss")
        if not b:
            continue
        names = set(b["launch" if launch else "names"])
        rewards = names.intersection(b["both"])
        guests = names.intersection(b["guest"])
        result.append(dict(id=r["n"], title=r["title"], chapter=r["c"], rating=r["rating"], total=len(names),
                           rewards=len(rewards), guests=len(guests), ip=len(rewards & guests)))
    return result

def strata(rows, key):
    return [[r for r in rows if r[key] == c] for c in sorted({r[key] for r in rows})]

def chapters(rows):
    return strata(rows, "chapter")

def ratings(rows):
    return [r["rating"] for r in rows]

def split(rows, pred):
    return [r for r in rows if pred(r)], [r for r in rows if not pred(r)]

def summary(rows, pred, label="", show=True, match="chapter"):
    high, other = split(rows, pred)
    if not high or not other:
        if show:
            print(label, "No comparison")
        return None
    avg_high, avg_other = mean(ratings(high)), mean(ratings(other))
    if show:
        print(f"{label}  n={len(high)} vs {len(other)}  {avg_high:.4f} vs {avg_other:.4f}  gap={avg_high-avg_other:+.4f}")
    num = den = wins = pairs = 0
    permutations = []
    for group in strata(rows, match):
        a, b = split(group, pred)
        if not a or not b:
            continue
        weight = len(a)*len(b)/len(group)
        gap = mean(ratings(a)) - mean(ratings(b))
        num += gap*weight
        den += weight
        wins += sum(x > y for x in ratings(a) for y in ratings(b))
        pairs += len(a)*len(b)
        if show:
            mu = mean(ratings(group))
            permutations.append([sum(t) - len(a)*mu for t in combinations(ratings(group),len(a))])
    if not den:
        if show:
            print(f"  No shared groups for {match}")
        return None
    if show:
        total = extreme = 0
        for assignment in product(*permutations):
            total += 1
            extreme += abs(sum(assignment)) >= abs(num)-1e-8
        unit = "chapters" if match == "chapter" else "equal boss counts"
        print(f"  Within {unit} {num/den:+.4f}  favorable pairs {wins}/{pairs}  exact two-sided p={extreme}/{total}={extreme/total:.6f}")
    return num/den

def centered(rows, key):
    return [r[key]-mean(k[key] for k in block) for block in chapters(rows) for r in block]

def dot(u,v):
    return sum(x*y for x,y in zip(u,v))

def estimates(rows):
    y = centered(rows,"rating")
    x = centered(rows,"total")
    b = centered(rows,"rewards")
    t = centered([dict(r, multi=int(multi(r))) for r in rows], "multi")
    for name,z in [("Total bosses",x),("Reward pairs",b)]:
        print(f"  {name} chapter-centered r={dot(y,z)/sqrt(dot(z,z)*dot(y,y)):.5f}")
    v = [a-c*dot(x,t)/dot(x,x) for a,c in zip(t,x)]
    print(f"  Gap adjusting for chapter and total count={dot(y,v)/dot(v,v):+.4f}")
    for key in ["id","chapter"]:
        runs = [summary([x for x in rows if x[key]!=out], multi, show=False) for out in set(x[key] for x in rows)]
        runs = [d for d in runs if d is not None]
        unit = "season" if key == "id" else "chapter"
        print(f"  Omit one {unit}, adjusted gap ranges from {min(runs):+.4f} to {max(runs):+.4f}")

def multi(r):
    return r["rewards"] >= 2

def crossover(r):
    return r["ip"] > 0

# Each roster definition has its own eligible seasons. Keep the same season ratings.
regular = [r for r in seasons(False) if r["id"] not in ("OG", "Remix") and r["total"]]
launch_rows = {r["id"]: r for r in seasons(True) if r["id"] not in ("OG", "Remix")}
first_day = [r for r in launch_rows.values() if r["total"]]
eligible = [r for r in regular if multi(r)]
launch_eligible = [r for r in first_day if multi(r)]

print("Main analysis excluding OG and Chapter 2 Remix")
print("Each season counts once. A qualifying boss awards a Mythic and vault access.")

without_top = [r for r in regular if r["id"] != "C2S2"]
print("\nTwo ways to group the same seasons. Values are average ratings out of 100 (season count).")
for label, pred in [("Any guest boss vs Fortnite originals only", lambda r: r["guests"]),
                    ("2+ qualifying bosses vs 0 or 1", multi)]:
    print(label)
    for sample, rows in [("All", regular), ("Without Top Secret", without_top)]:
        a, b = split(rows, pred)
        x, y = mean(ratings(a)), mean(ratings(b))
        print(f"  {sample:<18} n={len(rows)}   {x:.1f} ({len(a)}) vs {y:.1f} ({len(b)})   gap {x-y:+.1f} points")

print("\nAverage rating by number of qualifying bosses over the full season")
for n in (0, 1, 2):
    group = [r for r in regular if min(r["rewards"], 2) == n]
    label = "2+" if n == 2 else str(n)
    print(f"  {label:>2}   {mean(ratings(group)):.1f} ({len(group)} seasons)")

print("\nCompare seasons with 2+ qualifying bosses against other seasons with bosses.")
summary(regular, multi, "Full season")
summary(first_day, multi, "Launch roster")
print("  Qualifying bosses in the higher-count launch group", sorted(r["rewards"] for r in launch_eligible))
if not any(r["rewards"] == 2 for r in first_day):
    print("  No season launched with exactly two qualifying bosses. These data cannot identify a minimum.")

def descriptive(rows, pred):
    high, other = split(rows, pred)
    gap = mean(ratings(high)) - mean(ratings(other))
    return f"{mean(ratings(high)):.4f} ({len(high)}) vs {mean(ratings(other)):.4f} ({len(other)}), gap={gap:+.4f}"

def sensitivity(rows):
    high, low = split(rows, multi)
    print(f"  Difference in group medians {median(ratings(high))-median(ratings(low)):+.4f}")
    gaps = []
    for omitted in rows:
        a, b = split([r for r in rows if r != omitted], multi)
        gaps.append((mean(ratings(a)) - mean(ratings(b)), omitted["title"]))
    for value, title in (min(gaps), max(gaps)):
        print(f"  Leave-one-out endpoint {value:+.4f} without {title}")
    print("  Any crossover boss vs originals only", descriptive(rows, lambda r: r["guests"]))
    for label, group in zip(("Any crossover", "Originals only"), split(rows, lambda r: r["guests"])):
        print(f"  {label}, comparing 2+ with 0 or 1:", descriptive(group, multi))
    comparable = []
    for group in strata(rows, "total"):
        if not all(split(group, multi)):
            continue
        comparable.extend(group)
        print(f'  {group[0]["total"]} bosses:', descriptive(group, multi))
    print("  Seasons with comparable boss counts:", len(comparable), "of", len(rows))
    summary(comparable, multi, "  Restricted to shared roster sizes", match="total")
    joint = [g for group in chapters(rows) for g in strata(group, "total") if all(split(g, multi))]
    print("  Seasons with overlap on BOTH chapter and total boss count:", sum(map(len, joint)))
    for g in joint:
        print(f'  Chapter {g[0]["chapter"]}, {g[0]["total"]} bosses:', descriptive(g, multi))

print(f"\nSeasons with 2+ qualifying bosses ranked among all {len(regular)} boss seasons excluding throwbacks")
for rank, row in enumerate(sorted(regular, key=lambda r: -r["rating"]), 1):
    if multi(row):
        guest = "guest with both rewards" if crossover(row) else "originals with both rewards"
        print(f'  #{rank}  {row["title"]}  {row["rating"]:.2f}  {guest}')

print("\nFull-season sensitivity checks excluding both throwbacks")
sensitivity(regular)
print("\nLaunch sensitivity checks excluding both throwbacks")
sensitivity(first_day)
print("Launch rosters with at least three bosses:", descriptive([r for r in first_day if r["total"] >= 3], multi))

print("\nCrossovers among seasons with 2+ qualifying bosses, excluding OG and Remix")
summary(eligible, crossover, "Full season")
summary(eligible, lambda r: crossover(launch_rows[r["id"]]), "Launch guests on the same seasons")
summary(launch_eligible, crossover, "Launch rosters")

print("\nFull-season checks excluding OG and Remix")
summary(without_top, multi, "Without Top Secret")
summary([r for r in regular if r["chapter"] != 2], multi, "Without Chapter 2")
for block in chapters(regular):
    summary(block, multi, f'  Chapter {block[0]["chapter"]}')
estimates(regular)
print("\nLaunch check excluding OG and Remix")
summary([r for r in first_day if r["chapter"] != 2], multi, "Without Chapter 2")

# Preserve the wider comparisons, but separate them from the published sample.
for launch in [False, True]:
    rule = "Launch roster" if launch else "Full season"
    print(f"\n{rule} sensitivity check including Chapter 2 Remix")
    all_rows = seasons(launch)
    boss = [r for r in all_rows if r["total"]]
    qualifying, rest = split(boss,multi)
    for i in range(3):
        r = [x for x in boss if min(x["rewards"],2)==i]
        if r:
            tier = "2+" if i == 2 else str(i)
            print(f"  Qualifying boss count {tier}  n={len(r)}  mean={mean(ratings(r)):.4f}")
    print(f"Medians for 2+ vs 0 or 1  {median(ratings(qualifying)):.2f} vs {median(ratings(rest)):.2f}")
    summary(boss,multi,"Boss seasons including Remix")
    for block in chapters(boss):
        summary(block,multi,f'  Chapter {block[0]["chapter"]}')
    estimates(boss)
    summary(all_rows,multi,"All completed seasons including OG and Remix")
    summary([r for r in boss if r["id"]!="C2S2"],multi,"Without Top Secret, including Remix")
    summary([r for r in boss if r["chapter"]!=2],multi,"Without Chapter 2, including Remix")
    summary(boss,lambda r:r["rewards"]>0,"Any qualifying boss vs none, including Remix")
    summary(qualifying,crossover,"Crossover among seasons with 2+ qualifying bosses, including Remix")
    summary([r for r in boss if r["rewards"]],crossover,"Crossover among seasons with any qualifying boss, including Remix")
