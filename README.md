# python_project
SplitSmart is a Python-based shared expense management and settlement optimization application that helps groups track expenses, split costs fairly, calculate individual balances, and generate optimized settlement plans. It uses integer-based paise calculations to ensure accurate financial transactions and JSON for data storage.
"""SplitSmart - a shared expense manager and settlement optimizer.

Three layers:
  1. Interface layer  - the ONLY code that uses input() and print()
  2. Core logic layer - pure functions, no I/O, easy to test
  3. Data layer       - saving / loading JSON, exporting the text report

All money is stored as a whole number of paise (Rs 1 = 100 paise),
so there are no floating-point rounding errors.

Run:   python splitsmart.py
Test:  python -m unittest
"""

import datetime
import json
import os
import shutil
from decimal import Decimal, InvalidOperation

DATA_FILE = "splitsmart_data.json"
REPORT_FILE = "splitsmart_report.txt"
CATEGORIES = ["Food", "Travel", "Utilities", "Entertainment", "Other"]
MAX_TRIES = 3
MAX_NAME_LEN = 30


# =====================================================================
# 2. CORE LOGIC LAYER  (pure functions: no input, no print)
# =====================================================================

def new_group():
    """Return an empty group."""
    return {"members": [], "expenses": []}


def to_paise(text, allow_zero=False):
    """Convert text such as '850' or '1,200.50' to an integer number of paise.

    Raises ValueError with a friendly message if the text is not a valid amount.
    """
    cleaned = str(text).strip().replace(",", "")
    if cleaned.lower().startswith("rs"):
        cleaned = cleaned[2:].strip()
    if not cleaned:
        raise ValueError("Amount cannot be empty.")
    try:
        value = Decimal(cleaned)
    except InvalidOperation:
        raise ValueError("'%s' is not a valid number." % text)
    if not value.is_finite():
        raise ValueError("'%s' is not a valid number." % text)
    if value < 0 or (value == 0 and not allow_zero):
        raise ValueError("Amount must be greater than zero.")
    if value != value.quantize(Decimal("0.01")):
        raise ValueError("Use at most 2 decimal places (paise).")
    return int(value * 100)


def fmt(paise):
    """Format paise as text, e.g. 120000 -> 'Rs 1,200.00'."""
    sign = "-" if paise < 0 else ""
    whole, frac = divmod(abs(paise), 100)
    return "%sRs %s.%02d" % (sign, format(whole, ","), frac)


def clean_name(name):
    """Tidy a member name; raise ValueError if it is not acceptable."""
    name = " ".join(str(name).split())
    if not name:
        raise ValueError("Name cannot be empty.")
    if len(name) > MAX_NAME_LEN:
        raise ValueError("Name is too long (max %d characters)." % MAX_NAME_LEN)
    return name


def add_member(group, name):
    """Add a uniquely named member (case-insensitive). Returns the stored name."""
    name = clean_name(name)
    if name.lower() in (m.lower() for m in group["members"]):
        raise ValueError("'%s' is already in the group." % name)
    group["members"].append(name)
    return name


def split_equal(total, participants):
    """Split total paise equally; the first people get one extra paisa each
    so the shares always add up exactly."""
    if not participants:
        raise ValueError("Choose at least one person to share the expense.")
    base, extra = divmod(total, len(participants))
    return {p: base + (1 if i < extra else 0) for i, p in enumerate(participants)}


def split_custom(total, shares):
    """Validate custom shares (dict name -> paise) against the total."""
    if not shares:
        raise ValueError("Choose at least one person to share the expense.")
    added = sum(shares.values())
    if added != total:
        raise ValueError(
            "Shares add up to %s but the total is %s (difference %s)."
            % (fmt(added), fmt(total), fmt(abs(total - added))))
    return dict(shares)


def make_expense(description, category, payer, total, split, date=None):
    """Build an expense record (a plain dict that can be saved as JSON)."""
    return {
        "date": date or datetime.date.today().isoformat(),
        "description": " ".join(str(description).split()),
        "category": category,
        "payer": payer,
        "total": total,
        "split": dict(split),
    }


