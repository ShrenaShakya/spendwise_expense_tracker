"""Generate SpendWise synthetic transactions (demo data, not real)."""
import numpy as np, pandas as pd

rng = np.random.default_rng(42)
# user: (salary, rent, share of salary spent in a normal month)
USERS = {"demo_user_001": (45000, 12000, .72),
         "demo_user_002": (80000, 18000, .68),
         "demo_user_003": (58000, 14000, .75)}
# category: (share of non-rent budget, payments per month, description, merchant)
CATS = {"Food": (.17, 12, "Meal or snacks", "Restaurant"),
        "Groceries": (.27, 4, "Household groceries", "Grocery Store"),
        "Transport": (.10, 10, "Local travel", "Ride Service"),
        "Utilities": (.12, 3, "Utility bill", "Utility Provider"),
        "Shopping": (.12, 2, "Shopping", "Retail Store"),
        "Entertainment": (.08, 3, "Leisure", "Entertainment Venue"),
        "Health": (.05, 1, "Health expense", "Health Store"),
        "Education": (.05, 1, "Learning expense", "Education Center"),
        "Other": (.04, 2, "Miscellaneous", "Local Market")}
# Higher spending around Dashain and Tihar (Oct-Nov) and New Year (Apr)
SEASON = {10: 1.30, 11: 1.18, 4: 1.08}
METHODS = ["Cash", "Digital Wallet", "Debit Card", "Credit Card", "Bank Transfer"]

rows, planted = [], []
def add(user, kind, amount, cat, desc, merchant, method, date):
    rows.append(dict(user_id=user, transaction_type=kind, amount_npr=round(float(amount), 2),
                     category=cat, description=desc, merchant=merchant,
                     payment_method=method, transaction_date=date))
    return rows[-1]

months = pd.period_range("2025-12", "2026-11", freq="M")
for user, (salary, rent, share) in USERS.items():
    odd_months = set(rng.choice(12, size=6, replace=False))
    for i, m in enumerate(months):
        day = lambda lo=1, hi=m.days_in_month: f"{m}-{rng.integers(lo, hi + 1):02d}"
        add(user, "income", salary * (1 + .004 * i), "Salary", "Monthly salary", "Employer", "Bank Transfer", f"{m}-01")
        add(user, "expense", rent, "Rent", "Monthly rent", "Landlord", "Bank Transfer", day(1, 5))
        budget = (salary * share - rent) * SEASON.get(m.month, 1) * (1 + .006 * i)
        for cat, (w, n, desc, merchant) in CATS.items():
            count = max(1, rng.poisson(n))
            total = budget * w * rng.normal(1, .10)
            for part in rng.dirichlet(np.full(count, 8)):
                add(user, "expense", max(50, total * part), cat, desc, merchant, rng.choice(METHODS), day())
        if i in odd_months:
            cat = str(rng.choice(["Shopping", "Health", "Entertainment", "Food"]))
            typical = np.median([r["amount_npr"] for r in rows if r["user_id"] == user and r["category"] == cat])
            amount = min(typical * rng.uniform(4, 7), salary * .25)
            planted.append(add(user, "expense", amount, cat, CATS[cat][2], CATS[cat][3], "Credit Card", day()))

df = pd.DataFrame(rows).sort_values(["user_id", "transaction_date"], kind="stable").reset_index(drop=True)
df.insert(0, "transaction_id", [f"SW{i:05d}" for i in range(1, len(df) + 1)])
df.to_csv("spendwise_transactions_v2.csv", index=False)

# Answer key for testing anomaly detection. Do not train on this file.
keys = ["user_id", "transaction_date", "category", "amount_npr"]
df.merge(pd.DataFrame(planted)[keys])[["transaction_id"] + keys].to_csv("planted_anomalies.csv", index=False)
