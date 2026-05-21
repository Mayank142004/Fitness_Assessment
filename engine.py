import polars as pl
from datetime import datetime

class PolarsReconciliationEngine:
    """
    A low-latency, memory-efficient payment reconciliation engine built on Polars.
    Assigns every record in internal and bank ledgers to a standard financial category.
    """
    def __init__(self, target_month: int = 5, target_year: int = 2026, precision_threshold: float = 0.05):
        self.target_month = target_month
        self.target_year = target_year
        self.precision_threshold = precision_threshold

    def preprocess_internal(self, df: pl.DataFrame) -> pl.DataFrame:
        """Standardizes internal ledger columns and datatypes."""
        return df.with_columns([
            pl.col("tx_id").cast(pl.String).str.strip_chars().str.to_uppercase(),
            pl.col("timestamp").cast(pl.Datetime),
            pl.col("amount").cast(pl.Float64),
            pl.col("type").cast(pl.String).str.strip_chars().str.to_lowercase()
        ])

    def preprocess_bank(self, df: pl.DataFrame) -> pl.DataFrame:
        """Standardizes bank settlement columns and datatypes."""
        return df.with_columns([
            pl.col("settlement_id").cast(pl.String).str.strip_chars().str.to_uppercase(),
            pl.col("tx_id").cast(pl.String).str.strip_chars().str.to_uppercase(),
            pl.col("timestamp").cast(pl.Datetime),
            pl.col("amount_settled").cast(pl.Float64)
        ])

    def reconcile(self, internal_raw: pl.DataFrame, bank_raw: pl.DataFrame) -> dict:
        """
        Executes the Polars-based multi-stage reconciliation pipeline.
        
        Returns a dict containing:
          - reconciled_internal: pl.DataFrame with 'recon_status' and 'rounding_variance'
          - reconciled_bank: pl.DataFrame with 'recon_status'
          - metrics: dict with audit summaries
        """
        # Preprocess both ledgers
        internal_df = self.preprocess_internal(internal_raw)
        bank_df = self.preprocess_bank(bank_raw)

        # 1. Identify Internal Duplicates (Gap C)
        # We rank occurrences of tx_id internally. Rank > 1 are duplicates.
        internal_ranked = internal_df.with_columns(
            pl.col("tx_id").cum_count().over("tx_id").alias("tx_occurrence")
        )
        
        # Split duplicates from clean candidates
        internal_dups = internal_ranked.filter(pl.col("tx_occurrence") > 1).with_columns([
            pl.lit("DUPLICATE").alias("recon_status"),
            pl.lit(0.0).alias("rounding_variance")
        ]).drop("tx_occurrence")
        
        internal_clean = internal_ranked.filter(pl.col("tx_occurrence") == 1).drop("tx_occurrence")

        # 2. Filter datasets to the target month for standard reconciliation matching
        # Timing differences will be matched relative to this target period.
        target_internal = internal_clean.filter(
            (pl.col("timestamp").dt.month() == self.target_month) &
            (pl.col("timestamp").dt.year() == self.target_year)
        )
        
        target_bank = bank_df.filter(
            (pl.col("timestamp").dt.month() == self.target_month) &
            (pl.col("timestamp").dt.year() == self.target_year)
        )
        
        non_target_bank = bank_df.filter(
            (pl.col("timestamp").dt.month() != self.target_month) |
            (pl.col("timestamp").dt.year() != self.target_year)
        )

        # Set of bank tx_ids for quick membership testing
        target_bank_tx_ids = set(target_bank["tx_id"].to_list())
        all_bank_tx_ids = set(bank_df["tx_id"].to_list())
        
        target_internal_tx_ids = set(target_internal["tx_id"].to_list())

        # 3. Classify Internal Transactions (Target Period)
        # We build the status lists for internal rows
        internal_statuses = []
        internal_variances = []

        for row in target_internal.iter_rows(named=True):
            tx_id = row["tx_id"]
            amt_int = row["amount"]
            
            # Check if settled in the target month
            if tx_id in target_bank_tx_ids:
                # Retrieve the matching bank record
                bank_row = target_bank.filter(pl.col("tx_id") == tx_id).row(0, named=True)
                amt_bnk = bank_row["amount_settled"]
                variance = amt_bnk - amt_int
                
                # Gap B: check precision threshold
                if abs(variance) <= self.precision_threshold:
                    internal_statuses.append("MATCHED")
                    internal_variances.append(round(variance, 6))
                else:
                    internal_statuses.append("UNMATCHED_INTERNAL")
                    internal_variances.append(0.0)
            
            # Gap A: Settled outside target month (late settlement)
            elif tx_id in all_bank_tx_ids:
                internal_statuses.append("TIMING_DIFFERENCE")
                internal_variances.append(0.0)
            
            # Completely unsettled
            else:
                internal_statuses.append("UNMATCHED_INTERNAL")
                internal_variances.append(0.0)

        # Build the final target internal dataframe
        target_internal_reconciled = target_internal.with_columns([
            pl.Series("recon_status", internal_statuses),
            pl.Series("rounding_variance", internal_variances)
        ])

        # Any internal transactions in internal_clean that are OUTSIDE target month get UNMATCHED_INTERNAL
        non_target_internal = internal_clean.filter(
            (pl.col("timestamp").dt.month() != self.target_month) |
            (pl.col("timestamp").dt.year() != self.target_year)
        ).with_columns([
            pl.lit("UNMATCHED_INTERNAL").alias("recon_status"),
            pl.lit(0.0).alias("rounding_variance")
        ])

        # Combine all internal records to return complete audit trail
        final_internal = pl.concat([target_internal_reconciled, non_target_internal, internal_dups])

        # 4. Classify Bank Settlements
        bank_statuses = []
        
        for row in bank_df.iter_rows(named=True):
            tx_id = row["tx_id"]
            amt_bnk = row["amount_settled"]
            ts_bnk = row["timestamp"]
            
            # Check if it has a matching unique internal record in target month
            if tx_id in target_internal_tx_ids:
                internal_row = target_internal.filter(pl.col("tx_id") == tx_id).row(0, named=True)
                amt_int = internal_row["amount"]
                variance = amt_bnk - amt_int
                
                # Matches or falls within rounding drift threshold
                if abs(variance) <= self.precision_threshold:
                    # Let's check if the settlement cleared inside target month
                    if ts_bnk.month == self.target_month and ts_bnk.year == self.target_year:
                        bank_statuses.append("MATCHED")
                    else:
                        bank_statuses.append("TIMING_DIFFERENCE")
                else:
                    bank_statuses.append("UNMATCHED_EXTERNAL")
            
            # If not matching target month internal, check if it matches a non-target month internal
            elif tx_id in set(internal_clean["tx_id"].to_list()):
                # It settled in target month, but internal recorded it in different month
                bank_statuses.append("TIMING_DIFFERENCE")
            
            # Unmatched External (Gap D - Orphaned Refund, or general unrecognized deposit)
            else:
                bank_statuses.append("UNMATCHED_EXTERNAL")

        final_bank = bank_df.with_columns(
            pl.Series("recon_status", bank_statuses)
        )

        # 5. Calculate Metrics
        total_internal_vol = float(target_internal["amount"].sum())
        total_bank_vol = float(target_bank["amount_settled"].sum())
        
        matched_vol = float(target_internal_reconciled.filter(pl.col("recon_status") == "MATCHED")["amount"].sum())
        match_rate = (matched_vol / total_internal_vol * 100) if total_internal_vol > 0 else 100.0

        metrics = {
            "total_internal_volume": round(total_internal_vol, 4),
            "total_bank_volume": round(total_bank_vol, 4),
            "total_discrepancy": round(abs(total_internal_vol - total_bank_vol), 4),
            "match_rate": round(match_rate, 2),
            "matched_volume": round(matched_vol, 4)
        }

        return {
            "reconciled_internal": final_internal,
            "reconciled_bank": final_bank,
            "metrics": metrics
        }