def check_expense(expense, members):
    """Return a list of problems with an expense (empty list = valid)."""
    problems = []
    try:
        if not expense["description"]:
            problems.append("description is empty")
        if expense["payer"] not in members:
            problems.append("payer '%s' is not a member" % expense["payer"])
        total = expense["total"]
        if not isinstance(total, int) or isinstance(total, bool) or total <= 0:
            problems.append("total must be a positive whole number of paise")
        split = expense["split"]
        if not isinstance(split, dict) or not split:
            problems.append("split is missing")
        else:
            for name, share in split.items():
                if name not in members:
                    problems.append("'%s' in split is not a member" % name)
                if not isinstance(share, int) or isinstance(share, bool) or share < 0:
                    problems.append("share of '%s' is invalid" % name)
            if not problems and sum(split.values()) != total:
                problems.append("shares do not add up to the total")
        if expense["category"] not in CATEGORIES:
            problems.append("unknown category '%s'" % expense["category"])
        expense["date"]
    except (KeyError, TypeError):
        problems.append("expense is missing a field")
    return problems


def check_group(group):
    """Return a list of problems with a whole group (empty list = valid)."""
    if not isinstance(group, dict) or not isinstance(group.get("members"), list) \
            or not isinstance(group.get("expenses"), list):
        return ["file does not look like a SplitSmart group"]
    problems = []
    members = group["members"]
    if not all(isinstance(m, str) and m.strip() for m in members):
        return ["member names must be non-empty text"]
    if len({m.lower() for m in members}) != len(members):
        problems.append("member names are not unique")
    for i, exp in enumerate(group["expenses"], 1):
        if not isinstance(exp, dict):
            problems.append("expense #%d is not valid" % i)
            continue
        for p in check_expense(exp, members):
            problems.append("expense #%d: %s" % (i, p))
    return problems


def net_balances(group):
    """Net balance per member in paise: positive = gets back, negative = owes."""
    bal = {m: 0 for m in group["members"]}
    for e in group["expenses"]:
        bal[e["payer"]] += e["total"]
        for name, share in e["split"].items():
            bal[name] -= share
    return bal


def settle(balances):
    """Greedy settlement: the biggest debtor pays the biggest creditor.

    Returns a list of (payer, receiver, paise). At most n-1 payments.
    """
    creditors = sorted([[n, b] for n, b in balances.items() if b > 0],
                       key=lambda x: (-x[1], x[0]))
    debtors = sorted([[n, -b] for n, b in balances.items() if b < 0],
                     key=lambda x: (-x[1], x[0]))
    payments = []
    i = j = 0
    while i < len(debtors) and j < len(creditors):
        pay = min(debtors[i][1], creditors[j][1])
        payments.append((debtors[i][0], creditors[j][0], pay))
        debtors[i][1] -= pay
        creditors[j][1] -= pay
        if debtors[i][1] == 0:
            i += 1
        if creditors[j][1] == 0:
            j += 1
    return payments


def apply_transfers(balances, payments):
    """Return new balances after the payments are made (self-check)."""
    result = dict(balances)
    for payer, receiver, amount in payments:
        result[payer] += amount
        result[receiver] -= amount
    return result


def category_totals(group):
    """Total spent per category, in paise (only categories with spending)."""
    totals = {}
    for e in group["expenses"]:
        totals[e["category"]] = totals.get(e["category"], 0) + e["total"]
    return totals


# ---- text formatting (returns strings; never prints) -----------------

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


# =====================================================================
# 3. DATA LAYER  (files)
# =====================================================================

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


# =====================================================================
# 1. INTERFACE LAYER  (the only place that uses input() and print())
# =====================================================================

def print_menu():
    print("\n===== SplitSmart =====")
    print("1. Add member")
    print("2. Add expense")
    print("3. View expense history")
    print("4. Show balances")
    print("5. Show settlement plan")
    print("6. Category summary")
    print("7. Export text report")
    print("8. Load demo data")
    print("0. Save and exit")


def ask_valid(prompt, parser, tries=MAX_TRIES):
    """Ask until parser(text) succeeds. parser raises ValueError on bad input.
    Returns None after too many failures."""
    for attempt in range(tries):
        try:
            return parser(input(prompt))
        except ValueError as err:
            print("  ! " + str(err))
            if attempt < tries - 1:
                print("  Please try again.")
    print("  Too many invalid attempts. Cancelled.")
    return None


def make_pick_one(options):
    def parse(text):
        try:
            n = int(text.strip())
        except ValueError:
            raise ValueError("Enter a number from 1 to %d." % len(options))
        if not 1 <= n <= len(options):
            raise ValueError("Enter a number from 1 to %d." % len(options))
        return options[n - 1]
    return parse


