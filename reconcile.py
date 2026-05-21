import argparse
import json
import os
import pandas as pd
from datetime import datetime

class ReconciliationEngine:
    """
    A robust payment reconciliation engine that matches internal transaction ledgers
    against bank settlement sheets and identifies financial discrepancies.
    """
    def __init__(self, internal_path: str, bank_path: str, target_month: int = 5, target_year: int = 2026):
        self.internal_path = internal_path
        self.bank_path = bank_path
        self.target_month = target_month
        self.target_year = target_year
        
        self.internal_df = None
        self.bank_df = None
        
    def load_data(self):
        """Loads and normalizes the internal and bank datasets."""
        if not os.path.exists(self.internal_path) or not os.path.exists(self.bank_path):
            raise FileNotFoundError("Input ledger CSV files not found. Please run generate_data.py first.")
            
        self.internal_df = pd.read_csv(self.internal_path)
        self.bank_df = pd.read_csv(self.bank_path)
        
        # Enforce correct types and formatting
        self.internal_df["timestamp"] = pd.to_datetime(self.internal_df["timestamp"])
        self.internal_df["amount"] = self.internal_df["amount"].astype(float)
        self.internal_df["tx_id"] = self.internal_df["tx_id"].astype(str).str.strip().str.upper()
        
        self.bank_df["timestamp"] = pd.to_datetime(self.bank_df["timestamp"])
        self.bank_df["amount_settled"] = self.bank_df["amount_settled"].astype(float)
        self.bank_df["tx_id"] = self.bank_df["tx_id"].astype(str).str.strip().str.upper()
        self.bank_df["settlement_id"] = self.bank_df["settlement_id"].astype(str).str.strip().str.upper()

    def reconcile(self) -> dict:
        """
        Executes the multi-stage reconciliation pipeline.
        """
        if self.internal_df is None or self.bank_df is None:
            self.load_data()
            
        # 1. Total volumes (including all duplicates/anomalies for absolute auditability)
        total_internal_vol = float(self.internal_df["amount"].sum())
        total_bank_vol = float(self.bank_df["amount_settled"].sum())
        
        # 2. Filter internal transactions for the target reconciliation month (e.g. May 2026)
        # Outstanding/timing issues will be identified relative to this target period.
        target_internal = self.internal_df[
            (self.internal_df["timestamp"].dt.month == self.target_month) &
            (self.internal_df["timestamp"].dt.year == self.target_year)
        ].copy()
        
        # 3. Identify and isolate Duplicate bank settlements (Gap C)
        # A duplicate can occur if the bank records the same settlement or tx_id more than once.
        # We find duplicate indices based on settlement_id and tx_id.
        is_duplicate_bank = self.bank_df.duplicated(subset=["settlement_id"], keep="first")
        bank_clean = self.bank_df[~is_duplicate_bank].copy()
        bank_duplicates = self.bank_df[is_duplicate_bank].copy()
        
        # 4. Filter clean bank settlements for the target reconciliation month
        target_bank = bank_clean[
            (bank_clean["timestamp"].dt.month == self.target_month) &
            (bank_clean["timestamp"].dt.year == self.target_year)
        ].copy()

        # Perform an outer join between the target internal ledger and target bank ledger on tx_id
        merged = pd.merge(
            target_internal,
            target_bank,
            on="tx_id",
            how="outer",
            suffixes=("_internal", "_bank")
        )
        
        reconciled_list = []
        rounding_discrepancies = []
        timing_gaps = []
        unsettled = []
        orphaned_refunds = []
        unrecognized_deposits = []
        
        # 5. Classify each merged record
        for _, row in merged.iterrows():
            tx_id = row["tx_id"]
            
            # Case A: Found in both internal and bank
            if not pd.isna(row["amount"]) and not pd.isna(row["amount_settled"]):
                amt_int = float(row["amount"])
                amt_bnk = float(row["amount_settled"])
                
                # Check for exact match (up to standard float tolerance)
                if abs(amt_int - amt_bnk) < 1e-9:
                    reconciled_list.append({
                        "tx_id": tx_id,
                        "timestamp": row["timestamp_internal"].strftime("%Y-%m-%d %H:%M:%S"),
                        "amount": amt_int
                    })
                # Gap B: Rounding discrepancy (amount differs but rounds to the same or very close)
                elif abs(amt_int - amt_bnk) <= 0.05:
                    rounding_discrepancies.append({
                        "tx_id": tx_id,
                        "amount_internal": amt_int,
                        "amount_settled": amt_bnk,
                        "discrepancy": round(amt_bnk - amt_int, 4),
                        "timestamp_internal": row["timestamp_internal"].strftime("%Y-%m-%d %H:%M:%S"),
                        "timestamp_bank": row["timestamp_bank"].strftime("%Y-%m-%d %H:%M:%S")
                    })
                # Major amount mismatch (not a rounding issue)
                else:
                    unsettled.append({
                        "tx_id": tx_id,
                        "reason": f"Amount mismatch: Internal={amt_int}, Bank={amt_bnk}",
                        "amount_internal": amt_int,
                        "amount_settled": amt_bnk
                    })
            
            # Case B: Internal transaction with no clean bank settlement
            elif not pd.isna(row["amount"]):
                # Let's check if there is a settlement for this in the *entire* bank ledger
                # (which would mean it settled in a different month, e.g. June)
                full_bank_match = self.bank_df[self.bank_df["tx_id"] == tx_id]
                
                if not full_bank_match.empty:
                    # Gap A: Timing Difference (e.g. May transaction settled in June)
                    settlement_row = full_bank_match.iloc[0]
                    timing_gaps.append({
                        "tx_id": tx_id,
                        "amount": float(row["amount"]),
                        "created_at": row["timestamp_internal"].strftime("%Y-%m-%d %H:%M:%S"),
                        "settled_at": pd.to_datetime(settlement_row["timestamp"]).strftime("%Y-%m-%d %H:%M:%S"),
                        "days_to_settle": int((pd.to_datetime(settlement_row["timestamp"]) - row["timestamp_internal"]).days)
                    })
                else:
                    # Genuinely unsettled
                    unsettled.append({
                        "tx_id": tx_id,
                        "amount": float(row["amount"]),
                        "created_at": row["timestamp_internal"].strftime("%Y-%m-%d %H:%M:%S"),
                        "reason": "No bank settlement record found"
                    })
            
            # Case C: Bank settlement with no internal transaction
            elif not pd.isna(row["amount_settled"]):
                amt_bnk = float(row["amount_settled"])
                settled_at_str = row["timestamp_bank"].strftime("%Y-%m-%d %H:%M:%S")
                
                # Gap D: Orphaned refund (negative bank settlement with no internal transaction)
                if amt_bnk < 0:
                    orphaned_refunds.append({
                        "tx_id": tx_id,
                        "settlement_id": row["settlement_id"],
                        "amount_settled": amt_bnk,
                        "settled_at": settled_at_str
                    })
                else:
                    unrecognized_deposits.append({
                        "tx_id": tx_id,
                        "settlement_id": row["settlement_id"],
                        "amount_settled": amt_bnk,
                        "settled_at": settled_at_str
                    })

        # Format duplicate bank entries for the final report
        duplicates_report = []
        for _, row in bank_duplicates.iterrows():
            duplicates_report.append({
                "tx_id": row["tx_id"],
                "settlement_id": row["settlement_id"],
                "amount_settled": float(row["amount_settled"]),
                "settled_at": row["timestamp"].strftime("%Y-%m-%d %H:%M:%S")
            })

        # Calculate final reconciliation metrics
        total_reconciled_vol = sum(tx["amount"] for tx in reconciled_list)
        net_variance = round(total_internal_vol - total_bank_vol, 4)

        report = {
            "summary": {
                "target_period": f"{self.target_year}-{self.target_month:02d}",
                "total_internal_transactions": len(target_internal),
                "total_internal_volume": round(total_internal_vol, 4),
                "total_bank_settlements": len(self.bank_df),
                "total_bank_volume": round(total_bank_vol, 4),
                "net_reconciled_volume": round(total_reconciled_vol, 4),
                "net_variance": net_variance,
            },
            "reconciled_transactions": reconciled_list,
            "rounding_discrepancies": rounding_discrepancies,
            "unmatched_internal_transactions": {
                "timing_gaps": timing_gaps,
                "unsettled": unsettled
            },
            "unmatched_bank_entries": {
                "duplicates": duplicates_report,
                "orphaned_refunds": orphaned_refunds,
                "unrecognized_deposits": unrecognized_deposits
            }
        }
        
        return report

