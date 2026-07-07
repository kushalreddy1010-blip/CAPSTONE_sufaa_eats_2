import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# ------------------------------------------------------------------
# PAGE CONFIG
# ------------------------------------------------------------------
st.set_page_config(page_title="SufraEats Dubai Dashboard", layout="wide")

# A richer, more distinguishable palette than the plotly default (Bold + Vivid mixed)
BASE_PALETTE = [
    "#2E86AB", "#E76F51", "#2A9D8F", "#F4A261", "#8E44AD",
    "#E9C46A", "#264653", "#C1121F", "#6A994E", "#457B9D",
    "#BC6C25", "#5F0F40",
]
UNKNOWN_GREY = "#B0B0B0"

# ------------------------------------------------------------------
# LOAD DATA
# ------------------------------------------------------------------
@st.cache_data
def load_data():
    orders = pd.read_csv("orders.csv")
    rest = pd.read_csv("restaurants.csv")

    # Merge orders with restaurant info
    df = orders.merge(rest, on="restaurant_id", how="left")

    # Fill any gaps so every row/revenue is still counted
    for col in ["zone", "cuisine", "restaurant_name", "price_tier"]:
        if col in df.columns:
            df[col] = df[col].fillna("Unknown")
    df["promo_code"] = df["promo_code"].fillna("No promo code")
    df["promo_used"] = df["promo_code"].apply(
        lambda x: "No code used" if str(x).strip().lower() in ["no promo code", "nan", ""] else "Promo used"
    )
    df["is_ramadan_promo"] = df["promo_code"].astype(str).str.upper().str.contains("RAMADAN")

    df["date"] = pd.to_datetime(df["date"], format="%d-%m-%Y", errors="coerce")
    df["net_revenue"] = df["basket_value"] - df["discount_amount"]

    # A block is "unknown" at the deepest level with missing identity - always shown grey
    df["is_unknown_block"] = (
        (df["zone"] == "Unknown") | (df["cuisine"] == "Unknown") | (df["restaurant_name"] == "Unknown")
    )

    return df

df = load_data()

# Build one consistent color per cuisine, used everywhere. "Unknown" is always grey.
known_cuisines = sorted(c for c in df["cuisine"].unique() if c != "Unknown")
CUISINE_COLOR_MAP = {c: BASE_PALETTE[i % len(BASE_PALETTE)] for i, c in enumerate(known_cuisines)}
CUISINE_COLOR_MAP["Unknown"] = UNKNOWN_GREY

# ------------------------------------------------------------------
# SIDEBAR FILTERS
# ------------------------------------------------------------------
st.sidebar.header("Filters")

def multiselect_all(label, options):
    sel = st.sidebar.multiselect(label, options, default=list(options))
    return sel if sel else list(options)

zones = multiselect_all("Zone", sorted(df["zone"].unique()))
cuisines = multiselect_all("Cuisine", sorted(df["cuisine"].unique()))
statuses = multiselect_all("Order Status", sorted(df["order_status"].unique()))
channels = multiselect_all("Order Channel", sorted(df["order_channel"].unique()))
payments = multiselect_all("Payment Method", sorted(df["payment_method"].unique()))
cust_types = multiselect_all("Customer Type", sorted(df["customer_type"].unique()))
promo_filter = multiselect_all("Promo Usage", sorted(df["promo_used"].unique()))

min_date, max_date = df["date"].min(), df["date"].max()
date_range = st.sidebar.date_input("Date range", (min_date, max_date), min_value=min_date, max_value=max_date)
if isinstance(date_range, tuple) and len(date_range) == 2:
    start_date, end_date = pd.to_datetime(date_range[0]), pd.to_datetime(date_range[1])
else:
    start_date, end_date = min_date, max_date

f = df[
    df["zone"].isin(zones)
    & df["cuisine"].isin(cuisines)
    & df["order_status"].isin(statuses)
    & df["order_channel"].isin(channels)
    & df["payment_method"].isin(payments)
    & df["customer_type"].isin(cust_types)
    & df["promo_used"].isin(promo_filter)
    & (df["date"] >= start_date)
    & (df["date"] <= end_date)
].copy()