def make_pick_many(options):
    def parse(text):
        text = text.strip().lower()
        if text == "all":
            return list(options)
        chosen = []
        for piece in text.split(","):
            try:
                n = int(piece.strip())
            except ValueError:
                raise ValueError("Enter numbers separated by commas, or 'all'.")
            if not 1 <= n <= len(options):
                raise ValueError("Numbers must be between 1 and %d." % len(options))
            if options[n - 1] not in chosen:
                chosen.append(options[n - 1])
        # keep group order so the "extra paisa" rule is predictable
        return [o for o in options if o in chosen]
    return parse


def parse_yes_no(text):
    t = text.strip().lower()
    if t in ("y", "yes"):
        return True
    if t in ("n", "no"):
        return False
    raise ValueError("Please answer y or n.")


def print_list(title, items):
    print(title)
    for i, item in enumerate(items, 1):
        print("  %d. %s" % (i, item))


def action_add_member(group):
    name = ask_valid("Member name: ", lambda t: add_member(group, t))
    if name:
        print("Added: " + name)
        return True
    return False


def action_add_expense(group):
    if len(group["members"]) < 2:
        print("Add at least 2 members first (option 1).")
        return False
    desc = ask_valid("Description (e.g. Groceries): ",
                     lambda t: _non_empty(t, "Description"))
    if desc is None:
        return False
    print_list("Categories:", CATEGORIES)
    cat = ask_valid("Category number: ", make_pick_one(CATEGORIES))
    if cat is None:
        return False
    members = group["members"]
    print_list("Members:", members)
    payer = ask_valid("Who paid? Enter number: ", make_pick_one(members))
    if payer is None:
        return False
    total = ask_valid("Total amount in Rs (e.g. 850 or 850.50): ", to_paise)
    if total is None:
        return False
    people = ask_valid("Who shared this expense? Numbers separated by commas, or 'all': ",
                       make_pick_many(members))
    if people is None:
        return False
    kind = ask_valid("Split type - 1 = equal, 2 = custom amounts: ",
                     make_pick_one([1, 2]))
    if kind is None:
        return False

    if kind == 1:
        split = split_equal(total, people)
    else:
        split = None
        for attempt in range(MAX_TRIES):
            print("Enter each person's share. Together they must add up to %s." % fmt(total))
            shares = {}
            for p in people:
                value = ask_valid("  Share of %s (Rs): " % p,
                                  lambda t: to_paise(t, allow_zero=True))
                if value is None:
                    return False
                shares[p] = value
            try:
                split = split_custom(total, shares)
                break
            except ValueError as err:
                print("  ! " + str(err) + " Please enter the shares again.")
        if split is None:
            print("  Too many invalid attempts. Cancelled.")
            return False

    expense = make_expense(desc, cat, payer, total, split)
    group["expenses"].append(expense)
    print("Recorded: %s - %s paid by %s." % (desc, fmt(total), payer))
    print("  Split: " + ", ".join("%s %s" % (n, fmt(s)) for n, s in split.items()))
    return True


def _non_empty(text, label):
    text = " ".join(text.split())
    if not text:
        raise ValueError("%s cannot be empty." % label)
    return text


def action_history(group):
    print(format_history(group))


def action_balances(group):
    print(format_balances(group))


def action_settlement(group):
    print(format_settlement(group))


def action_summary(group):
    print(format_summary(group))


def action_export(group):
    try:
        path = export_report(group)
        print("Report written to " + path)
    except OSError as err:
        print("Could not write report: %s" % err)


def action_demo(group):
    if group["members"] or group["expenses"]:
        answer = ask_valid("This replaces the current group. Continue? (y/n): ", parse_yes_no)
        if not answer:
            return False
    demo = demo_group()
    group["members"] = demo["members"]
    group["expenses"] = demo["expenses"]
    print("Demo data loaded. Try options 3, 4, 5, 6 and 7.")
    return True


def main():
    group, message = load_group()
    if message:
        print(message)
    actions = {
        "1": action_add_member, "2": action_add_expense, "3": action_history,
        "4": action_balances, "5": action_settlement, "6": action_summary,
        "7": action_export, "8": action_demo,
    }
    changes = {"1", "2", "8"}  # options that modify the group
    while True:
        print_menu()
        choice = input("Choose an option (0-8): ").strip()
        if choice == "0":
            break
        action = actions.get(choice)
        if action is None:
            print("  ! Please choose a number from 0 to 8.")
            continue
        changed = action(group)
        if choice in changes and changed:
            try:
                save_group(group)
            except OSError as err:
                print("  ! Could not save: %s" % err)
    try:
        save_group(group)
        print("Saved to %s. Goodbye!" % DATA_FILE)
    except OSError as err:
        print("Could not save: %s" % err)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        print("\nExiting.")