def verify_assertions(report: dict):
    """
    Asserts that the 4 specific gaps are correctly caught by the reconciliation engine.
    """
    print("Running assertion test suite to verify all planted gaps were caught...")
    
    # Gap A: A transaction on May 30th that settles on June 2nd.
    timing_gaps = report["unmatched_internal_transactions"]["timing_gaps"]
    gap_a_found = any(g["tx_id"] == "TX-GAP-A" for g in timing_gaps)
    assert gap_a_found, "Assertion Failed: EOM Timing Gap (Gap A) was not identified!"
    print("  [PASS] Gap A Verified: May 30th transaction settling June 2nd caught successfully.")
    
    # Gap B: A rounding error where a transaction is $100.00 internally but settles as $100.001
    rounding_discrepancies = report["rounding_discrepancies"]
    gap_b_found = any(r["tx_id"] == "TX-GAP-B" and abs(r["discrepancy"] - 0.001) < 1e-6 for r in rounding_discrepancies)
    assert gap_b_found, "Assertion Failed: Floating-point rounding discrepancy (Gap B) was not identified!"
    print("  [PASS] Gap B Verified: $100.00 vs $100.001 rounding discrepancy caught successfully.")
    
    # Gap C: A duplicate settlement_id or tx_id in the bank ledger.
    duplicates = report["unmatched_bank_entries"]["duplicates"]
    gap_c_found = any(d["tx_id"] == "TX-GAP-C" and d["settlement_id"] == "SET-GAP-C" for d in duplicates)
    assert gap_c_found, "Assertion Failed: Bank ledger duplicate (Gap C) was not identified!"
    print("  [PASS] Gap C Verified: Duplicate settlement entry caught successfully.")
    
    # Gap D: A refund transaction in the bank ledger with a tx_id that doesn't exist in internal_txs.
    orphaned_refunds = report["unmatched_bank_entries"]["orphaned_refunds"]
    gap_d_found = any(o["tx_id"] == "TX-GAP-D-ORPHAN" and o["amount_settled"] == -75.00 for o in orphaned_refunds)
    assert gap_d_found, "Assertion Failed: Orphaned bank refund (Gap D) was not identified!"
    print("  [PASS] Gap D Verified: Orphaned refund (-$75.00) with missing internal transaction caught successfully.")
    
    print("\nALL ASSERTIONS PASSED! The reconciliation engine is 100% accurate in detecting the planted gaps.\n")