st.title("🍽️ SufraEats — Dubai Food Delivery Performance Dashboard")
st.caption(f"Showing {len(f):,} of {len(df):,} orders based on current filters.")

if f.empty:
    st.warning("No data matches the selected filters. Try widening your filter selection.")
    st.stop()

# ------------------------------------------------------------------
# SECTION 1 — OVERVIEW / KPIs
# ------------------------------------------------------------------
st.header("1. Overview")

delivered = f[f["order_status"] == "Delivered"]
cancelled_rate = (f["order_status"] == "Cancelled").mean() * 100
refunded_rate = (f["order_status"] == "Refunded").mean() * 100

k1, k2, k3, k4, k5, k6 = st.columns(6)
k1.metric("Total Revenue", f"AED {f['net_revenue'].sum():,.0f}")
k2.metric("Total Orders", f"{len(f):,}")
k3.metric("Avg Basket Size", f"AED {f['basket_value'].mean():,.1f}")
k4.metric("Cancellation Rate", f"{cancelled_rate:.1f}%")
k5.metric("Refund Rate", f"{refunded_rate:.1f}%")
k6.metric("Avg Delivery Time", f"{f['delivery_time_min'].mean():.1f} min")

c1, c2 = st.columns(2)
with c1:
    zone_rev = f.groupby("zone", as_index=False)["net_revenue"].sum().sort_values("net_revenue", ascending=False)
    fig = px.bar(zone_rev, x="zone", y="net_revenue", text_auto=".2s", color="zone",
                 color_discrete_sequence=BASE_PALETTE, title="Revenue by Zone",
                 labels={"net_revenue": "Revenue (AED)", "zone": "Zone"})
    fig.update_layout(showlegend=False)
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Total revenue generated by each delivery zone.")

with c2:
    status_counts = f["order_status"].value_counts(normalize=True).mul(100).round(1).reset_index()
    status_counts.columns = ["order_status", "pct"]
    status_color_map = {"Delivered": "#2A9D8F", "Cancelled": "#C1121F", "Refunded": "#F4A261"}
    fig = px.pie(status_counts, names="order_status", values="pct", title="Order Status Breakdown",
                 color="order_status", color_discrete_map=status_color_map, hole=0.4)
    fig.update_traces(textinfo="percent+label")
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Share of orders that were delivered, cancelled, or refunded (always sums to 100%).")

# ------------------------------------------------------------------
# SECTION 2 — ZONE -> CUISINE -> RESTAURANT TREEMAP
# ------------------------------------------------------------------
st.header("2. Revenue Distribution: Zone → Cuisine → Restaurant")

treemap_df = f.groupby(["zone", "cuisine", "restaurant_name"], as_index=False).agg(
    net_revenue=("net_revenue", "sum"), is_unknown_block=("is_unknown_block", "any")
)
treemap_df = treemap_df[treemap_df["net_revenue"] > 0]
# Anything flagged unknown at any level gets its own grey color key; everything else keeps its cuisine color
treemap_df["color_key"] = treemap_df.apply(
    lambda r: "Unknown" if r["is_unknown_block"] else r["cuisine"], axis=1
)
fig = px.treemap(
    treemap_df, path=[px.Constant("All Zones"), "zone", "cuisine", "restaurant_name"],
    values="net_revenue", color="color_key",
    color_discrete_map=CUISINE_COLOR_MAP,
    title="Revenue Distribution by Zone → Cuisine → Restaurant",
)
fig.update_traces(textinfo="label+percent parent+percent root")
st.plotly_chart(fig, use_container_width=True)
st.caption("Block size = revenue. Unknown zone/cuisine/restaurant blocks are shown in grey rather than dropped. Drill down from zone to cuisine to restaurant; hover for exact share.")

# ------------------------------------------------------------------
# SECTION 3 — ZONE PERFORMANCE
# ------------------------------------------------------------------
st.header("3. Zone Performance")

