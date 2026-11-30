"""PART 3 - Reports and storage  (owner: Atharva Purohit)
Objectives: O6 (category summary, text report), O7 (save and reload data).

Formatting functions return strings (they never print).
File functions are the data layer.
"""

import datetime
import json
import os
import shutil

from part1_money import (new_group, fmt, add_member, split_equal, split_custom,
                         make_expense)
from part2_settlement import (check_group, net_balances, settle,
                              apply_transfers, category_totals)

DATA_FILE = "splitsmart_data.json"
REPORT_FILE = "splitsmart_report.txt"


def format_history(group):
    if not group["expenses"]:
        return "No expenses recorded yet."
    lines = []
    for i, e in enumerate(group["expenses"], 1):
        lines.append("#%d  %s  %s  [%s]" % (i, e["date"], e["description"], e["category"]))
        lines.append("     Paid by %s: %s" % (e["payer"], fmt(e["total"])))
        parts = ", ".join("%s %s" % (n, fmt(s)) for n, s in e["split"].items())
        lines.append("     Split: " + parts)
    return "\n".join(lines)


def format_balances(group):
    if not group["members"]:
        return "No members yet."
    bal = net_balances(group)
    width = max(len(m) for m in bal)
    lines = []
    for name, b in bal.items():
        if b > 0:
            lines.append("%-*s  gets back   %s" % (width, name, fmt(b)))
        elif b < 0:
            lines.append("%-*s  owes        %s" % (width, name, fmt(-b)))
        else:
            lines.append("%-*s  is settled" % (width, name))
    return "\n".join(lines)


def format_settlement(group):
    bal = net_balances(group)
    payments = settle(bal)
    if not payments:
        return "Everyone is settled. No payments needed."
    lines = ["%d. %s pays %s %s" % (i, p, r, fmt(a))
             for i, (p, r, a) in enumerate(payments, 1)]
    people = sum(1 for b in bal.values() if b != 0)
    lines.append("")
    lines.append("%d payment(s) clear all dues (limit: %d for %d people with a balance)."
                 % (len(payments), people - 1, people))
    after = apply_transfers(bal, payments)
    ok = all(v == 0 for v in after.values())
    lines.append("Check: after these payments every balance is %s"
                 % ("Rs 0.00" if ok else "NOT zero - something is wrong"))
    return "\n".join(lines)


def format_summary(group):
    totals = category_totals(group)
    if not totals:
        return "No expenses recorded yet."
    grand = sum(totals.values())
    lines = []
    for cat, amount in sorted(totals.items(), key=lambda x: -x[1]):
        lines.append("%-14s %14s  (%5.1f%%)" % (cat, fmt(amount), amount * 100 / grand))
    lines.append("%-14s %14s" % ("TOTAL", fmt(grand)))
    return "\n".join(lines)


def build_report(group):
    """Full text report: history, balances, settlement plan, summary."""
    bar = "=" * 60
    parts = [
        bar,
        "SplitSmart Report - " + datetime.date.today().isoformat(),
        "Members: " + (", ".join(group["members"]) or "(none)"),
        bar, "", "EXPENSES", "-" * 60, format_history(group), "",
        "BALANCES", "-" * 60, format_balances(group), "",
        "SETTLEMENT PLAN", "-" * 60, format_settlement(group), "",
        "CATEGORY SUMMARY", "-" * 60, format_summary(group), "",
    ]
    return "\n".join(parts)


def demo_group():
    """Sample group used by the demo option (and by tests)."""
    g = new_group()
    for n in ("Asha", "Ben", "Chirag", "Dia"):
        add_member(g, n)
    day = "2026-11-29"
    g["expenses"].append(make_expense(
        "Groceries", "Food", "Asha", 120000,
        split_equal(120000, ["Asha", "Ben", "Chirag", "Dia"]), day))
    g["expenses"].append(make_expense(
        "Cab to airport", "Travel", "Chirag", 85000,
        split_equal(85000, ["Asha", "Chirag", "Dia"]), day))
    g["expenses"].append(make_expense(
        "Movie night", "Entertainment", "Dia", 120000,
        split_custom(120000, {"Asha": 20000, "Ben": 30000, "Chirag": 30000, "Dia": 40000}),
        day))
    return g


def save_group(group, path=DATA_FILE):
    """Save safely: write a temporary file first, then replace the real one."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(group, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def load_group(path=DATA_FILE):
    """Load a group. Returns (group, message).

    Missing file -> empty group. Damaged file -> a .damaged copy is kept
    and an empty group is returned with an explanatory message.
    """
    if not os.path.exists(path):
        return new_group(), ""
    try:
        with open(path, "r", encoding="utf-8") as f:
            group = json.load(f)
        problems = check_group(group)
    except (OSError, ValueError) as err:
        group, problems = None, [str(err)]
    if problems:
        backup = path + ".damaged"
        try:
            shutil.copyfile(path, backup)
        except OSError:
            backup = "(could not copy)"
        return new_group(), ("Saved file was damaged (%s). A copy was kept as %s."
                             % (problems[0], backup))
    return group, "Loaded %d member(s) and %d expense(s)." % (
        len(group["members"]), len(group["expenses"]))


def export_report(group, path=REPORT_FILE):
    with open(path, "w", encoding="utf-8") as f:
        f.write(build_report(group))
    return path