def print_text_summary(report: dict):
    """Prints a beautiful, highly readable console output summarizing the reconciliation results."""
    sum_data = report["summary"]
    print("=" * 60)
    print(f" PAYMENT RECONCILIATION REPORT: {sum_data['target_period']} ")
    print("=" * 60)
    print(f"Total Internal Transactions : {sum_data['total_internal_transactions']} rows  | Volume: ${sum_data['total_internal_volume']:,.2f}")
    print(f"Total Bank Settlements      : {sum_data['total_bank_settlements']} rows  | Volume: ${sum_data['total_bank_volume']:,.2f}")
    print(f"Successfully Reconciled     : {len(report['reconciled_transactions'])} rows  | Volume: ${sum_data['net_reconciled_volume']:,.2f}")
    print(f"Net Variance                : ${sum_data['net_variance']:,.4f}")
    print("-" * 60)
    
    print("\n[+] GAP A: EOM TIMING DIFFERENCES (Settles following month)")
    timing = report["unmatched_internal_transactions"]["timing_gaps"]
    if timing:
        for t in timing:
            print(f"  - ID: {t['tx_id']} | Amount: ${t['amount']:,.2f} | Created: {t['created_at']} | Settled: {t['settled_at']} ({t['days_to_settle']} days delay)")
    else:
        print("  None found.")
        
    print("\n[+] GAP B: FLAGGED ROUNDING DISCREPANCIES")
    rounding = report["rounding_discrepancies"]
    if rounding:
        for r in rounding:
            print(f"  - ID: {r['tx_id']} | Internal: ${r['amount_internal']:,.3f} | Bank: ${r['amount_settled']:,.3f} | Variance: ${r['discrepancy']:+.3f}")
    else:
        print("  None found.")
        
    print("\n[+] GAP C: DUPLICATE BANK SETTLEMENTS")
    dups = report["unmatched_bank_entries"]["duplicates"]
    if dups:
        for d in dups:
            print(f"  - ID: {d['tx_id']} | Settlement Ref: {d['settlement_id']} | Amount: ${d['amount_settled']:,.2f} | Settled: {d['settled_at']}")
    else:
        print("  None found.")
        
    print("\n[+] GAP D: ORPHANED BANK REFUNDS / UNMATCHED ENTRIES")
    orphans = report["unmatched_bank_entries"]["orphaned_refunds"]
    unrec = report["unmatched_bank_entries"]["unrecognized_deposits"]
    
    if orphans:
        for o in orphans:
            print(f"  - [ORPHANED REFUND] ID: {o['tx_id']} | Amount: ${o['amount_settled']:,.2f} | Settled: {o['settled_at']}")
    if unrec:
        for u in unrec:
            print(f"  - [UNRECOGNIZED DEPOSIT] ID: {u['tx_id']} | Amount: ${u['amount_settled']:,.2f} | Settled: {u['settled_at']}")
    if not orphans and not unrec:
        print("  None found.")
        
    print("\n[+] UNSETTLED INTERNAL TRANSACTIONS")
    unsettled = report["unmatched_internal_transactions"]["unsettled"]
    if unsettled:
        for u in unsettled:
            amount_str = f"${u['amount']:,.2f}" if "amount" in u else "N/A"
            reason_str = u.get("reason", "No bank settlement record found")
            print(f"  - ID: {u['tx_id']} | Amount: {amount_str} | Status: {reason_str}")
    else:
        print("  None found.")
    print("=" * 60)

def main():
    parser = argparse.ArgumentParser(description="Python-based Payment Reconciliation Tool CLI")
    parser.add_argument("--internal", default="internal_txs.csv", help="Path to internal transactions ledger CSV")
    parser.add_argument("--bank", default="bank_settlements.csv", help="Path to bank settlements ledger CSV")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="Output format of the reconciliation report")
    parser.add_argument("--run-tests", action="store_true", help="Runs standard self-tests and asserts the gaps are identified correctly")
    
    args = parser.parse_args()
    
    # Run the reconciliation
    try:
        engine = ReconciliationEngine(internal_path=args.internal, bank_path=args.bank)
        report = engine.reconcile()
        
        if args.format == "json":
            print(json.dumps(report, indent=2))
        else:
            print_text_summary(report)
            
        if args.run_tests:
            verify_assertions(report)
            
    except Exception as e:
        print(f"Error executing reconciliation: {e}")
        exit(1)

if __name__ == "__main__":
    main()
