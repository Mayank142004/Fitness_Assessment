import os
import polars as pl
import streamlit as st
from generate_data import save_mock_data, generate_mock_ledgers
from engine import PolarsReconciliationEngine

# Set up Streamlit Page Configuration
st.set_page_config(
    page_title="Polars Financial Reconciliation Dashboard",
    page_icon="💸",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom Styling
st.markdown("""
    <style>
    .metric-card {
        background-color: #ffffff;
        border: 1px solid #e2e8f0;
        border-radius: 8px;
        padding: 15px 20px;
        box-shadow: 0 1px 3px rgba(0,0,0,0.05);
    }
    .custom-title {
        color: #0f172a;
        font-family: 'Inter', sans-serif;
        font-weight: 700;
    }
    .gap-card-header {
        color: #1e293b;
        font-weight: 600;
        margin-top: 15px;
        margin-bottom: 5px;
        padding-bottom: 5px;
        border-bottom: 2px solid #e2e8f0;
    }
    </style>
""", unsafe_allow_html=True)

# ----------------------------------------------------
# Sidebar Controls
# ----------------------------------------------------
st.sidebar.markdown("<h2 class='custom-title'>📥 Data Sources</h2>", unsafe_allow_html=True)
st.sidebar.write("Upload CSV files or click the button below to plant the 4 sandbox anomalies automatically.")

uploaded_internal = st.sidebar.file_uploader(
    "Internal Ledger CSV", 
    type=["csv"], 
    help="Upload the internal ledger with columns: tx_id, timestamp, amount, type"
)

uploaded_bank = st.sidebar.file_uploader(
    "Bank Settlements CSV", 
    type=["csv"], 
    help="Upload the bank statement with columns: settlement_id, tx_id, timestamp, amount_settled"
)

# Save uploads to local disk for seamless Polars loading
if uploaded_internal is not None:
    with open("internal_txs.csv", "wb") as f:
        f.write(uploaded_internal.getbuffer())
    st.sidebar.success("✓ Saved Internal Ledger!")

if uploaded_bank is not None:
    with open("bank_settlements.csv", "wb") as f:
        f.write(uploaded_bank.getbuffer())
    st.sidebar.success("✓ Saved Bank Settlements!")

st.sidebar.markdown("---")
st.sidebar.write("### 🧪 Sandbox Controls")

if st.sidebar.button("✨ Generate Sandbox Mock Data", use_container_width=True):
    save_mock_data(output_dir=".")
    st.sidebar.success("Mock Data Generated!")
    st.rerun()

# ----------------------------------------------------
# Main View & Verification
# ----------------------------------------------------
st.markdown("<h1 class='custom-title'>💸 Polars Payment Reconciliation Dashboard</h1>", unsafe_allow_html=True)
st.write("A high-performance payment audit workbench leveraging Polars to identify ledger imbalances, timing delays, duplicates, and compliance anomalies.")
st.markdown("---")

internal_exists = os.path.exists("internal_txs.csv")
bank_exists = os.path.exists("bank_settlements.csv")

if not internal_exists or not bank_exists:
    st.info("💡 **Welcome to the Sandbox!** Click **'Generate Sandbox Mock Data'** in the sidebar to initialize the 4 test gaps, or upload your own ledger files.")
    
    col1, col2 = st.columns(2)
    with col1:
        st.write("#### 📑 Expected Internal Schema")
        mock_int = pl.DataFrame({
            "tx_id": ["TX-1001", "TX-1002"],
            "timestamp": ["2026-05-10 09:15:00", "2026-05-11 14:30:00"],
            "amount": [49.99, 120.50],
            "type": ["payment", "payment"]
        })
        st.dataframe(mock_int.to_pandas(), use_container_width=True, hide_index=True)
        
    with col2:
        st.write("#### 🏦 Expected Bank Schema")
        mock_bnk = pl.DataFrame({
            "settlement_id": ["SET-2001", "SET-2002"],
            "tx_id": ["TX-1001", "TX-1002"],
            "timestamp": ["2026-05-11 02:00:00", "2026-05-12 04:30:00"],
            "amount_settled": [49.99, 120.50]
        })
        st.dataframe(mock_bnk.to_pandas(), use_container_width=True, hide_index=True)
        
    st.stop()

# ----------------------------------------------------
# Engine Run
# ----------------------------------------------------
try:
    internal_raw = pl.read_csv("internal_txs.csv")
    bank_raw = pl.read_csv("bank_settlements.csv")
    
    engine = PolarsReconciliationEngine(target_month=5, target_year=2026, precision_threshold=0.05)
    results = engine.reconcile(internal_raw, bank_raw)
    
    recon_int = results["reconciled_internal"]
    recon_bnk = results["reconciled_bank"]
    metrics = results["metrics"]
    
except Exception as e:
    st.error(f"Error loading or parsing DataFrames: {e}")
    st.stop()

# ----------------------------------------------------
# Top Tier: Metric Cards
# ----------------------------------------------------
m_col1, m_col2, m_col3, m_col4 = st.columns(4)

total_int = metrics["total_internal_volume"]
total_bnk = metrics["total_bank_volume"]
discrepancy = metrics["total_discrepancy"]
match_rate = metrics["match_rate"]

with m_col1:
    st.metric(
        label="Total Ledger Volume (Internal)",
        value=f"${total_int:,.2f}",
        help="Sum of internal May transactions (clean unique entries)"
    )

with m_col2:
    st.metric(
        label="Total Bank Settled Volume",
        value=f"${total_bnk:,.2f}",
        help="Sum of settlements cleared by bank in May"
    )

with m_col3:
    if discrepancy > 0:
        st.metric(
            label="Total Discrepancy Amount",
            value=f"${discrepancy:,.2f}",
            delta=f"${discrepancy:+.2f} Imbalance",
            delta_color="inverse"
        )
    else:
        st.metric(
            label="Total Discrepancy Amount",
            value="$0.00",
            delta="Perfect Balance",
            delta_color="normal"
        )

with m_col4:
    st.metric(
        label="Reconciliation Match Rate",
        value=f"{match_rate:.1f}%",
        delta=f"{100 - match_rate:.1f}% Unmatched" if match_rate < 100 else "Fully Reconciled",
        delta_color="inverse" if match_rate < 100 else "normal"
    )

st.write("#### Match Progress Indicator")
st.progress(match_rate / 100.0)
st.markdown("---")

# ----------------------------------------------------
# Dashboard Tabs
# ----------------------------------------------------
tab1, tab2 = st.tabs([
    "🔍 Executive Recon Gaps",
    "🗂️ Raw Ledger Inspection"
])

# ----------------------------------------------------
# Tab 1: Executive Recon Gaps
# ----------------------------------------------------
with tab1:
    st.write("### 🚨 Identified Ledger Discrepancies")
    st.write("These records have been flagged by the Polars Reconciliation Engine as audit exceptions requiring manual desk intervention.")

    # 1. Timing Gap (Gap A)
    st.markdown("<h4 class='gap-card-header'>⏳ 1. End-of-Month Timing Gap (Gap A)</h4>", unsafe_allow_html=True)
    st.write("""
        * **Description**: Transactions recorded internally in May that settled in the bank in June (crossing month-end boundaries).
        * **Auditing Treatment**: Treat as **In-Transit Settlements** or **Outstanding Deposits**. No book adjustment is needed, but we verify they clear the bank in the subsequent month.
    """)
    timing_int = recon_int.filter(pl.col("recon_status") == "TIMING_DIFFERENCE")
    timing_bnk = recon_bnk.filter(pl.col("recon_status") == "TIMING_DIFFERENCE")
    
    if len(timing_int) > 0 or len(timing_bnk) > 0:
        col_t1, col_t2 = st.columns(2)
        with col_t1:
            st.write("**Internal Records (Timing Difference)**")
            st.dataframe(timing_int.to_pandas(), use_container_width=True, hide_index=True)
        with col_t2:
            st.write("**Matching Bank Records (Settled Late in June)**")
            st.dataframe(timing_bnk.to_pandas(), use_container_width=True, hide_index=True)
    else:
        st.success("No timing differences detected.")

    # 2. Rounding Drift (Gap B)
    st.markdown("<h4 class='gap-card-header'>🪙 2. Floating-Point Rounding Drift (Gap B)</h4>", unsafe_allow_html=True)
    st.write("""
        * **Description**: Transactions that match on ID but have minor fractional currency drift in the bank statement.
        * **Auditing Treatment**: Allowed up to a configurable threshold (e.g. `$0.05`). Successfully categorized as **MATCHED**, and the variance is written to a rounding discrepancies buffer.
    """)
    rounding_drift = recon_int.filter((pl.col("recon_status") == "MATCHED") & (pl.col("rounding_variance") != 0))
    if len(rounding_drift) > 0:
        st.dataframe(
            rounding_drift.select(["tx_id", "timestamp", "amount", "recon_status", "rounding_variance"]).to_pandas(),
            use_container_width=True,
            hide_index=True
        )
    else:
        st.success("No rounding variances detected.")

    # 3. Internal Duplicate (Gap C)
    st.markdown("<h4 class='gap-card-header'>👯 3. Internal Duplicate Entries (Gap C)</h4>", unsafe_allow_html=True)
    st.write("""
        * **Description**: Repeated transaction entries sharing a duplicate ID internally, with only one single settlement recorded by the bank.
        * **Auditing Treatment**: The first occurrence is reconciled against the bank statement. Any subsequent duplicate occurrences are immediately isolated, categorized as **DUPLICATE**, and removed from matching to prevent double-counting book revenue.
    """)
    dups_int = recon_int.filter(pl.col("recon_status") == "DUPLICATE")
    if len(dups_int) > 0:
        st.dataframe(dups_int.to_pandas(), use_container_width=True, hide_index=True)
    else:
        st.success("No internal duplicates detected.")

    # 4. Orphaned Refund (Gap D)
    st.markdown("<h4 class='gap-card-header'>⚠️ 4. Orphaned Bank Refunds (Gap D)</h4>", unsafe_allow_html=True)
    st.write("""
        * **Description**: Negative clearing transactions (refunds/payouts) in the bank statement with transaction IDs that do not exist internally.
        * **Auditing Treatment**: Flagged as high-severity exceptions. Indicates direct payment-portal overrides, security bypasses, or synchronization outages. Require urgent desk inspection.
    """)
    orphans_bnk = recon_bnk.filter((pl.col("recon_status") == "UNMATCHED_EXTERNAL") & (pl.col("amount_settled") < 0))
    if len(orphans_bnk) > 0:
        st.dataframe(orphans_bnk.to_pandas(), use_container_width=True, hide_index=True)
    else:
        st.success("No orphaned bank refunds detected.")

# ----------------------------------------------------
# Tab 2: Raw Ledger Inspection
# ----------------------------------------------------
with tab2:
    st.write("### 🗂️ Raw Dataset Inspection")
    st.write("View the raw files generated inside your workspace side-by-side.")
    
    col_raw1, col_raw2 = st.columns(2)
    with col_raw1:
        st.markdown("#### 📑 Raw Internal Ledger (`internal_txs`)")
        st.write(f"Total Rows: **{len(internal_raw)}**")
        st.dataframe(internal_raw.to_pandas(), use_container_width=True, hide_index=True)
    with col_raw2:
        st.markdown("#### 🏦 Raw Bank Settlements (`bank_settlements`)")
        st.write(f"Total Rows: **{len(bank_raw)}**")
        st.dataframe(bank_raw.to_pandas(), use_container_width=True, hide_index=True)
