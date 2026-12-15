"""
Charts for the report, drawn from the CSV/JSON files written by run_baseline.py and
experiments.py (no solving here).    python plots.py   ->  results/figures/*.png
"""
import csv
import json
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

VERSION = os.environ.get("CHE652_DATA", "workbook")
ROOT = "results" if VERSION == "workbook" else f"results_{VERSION}"
OUT = f"{ROOT}/figures"
EXP = f"{ROOT}/experiments"
S1, S2, GREY = "#257de0", "#f47230", "#c9c9c9"   # categorical slots 1-2, neutral
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"

plt.rcParams.update({
    "font.size": 10, "axes.edgecolor": TEXT2, "axes.labelcolor": TEXT, "xtick.color": TEXT2,
    "ytick.color": TEXT2, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "legend.frameon": False, "figure.dpi": 150, "savefig.bbox": "tight",
})


def rows(name):
    with open(os.path.join(EXP, f"{name}.csv"), encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def ok(r):
    return r.get("total_usd") not in (None, "")


def money(x):
    return f"\\${x:,.0f}"   # escaped: a bare $ starts matplotlib math mode


def cost_breakdown():
    keys = ["purchase", "labour", "assembly_setup", "packaging", "freight", "duty"]
    labels = ["Purchase", "Labour", "Assembly setup", "Packaging", "Freight", "Import duty"]
    best = json.load(open(f"{ROOT}/baseline/summary.json"))["cost_breakdown_usd"]
    rot = json.load(open(f"{ROOT}/rule_of_thumb/summary.json"))["cost_breakdown_usd"]
    fig, ax = plt.subplots(figsize=(7.5, 3.8))
    y = range(len(keys))
    h = 0.38
    ax.barh([i - h / 2 for i in y], [best[k] for k in keys], h - 0.04, color=S1, label="Optimal plan")
    ax.barh([i + h / 2 for i in y], [rot[k] for k in keys], h - 0.04, color=S2,
            label="Rule of thumb (cheapest list price)")
    for i, k in enumerate(keys):
        for off, v in ((-h / 2, best[k]), (h / 2, rot[k])):
            ax.text(v + 600, i + off, money(v), va="center", fontsize=8, color=TEXT)
    ax.set_yticks(list(y), labels)
    ax.invert_yaxis()
    ax.set_xlabel("USD per machine")
    ax.xaxis.set_major_formatter(lambda v, _: f"{v / 1000:,.0f}k")
    ax.grid(axis="y", visible=False)
    ax.set_xlim(0, max(max(best.values()), max(rot.values())) * 1.15)
    ax.legend(loc="lower right")
    ax.set_title(f"Cost per machine: optimal {money(sum(best.values()))} vs rule of thumb "
                 f"{money(sum(rot.values()))}", loc="left", color=TEXT)
    fig.savefig(f"{OUT}/cost_breakdown.png")
    plt.close(fig)


def assembly_sites():
    rs = sorted([r for r in rows("sites") if ok(r)], key=lambda r: float(r["per_machine_usd"]))
    names = [r["assembly"] for r in rs]
    vals = [float(r["per_machine_usd"]) for r in rs]
    fig, ax = plt.subplots(figsize=(7.5, 5))
    ax.barh(names, vals, 0.7, color=[S1] + [GREY] * (len(vals) - 1))
    for n, v in zip(names, vals):
        ax.text(v + 800, n, f"{money(v)}  (+{(v / vals[0] - 1):.1%})" if v != vals[0] else money(v),
                va="center", fontsize=8, color=TEXT)
    ax.invert_yaxis()
    ax.set_xlim(0, max(vals) * 1.22)
    ax.set_xlabel("USD per machine, best plan given that assembly site")
    ax.xaxis.set_major_formatter(lambda v, _: f"{v / 1000:,.0f}k")
    ax.grid(axis="y", visible=False)
    ax.set_title("Where to assemble: cost when final assembly is forced into each country",
                 loc="left", color=TEXT)
    fig.savefig(f"{OUT}/assembly_sites.png")
    plt.close(fig)


def leadtime():
    rs = rows("leadtime")
    fig, ax = plt.subplots(figsize=(7.5, 4))
    no_limit_x = 34
    tags = ((("updated air rate", S1), ("workbook air rate", S2)) if VERSION == "2025"
            else (("workbook air rate", S1), ("market-like air rate", S2)))
    for tag, color in tags:
        pts = []
        for r in rs:
            if not r["scenario"].startswith(tag) or not ok(r):
                continue
            lim = r["scenario"].split("limit ")[1]
            x = no_limit_x if lim == "None" else float(lim)
            pts.append((x, float(r["per_machine_usd"])))
        pts.sort()
        label = {"workbook air rate": "Air at $0.0035/kg/km (workbook)",
                 "market-like air rate": "Air at $0.0005/kg/km (market-like)",
                 "updated air rate": "Air at $0.0005/kg/km (updated data)"}[tag]
        ax.plot([p[0] for p in pts], [p[1] for p in pts], color=color, lw=2, marker="o", ms=5,
                label=label)
    xt = [4, 6, 8, 10, 12, 14, 16, 20, 25, 30, no_limit_x]
    ax.set_xticks(xt, [str(x) for x in xt[:-1]] + ["no\nlimit"])
    ax.set_xlabel("Maximum lead time allowed, days (component leg + part leg + delivery)")
    ax.set_ylabel("USD per machine")
    ax.yaxis.set_major_formatter(lambda v, _: money(v))
    ax.legend(loc="upper right")
    ax.set_title("Cost against the delivery-time limit" if VERSION == "2025" else
                 "Speed costs money: Indian suppliers unavailable, so components must travel",
                 loc="left", color=TEXT)
    fig.savefig(f"{OUT}/leadtime_tradeoff.png")
    plt.close(fig)


def risk_2025():
    rs = [r for r in rows("risk") if ok(r)]
    x = [float(r["scenario"].split()[-1]) for r in rs]
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.5, 5), sharex=True)
    a1.plot(x, [float(r["per_machine_usd"]) for r in rs], color=S1, lw=2, marker="o", ms=5)
    a1.set_ylabel("USD per machine")
    a1.yaxis.set_major_formatter(lambda v, _: money(v))
    n = int(rs[0]["n_lines"])
    a2.plot(x, [n - int(r["lines_bought_outside_india"]) for r in rs], color=S1, lw=2, marker="o", ms=5)
    a2.set_ylabel(f"order lines bought\nin India (of {n})")
    a2.set_ylim(-1, n + 2)
    a2.set_xlabel("Risk premium per OECD risk category, % (updated data uses 5)")
    for a in (a1, a2):
        a.axvline(5, color=TEXT2, lw=1, ls="--")
    a1.set_title("Cost and Indian sourcing as country risk is weighted more heavily",
                 loc="left", color=TEXT)
    fig.savefig(f"{OUT}/risk_premium.png")
    plt.close(fig)


