import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import LinearRegression

MIN_MONTHS = 3  # Minimum months of history needed to predict


def _regress(values):
    """Fit a straight line to monthly totals and predict the next month."""
    x = np.arange(len(values)).reshape(-1, 1)
    model = LinearRegression().fit(x, values)

    return max(0.0, float(model.predict([[len(values)]])[0]))


def predict_next_month(expenses, current_month):
    """Predict next month's expenses, ignoring the unfinished current month."""

    if expenses.empty:
        return {"ready": False, "months_needed": MIN_MONTHS}

    monthly = expenses.groupby(
        expenses["date"].dt.to_period("M")
    )["amount"].sum()

    monthly = monthly[monthly.index < current_month]

    if not monthly.empty:
        full_range = pd.period_range(
            monthly.index.min(),
            current_month - 1,
            freq="M"
        )
        monthly = monthly.reindex(full_range, fill_value=0)

    if len(monthly) < MIN_MONTHS:
        return {
            "ready": False,
            "months_needed": MIN_MONTHS - len(monthly)
        }

    y = monthly.to_numpy(dtype=float)

    # Backtest: predict each of the last six months
    # using only the months before it.
    start = max(MIN_MONTHS, len(y) - 6)
    lr_errors, avg_errors = [], []

    for i in range(start, len(y)):
        if y[i] > 0:
            lr_errors.append(
                abs(_regress(y[:i]) - y[i]) / y[i]
            )
            avg_errors.append(
                abs(y[:i].mean() - y[i]) / y[i]
            )

    def as_percent(errors):
        return round(float(np.mean(errors)) * 100, 1) if errors else None

    if len(y) < 6:
        reliability = "Limited history"
    elif len(y) < 12:
        reliability = "Moderate history"
    else:
        reliability = "More historical data"

    return {
        "ready": True,
        "month": str(current_month),
        "prediction": round(_regress(y), 2),
        "average": round(float(y.mean()), 2),
        "model_error_pct": as_percent(lr_errors),
        "baseline_error_pct": as_percent(avg_errors),
        "reliability":reliability,
        "history": [
            {"month": str(m), "amount": round(float(v), 2)}
            for m, v in monthly.items()
        ],
    }

class ExpenseAnomalyDetector:
    def __init__(self, contamination=0.02, random_state=0):
        self.model = IsolationForest(
            contamination=contamination,
            random_state=random_state
        )
        self.is_trained = False

    @staticmethod
    def _prepare(transactions):
        """Prepare expense amounts relative to their category medians."""
        data = transactions[
            (transactions["type"] == "expense")
            & (transactions["category"] != "Rent")
        ].copy()

        if data.empty:
            return data

        median = data.groupby("category")["amount"].transform("median")
        data["ratio"] = data["amount"] / median.replace(0, float("nan"))
        data = data.dropna(subset=["ratio"])

        return data

    def train(self, transactions):
        data = self._prepare(transactions)

        if len(data) < 30:
            raise ValueError("At least 30 expense transactions are required.")

        self.model.fit(data[["ratio"]])
        self.is_trained = True

        return self

    def predict(self, transactions):
        if not self.is_trained:
            raise ValueError("Train the model before prediction.")

        data = self._prepare(transactions)

        if data.empty:
            return data

        data["anomaly"] = self.model.predict(data[["ratio"]]) == -1
        data["anomaly_score"] = self.model.decision_function(
            data[["ratio"]]
        )

        return data


def find_unusual(expenses):
    """Used by the /api/anomalies route."""

    try:
        detector = ExpenseAnomalyDetector().train(expenses)
        data = detector.predict(expenses)
    except ValueError:
        return {"ready": False, "items": []}

    unusual = data[
        data["anomaly"] & (data["ratio"] > 1)
    ].sort_values("date", ascending=False)

    items = [
        {
            "id": int(r.id),
            "date": r.date.strftime("%Y-%m-%d"),
            "amount": float(r.amount),
            "category": r.category,
            "description": r.description,
            "times_typical": round(float(r.ratio), 1)
        }
        for r in unusual.itertuples()
    ]

    return {"ready": True, "items": items}
