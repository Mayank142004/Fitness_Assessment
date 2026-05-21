import os
import polars as pl
from datetime import datetime

def generate_mock_ledgers():
    """
    Generates mock internal and bank datasets with realistic transactions
    using Polars, and plants the 4 specific reconciliation anomalies.
    """
    # ----------------------------------------------------
    # 1. Standard / Reconciled Transactions (Baseline)
    # ----------------------------------------------------
    standard_txs = [
        {"tx_id": "TX-1001", "timestamp": "2026-05-10 09:15:00", "amount": 49.99, "type": "payment"},
        {"tx_id": "TX-1002", "timestamp": "2026-05-11 14:30:00", "amount": 120.50, "type": "payment"},
        {"tx_id": "TX-1003", "timestamp": "2026-05-12 11:05:00", "amount": 15.00, "type": "payment"},
        {"tx_id": "TX-1004", "timestamp": "2026-05-14 16:45:00", "amount": -15.00, "type": "refund"},
        {"tx_id": "TX-1005", "timestamp": "2026-05-18 10:20:00", "amount": 300.00, "type": "payment"},
        {"tx_id": "TX-1006", "timestamp": "2026-05-22 13:12:00", "amount": 89.90, "type": "payment"},
    ]
    
    standard_settlements = [
        {"settlement_id": "SET-2001", "tx_id": "TX-1001", "timestamp": "2026-05-11 02:00:00", "amount_settled": 49.99},
        {"settlement_id": "SET-2002", "tx_id": "TX-1002", "timestamp": "2026-05-12 04:30:00", "amount_settled": 120.50},
        {"settlement_id": "SET-2003", "tx_id": "TX-1003", "timestamp": "2026-05-13 01:15:00", "amount_settled": 15.00},
        {"settlement_id": "SET-2004", "tx_id": "TX-1004", "timestamp": "2026-05-15 03:00:00", "amount_settled": -15.00},
        {"settlement_id": "SET-2005", "tx_id": "TX-1005", "timestamp": "2026-05-19 02:22:00", "amount_settled": 300.00},
        {"settlement_id": "SET-2006", "tx_id": "TX-1006", "timestamp": "2026-05-23 05:40:00", "amount_settled": 89.90},
    ]

    # ----------------------------------------------------
    # 2. Plant Gap A: Timing Gap (May 30th -> June 1st)
    # ----------------------------------------------------
    # Internal transaction in May, bank settlement in June.
    gap_a_internal = {
        "tx_id": "TX-GAP-A",
        "timestamp": "2026-05-30 23:45:00",
        "amount": 150.00,
        "type": "payment"
    }
    gap_a_bank = {
        "settlement_id": "SET-GAP-A",
        "tx_id": "TX-GAP-A",
        "timestamp": "2026-06-01 08:30:00",
        "amount_settled": 150.00
    }

    # ----------------------------------------------------
    # 3. Plant Gap B: Rounding Drift (matches ID but drifts fractionally)
    # ----------------------------------------------------
    # Drifts fractionally by $0.004 in bank statement (within $0.05 threshold)
    gap_b_internal = {
        "tx_id": "TX-GAP-B",
        "timestamp": "2026-05-15 12:00:00",
        "amount": 100.00,
        "type": "payment"
    }
    gap_b_bank = {
        "settlement_id": "SET-GAP-B",
        "tx_id": "TX-GAP-B",
        "timestamp": "2026-05-16 02:00:00",
        "amount_settled": 100.004
    }

    # ----------------------------------------------------
    # 4. Plant Gap C: Internal Duplicate (appears twice internally)
    # ----------------------------------------------------
    # Same tx_id appears twice internally, bank only settles it once.
    gap_c_internal_1 = {
        "tx_id": "TX-GAP-C",
        "timestamp": "2026-05-25 15:30:00",
        "amount": 250.00,
        "type": "payment"
    }
    gap_c_internal_2 = {
        "tx_id": "TX-GAP-C",  # Duplicate entry internally
        "timestamp": "2026-05-25 15:32:00",
        "amount": 250.00,
        "type": "payment"
    }
    gap_c_bank = {
        "settlement_id": "SET-GAP-C",
        "tx_id": "TX-GAP-C",
        "timestamp": "2026-05-26 03:00:00",
        "amount_settled": 250.00
    }

    # ----------------------------------------------------
    # 5. Plant Gap D: Orphaned Refund in bank
    # ----------------------------------------------------
    # Bank record with a negative amount whose transaction ID does not exist internally.
    gap_d_bank = {
        "settlement_id": "SET-GAP-D",
        "tx_id": "TX-GAP-D-ORPHAN",
        "timestamp": "2026-05-28 14:22:00",
        "amount_settled": -75.00
    }

    # ----------------------------------------------------
    # Combine & Build Polars DataFrames
    # ----------------------------------------------------
    internal_list = standard_txs + [gap_a_internal, gap_b_internal, gap_c_internal_1, gap_c_internal_2]
    bank_list = standard_settlements + [gap_a_bank, gap_b_bank, gap_c_bank, gap_d_bank]

    internal_df = pl.DataFrame(internal_list).with_columns([
        pl.col("timestamp").str.to_datetime(),
        pl.col("amount").cast(pl.Float64)
    ])
    
    bank_df = pl.DataFrame(bank_list).with_columns([
        pl.col("timestamp").str.to_datetime(),
        pl.col("amount_settled").cast(pl.Float64)
    ])

    return internal_df, bank_df

def save_mock_data(output_dir="."):
    """Generates mock data and saves them as CSV files."""
    internal_df, bank_df = generate_mock_ledgers()
    
    os.makedirs(output_dir, exist_ok=True)
    
    internal_path = os.path.join(output_dir, "internal_txs.csv")
    bank_path = os.path.join(output_dir, "bank_settlements.csv")
    
    internal_df.write_csv(internal_path)
    bank_df.write_csv(bank_path)
    
    print(f"Generated mock data at:")
    print(f"  - Internal: {internal_path} ({len(internal_df)} rows)")
    print(f"  - Bank: {bank_path} ({len(bank_df)} rows)")

if __name__ == "__main__":
    save_mock_data()