def risk():
    if VERSION == "2025":
        return risk_2025()
    rs = [r for r in rows("risk") if ok(r)]
    x = [float(r["scenario"].split()[-1]) for r in rs]
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(7.5, 5), sharex=True)
    a1.plot(x, [float(r["per_machine_usd"]) for r in rs], color=S1, lw=2, marker="o", ms=5)
    a1.set_ylabel("USD per machine")
    a1.yaxis.set_major_formatter(lambda v, _: money(v))
    a2.plot(x, [int(r["lines_bought_outside_india"]) for r in rs], color=S1, lw=2, marker="o", ms=5)
    for xi, r in zip(x, rs):
        if r["magnet_from"] != "India":
            a2.annotate(f"magnet from {r['magnet_from']}", (xi, int(r["lines_bought_outside_india"])),
                        textcoords="offset points", xytext=(0, 8), ha="center", fontsize=7, color=TEXT2)
            break
    a2.set_ylabel(f"order lines bought\noutside India (of {rs[0]['n_lines']})")
    a2.set_ylim(-1, int(rs[0]["n_lines"]))
    a2.set_xlabel("Risk multiplier applied to Indian prices (data: 1.00; other countries average "
                  f"{x[4]:.2f})")
    for a in (a1, a2):
        a.axvline(x[4], color=TEXT2, lw=1, ls="--")
    a1.set_title("With an average risk premium, India still supplies 85 of 89 order lines", loc="left", color=TEXT)
    fig.savefig(f"{OUT}/india_risk.png")
    plt.close(fig)


def tornado():
    rs = {r["scenario"]: r for r in rows("tornado") if ok(r)}
    params = [("price_scale", "Component prices"), ("wage_scale", "Wages"), ("duty_scale", "Import duty"),
              ("setup_scale", "Assembly setup cost"), ("air_rate", "Air freight rate"),
              ("sea_rate", "Sea freight rate")]
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6), sharey=True)
    for ax, case in zip(axes, ("base", "no Indian suppliers")):
        ref = float(rs[f"{case} | reference"]["per_machine_usd"])
        for i, (p, lab) in enumerate(params):
            for f, color, off in (("0.8", S1, -0.19), ("1.2", S2, 0.19)):
                r = rs.get(f"{case} | {p} x{f}")
                if r:
                    d = float(r["per_machine_usd"]) - ref
                    ax.barh(i + off, d, 0.34, color=color,
                            label=f"{'-' if f == '0.8' else '+'}20%" if i == 0 else None)
                    if abs(d) < 500:   # too small to see: print the number
                        ax.text(0, i + off, f"  {'+' if d >= 0 else '-'}\\${abs(d):,.0f}",
                                va="center", fontsize=7, color=TEXT2)
        ax.axvline(0, color=TEXT2, lw=1)
        ax.set_yticks(range(len(params)), [p[1] for p in params])
        ax.invert_yaxis()
        ax.grid(axis="y", visible=False)
        ax.xaxis.set_major_formatter(lambda v, _: f"{'+' if v > 0 else ''}{v / 1000:,.0f}k")
        ax.set_xlabel("Change in USD per machine")
        ax.set_title(f"{case} (reference {money(ref)})", loc="left", color=TEXT, fontsize=10)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper right", ncol=2)
    fig.suptitle("One-at-a-time sensitivity, each parameter -20% / +20%", x=0.02, ha="left", color=TEXT)
    fig.savefig(f"{OUT}/tornado.png")
    plt.close(fig)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for f in (cost_breakdown, assembly_sites, leadtime, risk, tornado):
        try:
            f()
            print("wrote", f.__name__)
        except FileNotFoundError as err:
            print("skipped", f.__name__, "-", err)