zone_perf = f.groupby("zone").agg(
    net_revenue=("net_revenue", "sum"),
    orders=("order_id", "count"),
    avg_basket=("basket_value", "mean"),
    cancel_rate=("order_status", lambda x: (x == "Cancelled").mean() * 100),
    refund_rate=("order_status", lambda x: (x == "Refunded").mean() * 100),
    avg_delivery_time=("delivery_time_min", "mean"),
    discount_cost=("discount_amount", "sum"),
).reset_index()
zone_perf["profit_after_costs"] = zone_perf["net_revenue"] - zone_perf["discount_cost"]

st.dataframe(
    zone_perf.style.format({
        "net_revenue": "AED {:,.0f}", "avg_basket": "AED {:,.1f}", "cancel_rate": "{:.1f}%",
        "refund_rate": "{:.1f}%", "avg_delivery_time": "{:.1f} min",
        "discount_cost": "AED {:,.0f}", "profit_after_costs": "AED {:,.0f}",
    }),
    use_container_width=True,
)

fig = go.Figure()
fig.add_bar(x=zone_perf["zone"], y=zone_perf["cancel_rate"], name="Cancellation Rate (%)")
fig.add_bar(x=zone_perf["zone"], y=zone_perf["refund_rate"], name="Refund Rate (%)")
fig.add_scatter(x=zone_perf["zone"], y=zone_perf["avg_delivery_time"], name="Avg Delivery Time (min)",
                 yaxis="y2", mode="lines+markers")
fig.update_layout(
    title="Zone Comparison: Cancellation, Refund & Delivery Time",
    yaxis=dict(title="Rate (%)"),
    yaxis2=dict(title="Minutes", overlaying="y", side="right"),
    barmode="group",
)
st.plotly_chart(fig, use_container_width=True)
st.caption("Compares operational health across zones in one view: higher bars/line = worse performance.")

trend = f.groupby([pd.Grouper(key="date", freq="ME"), "zone"], as_index=False).agg(
    revenue=("net_revenue", "sum"), orders=("order_id", "count")
)
fig = px.line(trend, x="date", y="revenue", color="zone", markers=True,
              title="Monthly Revenue Trend by Zone", labels={"revenue": "Revenue (AED)", "date": "Month"})
st.plotly_chart(fig, use_container_width=True)
st.caption("Tracks how each zone's revenue is growing or shrinking month over month.")

# ------------------------------------------------------------------
# SECTION 4 — CUISINE & PRODUCT ANALYSIS
# ------------------------------------------------------------------
st.header("4. Cuisine & Product Analysis")

c1, c2 = st.columns(2)
with c1:
    cuisine_rev = f.groupby("cuisine", as_index=False)["net_revenue"].sum()
    fig = px.pie(cuisine_rev, names="cuisine", values="net_revenue", title="Revenue Share by Cuisine",
                 color="cuisine", color_discrete_map=CUISINE_COLOR_MAP, hole=0.4)
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Each cuisine's share of total revenue (100% of all orders).")

with c2:
    tier_cuisine = f.groupby(["price_tier", "cuisine"], as_index=False)["order_id"].count()
    tier_pick = st.selectbox("Price tier to break down", sorted(f["price_tier"].unique()))
    tp = tier_cuisine[tier_cuisine["price_tier"] == tier_pick]
    fig = px.pie(tp, names="cuisine", values="order_id", title=f"Cuisine Share of Orders — {tier_pick} Tier",
                 color="cuisine", color_discrete_map=CUISINE_COLOR_MAP, hole=0.4)
    st.plotly_chart(fig, use_container_width=True)
    st.caption(f"Share of orders (not revenue) within the {tier_pick} price tier, by cuisine.")

best_cuisine_zone = f.groupby(["zone", "cuisine"], as_index=False)["net_revenue"].sum()
fig = px.bar(best_cuisine_zone, x="zone", y="net_revenue", color="cuisine", barmode="group",
             title="Best-Performing Cuisine per Zone", color_discrete_map=CUISINE_COLOR_MAP,
             labels={"net_revenue": "Revenue (AED)"})
