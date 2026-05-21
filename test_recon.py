import pytest
import polars as pl
from generate_data import generate_mock_ledgers
from engine import PolarsReconciliationEngine

@pytest.fixture
def recon_results():
    """Generates mock ledgers and runs the PolarsReconciliationEngine."""
    internal_df, bank_df = generate_mock_ledgers()
    engine = PolarsReconciliationEngine(target_month=5, target_year=2026, precision_threshold=0.05)
    return engine.reconcile(internal_df, bank_df)

def test_standard_records_matched(recon_results):
    """Asserts that baseline standard transactions reconcile perfectly."""
    internal = recon_results["reconciled_internal"]
    bank = recon_results["reconciled_bank"]
    
    # TX-1001 is a standard clean transaction and should be MATCHED
    tx_1001_int = internal.filter(pl.col("tx_id") == "TX-1001")
    tx_1001_bnk = bank.filter(pl.col("tx_id") == "TX-1001")
    
    assert tx_1001_int.row(0, named=True)["recon_status"] == "MATCHED"
    assert tx_1001_bnk.row(0, named=True)["recon_status"] == "MATCHED"
    assert tx_1001_int.row(0, named=True)["rounding_variance"] == 0.0

def test_timing_gap_caught(recon_results):
    """Asserts that Gap A (Timing Gap) is correctly classified as TIMING_DIFFERENCE."""
    internal = recon_results["reconciled_internal"]
    bank = recon_results["reconciled_bank"]
    
    # TX-GAP-A was created in May but settled in June
    tx_a_int = internal.filter(pl.col("tx_id") == "TX-GAP-A")
    tx_a_bnk = bank.filter(pl.col("tx_id") == "TX-GAP-A")
    
    assert tx_a_int.row(0, named=True)["recon_status"] == "TIMING_DIFFERENCE"
    assert tx_a_bnk.row(0, named=True)["recon_status"] == "TIMING_DIFFERENCE"

def test_rounding_drift_matched(recon_results):
    """Asserts that Gap B (Rounding Drift) is MATCHED and the variance is computed."""
    internal = recon_results["reconciled_internal"]
    bank = recon_results["reconciled_bank"]
    
    # TX-GAP-B has internal=100.00 and bank=100.004
    tx_b_int = internal.filter(pl.col("tx_id") == "TX-GAP-B")
    tx_b_bnk = bank.filter(pl.col("tx_id") == "TX-GAP-B")
    
    assert tx_b_int.row(0, named=True)["recon_status"] == "MATCHED"
    assert tx_b_bnk.row(0, named=True)["recon_status"] == "MATCHED"
    
    # Drift variance should be exactly bank - internal = 0.004
    variance = tx_b_int.row(0, named=True)["rounding_variance"]
    assert abs(variance - 0.004) < 1e-6

def test_internal_duplicate_flagged(recon_results):
    """Asserts that Gap C (Internal Duplicate) flags the second entry as DUPLICATE."""
    internal = recon_results["reconciled_internal"]
    bank = recon_results["reconciled_bank"]
    
    # TX-GAP-C appeared twice internally. 
    tx_c_int = internal.filter(pl.col("tx_id") == "TX-GAP-C")
    assert len(tx_c_int) == 2
    
    # One should be MATCHED, and the other DUPLICATE
    statuses = tx_c_int["recon_status"].to_list()
    assert "MATCHED" in statuses
    assert "DUPLICATE" in statuses
    
    # The bank settlement should be MATCHED
    tx_c_bnk = bank.filter(pl.col("tx_id") == "TX-GAP-C")
    assert tx_c_bnk.row(0, named=True)["recon_status"] == "MATCHED"

def test_orphaned_refund_caught(recon_results):
    """Asserts that Gap D (Orphaned Bank Refund) is classified as UNMATCHED_EXTERNAL."""
    bank = recon_results["reconciled_bank"]
    
    # TX-GAP-D-ORPHAN has no internal record and a negative amount
    tx_d_bnk = bank.filter(pl.col("tx_id") == "TX-GAP-D-ORPHAN")
    
    assert len(tx_d_bnk) == 1
    row_data = tx_d_bnk.row(0, named=True)
    assert row_data["recon_status"] == "UNMATCHED_EXTERNAL"
    assert row_data["amount_settled"] == -75.00
