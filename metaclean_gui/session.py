"""In-memory session statistics.

Nothing in this module is persisted or sent anywhere.  The dashboard shows only
events that occurred in the current application session.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Dict, List, Optional

from PySide6.QtCore import QObject, Signal

from modules.batch_processor import BatchSummary
from modules.metadata_remover import RemovalResult
from modules.metadata_scanner import ScanResult
from modules.metadata_verifier import VerificationOutcome, VerificationReport
from modules.privacy_analyzer import RiskLevel

from metaclean_gui.util import basename


@dataclass
class RecentOperation:
    time: str
    action: str
    target: str
    detail: str
    level: str  # neutral | success | warning | danger


class SessionStore(QObject):
    changed = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._scanned: set[str] = set()
        self._cleaned: set[str] = set()
        self._verified_clean: set[str] = set()
        self._attention: set[str] = set()
        self._sensitive_by_file: Dict[str, int] = {}
        self._recent: List[RecentOperation] = []

    # ------------------------------------------------------------------
    def reset(self) -> None:
        self._scanned.clear()
        self._cleaned.clear()
        self._verified_clean.clear()
        self._attention.clear()
        self._sensitive_by_file.clear()
        self._recent.clear()
        self.changed.emit()

    @property
    def files_scanned(self) -> int:
        return len(self._scanned)

    @property
    def files_cleaned(self) -> int:
        return len(self._cleaned)

    @property
    def files_verified_clean(self) -> int:
        return len(self._verified_clean)

    @property
    def files_requiring_attention(self) -> int:
        return len(self._attention)

    @property
    def sensitive_findings(self) -> int:
        """Sum of the backend's sensitive-field count for each scanned image.

        A rescan replaces that image's previous count, so the dashboard does
        not inflate totals when the same file is inspected repeatedly.
        """
        return sum(self._sensitive_by_file.values())

    @property
    def recent(self) -> List[RecentOperation]:
        return list(self._recent)

    def _now(self) -> str:
        return datetime.now().strftime("%H:%M")

    def _add_recent(self, action: str, target: str, detail: str, level: str) -> None:
        self._recent.insert(0, RecentOperation(self._now(), action, target, detail, level))
        del self._recent[8:]
        self.changed.emit()

    @staticmethod
    def _key(path) -> str:
        return str(path)

    @staticmethod
    def _risk_priority(level: str) -> int:
        try:
            return RiskLevel((level or "").upper()).priority
        except ValueError:
            return 0

    # ------------------------------------------------------------------
    def record_scan(self, scan: ScanResult) -> None:
        key = self._key(scan.file_path)
        self._scanned.add(key)
        if not scan.validation.is_valid:
            self._attention.add(key)
            self._sensitive_by_file[key] = 0
            self._add_recent(
                "Scan",
                basename(scan.file_path),
                "Invalid image — inspection failed",
                "danger",
            )
            return

        report = scan.privacy_report
        self._sensitive_by_file[key] = report.sensitive_count if report else 0
        level = report.overall_risk.value if report else "UNKNOWN"
        score = report.risk_score if report else 0
        if report and report.overall_risk.priority >= RiskLevel.HIGH.priority:
            self._attention.add(key)
        self._add_recent(
            "Scan",
            basename(scan.file_path),
            f"{level.title()} risk · {score}/100",
            "warning" if self._risk_priority(level) >= RiskLevel.HIGH.priority else "neutral",
        )

    def record_clean(self, removal: RemovalResult, verification: VerificationReport | None) -> None:
        input_key = self._key(removal.input_path)
        output_key = self._key(removal.output_path)
        self._scanned.add(input_key)
        if removal.success:
            self._cleaned.add(input_key)
            # The source job is complete; attention now follows the output artifact.
            self._attention.discard(input_key)
        else:
            self._attention.add(input_key)

        if verification is not None:
            outcome = verification.outcome
            if outcome == VerificationOutcome.VERIFIED_CLEAN:
                self._attention.discard(input_key)
                self._attention.discard(output_key)
                self._verified_clean.add(output_key)
                self._verified_clean.discard(input_key)
                level = "success"
                detail = "VERIFIED CLEAN"
            else:
                self._verified_clean.discard(output_key)
                self._verified_clean.discard(input_key)
                self._attention.add(output_key)
                level = "warning" if outcome == VerificationOutcome.PARTIALLY_CLEANED else "danger"
                detail = outcome.value
        else:
            level = "danger" if not removal.success else "warning"
            detail = "Clean failed" if not removal.success else "Cleaned; not verified"

        self._add_recent("Clean", basename(removal.input_path), detail, level)

    def record_verification(self, verification: VerificationReport) -> None:
        key = self._key(verification.target_image)
        outcome = verification.outcome
        if outcome == VerificationOutcome.VERIFIED_CLEAN:
            self._verified_clean.add(key)
            self._attention.discard(key)
            level = "success"
        else:
            self._verified_clean.discard(key)
            self._attention.add(key)
            level = "warning" if outcome == VerificationOutcome.PARTIALLY_CLEANED else "danger"
        self._add_recent(
            "Verify",
            basename(verification.target_image),
            outcome.value,
            level,
        )

    def record_batch(self, summary: BatchSummary, action: str = "Batch") -> None:
        for result in summary.file_results:
            input_key = self._key(result.input_path)
            output_key = self._key(result.output_path) if result.output_path else input_key
            if result.skipped:
                continue
            self._scanned.add(input_key)
            self._sensitive_by_file[input_key] = int(getattr(result, "sensitive_count", 0) or 0)
            if result.success and action == "Batch clean":
                self._cleaned.add(input_key)
                self._attention.discard(input_key)
            if result.error_message:
                self._attention.add(output_key if result.output_path else input_key)
                continue
            if result.privacy_risk and self._risk_priority(result.privacy_risk) >= RiskLevel.HIGH.priority:
                if action != "Batch clean":
                    self._attention.add(input_key)
            if result.verification_outcome == VerificationOutcome.VERIFIED_CLEAN.value:
                self._verified_clean.add(output_key)
                self._verified_clean.discard(input_key)
                self._attention.discard(input_key)
                self._attention.discard(output_key)
            elif result.verification_outcome in (
                VerificationOutcome.PARTIALLY_CLEANED.value,
                VerificationOutcome.SENSITIVE_DATA_REMAINS.value,
                VerificationOutcome.VERIFICATION_FAILED.value,
            ):
                self._verified_clean.discard(output_key)
                self._attention.add(output_key)

        detail = (
            f"{summary.success_count} succeeded · {summary.failure_count} failed"
            if not summary.scan_only
            else f"{summary.success_count} scanned"
        )
        level = "success" if summary.failure_count == 0 else "warning"
        self._add_recent(action, f"{summary.total_found} image(s)", detail, level)

    def record_report(self, report_format: str) -> None:
        self._add_recent(
            "Report",
            f"{report_format.upper()} export",
            "Report generated",
            "neutral",
        )

    def note(self, action: str, target: str, detail: str, level: str = "neutral") -> None:
        self._add_recent(action, target, detail, level)

    def snapshot(self) -> Dict[str, int]:
        return {
            "scanned": self.files_scanned,
            "cleaned": self.files_cleaned,
            "verified_clean": self.files_verified_clean,
            "attention": self.files_requiring_attention,
            "sensitive_findings": self.sensitive_findings,
        }