st.plotly_chart(fig, use_container_width=True)
st.caption("Revenue generated by each cuisine within each zone — spot each zone's top cuisine at a glance.")

# ------------------------------------------------------------------
# SECTION 5 — REVENUE EXPLORER
# ------------------------------------------------------------------
st.header("5. Revenue Explorer (Time & Seasonality)")

attr_options = {
    "Zone": "zone", "Cuisine": "cuisine", "Payment Method": "payment_method",
    "Customer Type": "customer_type", "Promo Used": "promo_used", "Order Status": "order_status",
}
chosen_attr = st.selectbox("Break revenue trend down by:", list(attr_options.keys()))
gran = st.radio("Granularity", ["Daily", "Weekly", "Monthly"], horizontal=True, index=2)
freq_map = {"Daily": "D", "Weekly": "W", "Monthly": "ME"}

trend2 = f.groupby([pd.Grouper(key="date", freq=freq_map[gran]), attr_options[chosen_attr]],
                    as_index=False)["net_revenue"].sum()
fig = px.line(trend2, x="date", y="net_revenue", color=attr_options[chosen_attr], markers=True,
              title=f"Revenue Over Time by {chosen_attr}", labels={"net_revenue": "Revenue (AED)"})
st.plotly_chart(fig, use_container_width=True)
st.caption(f"Revenue trend split by {chosen_attr.lower()}; use the legend to isolate a single group.")

hour_data = f.groupby("hour", as_index=False).agg(orders=("order_id", "count"), revenue=("net_revenue", "sum"))
peak_hour = hour_data.loc[hour_data["orders"].idxmax(), "hour"]
fig = px.line(hour_data, x="hour", y="orders", markers=True, title="Order Volume by Hour of Day",
              labels={"hour": "Hour", "orders": "Orders"})
fig.add_vline(x=peak_hour, line_dash="dash", line_color="red",
              annotation_text=f"Peak hour: {peak_hour}:00", annotation_position="top")
st.plotly_chart(fig, use_container_width=True)
st.caption("Order volume across the day — the dashed line marks the single busiest hour.")

ramadan = f.groupby([pd.Grouper(key="date", freq="ME"), "is_ramadan_promo"], as_index=False)["net_revenue"].sum()
ramadan["Promo Type"] = ramadan["is_ramadan_promo"].map({True: "Ramadan Promo", False: "Other"})
ramadan_color_map = {"Ramadan Promo": "#C1121F", "Other": "#457B9D"}
fig = px.line(ramadan, x="date", y="net_revenue", color="Promo Type", markers=True,
              color_discrete_map=ramadan_color_map,
              title="Ramadan Promo Revenue vs. Other Orders", labels={"net_revenue": "Revenue (AED)"})
st.plotly_chart(fig, use_container_width=True)
st.caption("Isolates Ramadan-tagged promo revenue against everything else, month by month.")

# ------------------------------------------------------------------
# SECTION 6 — CUSTOMERS & PAYMENTS
# ------------------------------------------------------------------
st.header("6. Customers & Payments")

c1, c2, c3 = st.columns(3)
with c1:
    cust = f["customer_type"].value_counts(normalize=True).mul(100).round(1).reset_index()
    cust.columns = ["customer_type", "pct"]
    fig = px.pie(cust, names="customer_type", values="pct", title="New vs. Repeat Customers",
                 color_discrete_sequence=BASE_PALETTE, hole=0.4)
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Split between first-time and returning customers.")

with c2:
    chan = f["order_channel"].value_counts(normalize=True).mul(100).round(1).reset_index()
    chan.columns = ["order_channel", "pct"]
    fig = px.pie(chan, names="order_channel", values="pct", title="Delivery vs. Pickup vs. Dine-in",
                 color_discrete_sequence=BASE_PALETTE[3:], hole=0.4)
    st.plotly_chart(fig, use_container_width=True)
    st.caption("How customers choose to receive their order.")

with c3:
    pay = f["payment_method"].value_counts(normalize=True).mul(100).round(1).reset_index()
    pay.columns = ["payment_method", "pct"]
    fig = px.pie(pay, names="payment_method", values="pct", title="Payment Method Split",
                 color_discrete_sequence=BASE_PALETTE[6:], hole=0.4)
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Share of orders paid by each payment method.")

