import pandas as pd
import streamlit as st
from aios_data import format_time, require_snapshot
from ui import page_footer

snapshot = require_snapshot()
accounts = snapshot.table("accounts")

st.caption("Simulated · no real orders")

if accounts.empty:
    st.info("No paper account has been created yet.")
    st.stop()

names = accounts["account_id"].tolist()
default = names.index("paper") if "paper" in names else 0
account_id = names[default] if len(names) == 1 else st.selectbox("Account", names, index=default)
account = accounts[accounts["account_id"] == account_id].iloc[0]


def _of_account(table: str) -> pd.DataFrame:
    rows = snapshot.table(table)
    return rows[rows["account_id"] == account_id] if "account_id" in rows else rows


def _money(value: float) -> str:
    return f"Rp {value:,.0f}" if account["currency"] == "IDR" else f"{account['currency']} {value:,.2f}"


positions, trades, equity_history = (_of_account(t) for t in ("positions", "trades", "portfolio_snapshots"))
if positions.empty and trades.empty and equity_history.empty:
    # One honest line instead of five identical tiles and three empty tables.
    with st.container(border=True):
        st.markdown("**No paper trades yet**")
        st.markdown(f"Starting balance **{_money(account['equity'])}**")
        st.page_link("app_pages/briefs.py", label="See the decision briefs", icon=":material/arrow_forward:")
    page_footer()
    st.stop()

with st.container(horizontal=True):
    st.metric("Cash", _money(account["cash"]), border=True)
    st.metric("Equity", _money(account["equity"]), border=True)
    st.metric("Buying power", _money(account["buying_power"]), border=True)
    open_positions = int((positions["status"] == "open").sum()) if not positions.empty else 0
    st.metric("Open positions", open_positions, border=True)
    st.metric("Trades", len(trades), border=True)

with st.container(border=True):
    st.subheader("Equity over time", anchor=False)
    if equity_history.empty:
        st.info("No snapshots yet.")
    else:
        st.line_chart(equity_history, x="timestamp", y="equity", alt="Paper account equity over time")

left, right = st.columns(2)
with left:
    with st.container(border=True):
        st.subheader("Positions", anchor=False)
        if positions.empty:
            st.info("No positions.")
        else:
            st.dataframe(
                positions[["symbol", "direction", "quantity", "average_price", "realized_pnl", "status"]],
                hide_index=True,
                alt="Paper positions",
            )
with right:
    with st.container(border=True):
        st.subheader("Trades", anchor=False)
        if trades.empty:
            st.info("No trades.")
        else:
            st.dataframe(
                trades.assign(executed_at=trades["executed_at"].map(format_time))[
                    ["executed_at", "symbol", "action", "quantity", "fill_price", "fee", "tax"]
                ],
                hide_index=True,
                alt="Paper trades",
            )

page_footer()
