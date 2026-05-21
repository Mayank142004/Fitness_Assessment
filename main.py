import os
import sys
from generate_data import save_mock_data
from reconcile import ReconciliationEngine, verify_assertions, print_text_summary

def run_pipeline():
    """
    Main orchestrator that:
    1. Generates the mock datasets with planted gaps.
    2. Executes the payment reconciliation tool.
    3. Runs assertion checks to verify all 4 specific gaps are caught.
    """
    print("=" * 60)
    print(" STARTING PAYMENT RECONCILIATION PIPELINE RUN ")
    print("=" * 60)
    
    # Step 1: Generate Mock Data
    print("\n[Step 1] Generating mock datasets...")
    save_mock_data(output_dir=".")
    
    # Step 2: Run Reconciliation
    print("\n[Step 2] Executing reconciliation engine on generated ledgers...")
    internal_csv = "internal_txs.csv"
    bank_csv = "bank_settlements.csv"
    
    engine = ReconciliationEngine(internal_path=internal_csv, bank_path=bank_csv)
    report = engine.reconcile()
    
    # Step 3: Print Text Report Summary
    print_text_summary(report)
    
    # Step 4: Run Built-In Assertion Verifications
    print("[Step 3] Running Gap Verification Assertions...")
    verify_assertions(report)
    
    print("=" * 60)
    print(" PIPELINE EXECUTION COMPLETED SUCCESSFULLY! ")
    print("=" * 60)

if __name__ == "__main__":
    run_pipeline()