# ------------------------------------------------------------------
# SECTION 7 — PROMOTIONS & DISCOUNTS
# ------------------------------------------------------------------
st.header("7. Promotions & Discounts")

promo_zone = f.groupby(["zone", "promo_used"], as_index=False)["order_id"].count()
promo_zone_pct = promo_zone.copy()
promo_zone_pct["pct"] = promo_zone_pct.groupby("zone")["order_id"].transform(lambda x: x / x.sum() * 100)
promo_color_map = {"Promo used": "#2A9D8F", "No code used": "#B0B0B0"}
fig = px.bar(promo_zone_pct, x="zone", y="pct", color="promo_used", barmode="stack",
             color_discrete_map=promo_color_map,
             title="Promo Code Usage by Zone", labels={"pct": "% of Orders"})
st.plotly_chart(fig, use_container_width=True)
st.caption("Share of orders per zone using a promo code vs. no code at all.")

c1, c2 = st.columns(2)
with c1:
    ram_usage = f["is_ramadan_promo"].mean() * 100
    ram_rev = f.loc[f["is_ramadan_promo"], "net_revenue"].sum()
    ram_cost = f.loc[f["is_ramadan_promo"], "discount_amount"].sum()
    st.metric("Ramadan Promo Usage Rate", f"{ram_usage:.1f}%")
    st.metric("Ramadan Promo Revenue", f"AED {ram_rev:,.0f}")
    st.metric("Ramadan Promo Discount Cost", f"AED {ram_cost:,.0f}")

with c2:
    other_promo = f[(f["promo_used"] == "Promo used") & (~f["is_ramadan_promo"])]
    st.metric("Other Promo Usage Rate", f"{len(other_promo)/len(f)*100:.1f}%")
    st.metric("Other Promo Revenue", f"AED {other_promo['net_revenue'].sum():,.0f}")
    st.metric("Other Promo Discount Cost", f"AED {other_promo['discount_amount'].sum():,.0f}")

# ------------------------------------------------------------------
# SECTION 8 — BEST ZONE TO INVEST IN
# ------------------------------------------------------------------
st.header("8. Best Zone to Invest In")

# Growth: % change in monthly revenue from the first to the last month in the current filter
growth = trend.sort_values("date").groupby("zone").agg(first_rev=("revenue", "first"), last_rev=("revenue", "last"))
growth["growth_pct"] = ((growth["last_rev"] - growth["first_rev"]) / growth["first_rev"].replace(0, pd.NA)) * 100
growth = growth.reset_index()[["zone", "growth_pct"]]

commission = f.groupby("zone", as_index=False)["commission_rate"].mean().rename(
    columns={"commission_rate": "avg_commission_rate"}
)

score = zone_perf.merge(growth, on="zone", how="left").merge(commission, on="zone", how="left")
score["growth_pct"] = score["growth_pct"].fillna(0)

FACTOR_LABELS = {
    "revenue_score": "Revenue",
    "growth_score": "Growth Trend",
    "cancel_score": "Cancellation Rate",
    "refund_score": "Refund Rate",
    "speed_score": "Delivery Speed",
    "commission_score": "Commission Rate",
}
score["revenue_score"] = score["net_revenue"].rank(pct=True)
score["growth_score"] = score["growth_pct"].rank(pct=True)
score["cancel_score"] = 1 - score["cancel_rate"].rank(pct=True)
score["refund_score"] = 1 - score["refund_rate"].rank(pct=True)
score["speed_score"] = 1 - score["avg_delivery_time"].rank(pct=True)
score["commission_score"] = score["avg_commission_rate"].rank(pct=True)
factor_cols = list(FACTOR_LABELS.keys())
score["overall_score"] = score[factor_cols].mean(axis=1)
score = score.sort_values("overall_score", ascending=False).reset_index(drop=True)

st.caption(
    "Composite score blends six factors, each ranked relative to the other zones: revenue, revenue growth "
    "trend, cancellation rate, refund rate, delivery speed, and average commission rate (higher commission "
    "is treated as better platform monetization)."
)

c1, c2 = st.columns([1, 1])
with c1:
    fig = px.bar(score, x="zone", y="overall_score", color="zone", color_discrete_sequence=BASE_PALETTE,
                 title="Overall Zone Investment Score (Higher = Better)",
                 labels={"overall_score": "Composite Score (0-1)"})
    fig.update_layout(showlegend=False)
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Single composite ranking across all six factors.")

with c2:
    long_score = score.melt(id_vars="zone", value_vars=factor_cols, var_name="factor", value_name="factor_score")
    long_score["factor"] = long_score["factor"].map(FACTOR_LABELS)
    fig = px.bar(long_score, x="factor", y="factor_score", color="zone", barmode="group",
                 color_discrete_sequence=BASE_PALETTE,
                 title="Why: Factor-by-Factor Breakdown per Zone",
                 labels={"factor_score": "Relative Score (0-1)", "factor": "Factor"})
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Shows exactly which factors drive each zone up or down — not just the final score.")

# ---- Why invest / why not, written out per zone ----
top_zone = score.iloc[0]
st.success(
    f"**Recommended zone: {top_zone['zone']}** — it leads on balance across the six factors: "
    f"AED {top_zone['net_revenue']:,.0f} in revenue, {top_zone['growth_pct']:+.1f}% revenue growth over the "
    f"period, a {top_zone['cancel_rate']:.1f}% cancellation rate, {top_zone['refund_rate']:.1f}% refund rate, "
    f"{top_zone['avg_delivery_time']:.1f}-minute average delivery time, and a "
    f"{top_zone['avg_commission_rate']*100:.1f}% average commission rate."
)

with st.expander("Why each other zone ranked lower (and why the top pick still isn't guaranteed)"):
    for i in range(1, len(score)):
        z = score.iloc[i]
        # Identify the one or two weakest factors for this zone, in plain terms
        factor_scores = {FACTOR_LABELS[c]: z[c] for c in factor_cols}
        weakest = sorted(factor_scores.items(), key=lambda x: x[1])[:2]
        reasons = []
        for factor_name, _ in weakest:
            if factor_name == "Revenue":
                reasons.append(f"lower total revenue (AED {z['net_revenue']:,.0f})")
            elif factor_name == "Growth Trend":
                reasons.append(f"a weaker growth trend ({z['growth_pct']:+.1f}% over the period)")
            elif factor_name == "Cancellation Rate":
                reasons.append(f"a higher cancellation rate ({z['cancel_rate']:.1f}%)")
            elif factor_name == "Refund Rate":
                reasons.append(f"a higher refund rate ({z['refund_rate']:.1f}%)")
            elif factor_name == "Delivery Speed":
                reasons.append(f"slower average delivery ({z['avg_delivery_time']:.1f} min)")
            elif factor_name == "Commission Rate":
                reasons.append(f"a lower average commission rate ({z['avg_commission_rate']*100:.1f}%)")
        st.markdown(f"- **{z['zone']}** (score {z['overall_score']:.2f}) — held back mainly by {' and '.join(reasons)}.")

    st.markdown(
        "\n**Why the top pick isn't automatic:** even the leading zone can have a genuine weak spot "
        "(check its factor-by-factor bars above for the lowest bar) — a strong composite score means it "
        "wins *on balance*, not that it's best on every single measure."
    )

st.caption(
    "⚠️ This ranking is based on the current filtered time window only — short windows can be noisy. "
    "Use this as one input alongside your own judgment, not a replacement for it."
)

# ------------------------------------------------------------------
# SECTION 9 — RAW DATA
# ------------------------------------------------------------------
st.header("9. Raw Data Explorer")
st.caption("Full filtered dataset — searchable and sortable.")
st.dataframe(f, use_container_width=True, height=400)

csv_export = f.to_csv(index=False).encode("utf-8")
st.download_button("Download filtered data as CSV", csv_export, "sufraeats_filtered.csv", "text/csv")
