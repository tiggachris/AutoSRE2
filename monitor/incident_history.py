"""Structured JSON Incident History Logging for AutoSRE.

Records incident history (failures, recoveries, resource threshold warnings)
in a persistent JSON log file to serve as historical input for the future
Diagnosis Agent.
"""
import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class IncidentRecord:
    """Represents a structured incident record for JSON persistence."""
    timestamp: str
    affected_service: str
    event_type: str
    severity: str
    description: str
    details: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert record to dictionary, omitting details if empty."""
        data = {
            "timestamp": self.timestamp,
            "affected_service": self.affected_service,
            "event_type": self.event_type,
            "severity": self.severity,
            "description": self.description,
        }
        if self.details:
            data["details"] = self.details
        return data


class IncidentHistory:
    """Manages appending and loading structured JSON incident records."""

    def __init__(self, history_file: str = "logs/incident_history.json"):
        self.history_file = history_file
        self.records: List[Dict[str, Any]] = []
        self._ensure_file_dir()
        self._load_existing()

    def _ensure_file_dir(self) -> None:
        """Create parent directory if necessary."""
        file_dir = os.path.dirname(self.history_file)
        if file_dir and not os.path.exists(file_dir):
            os.makedirs(file_dir, exist_ok=True)

    def _load_existing(self) -> None:
        """Load existing history records from the JSON file if it exists."""
        if os.path.exists(self.history_file):
            try:
                with open(self.history_file, "r", encoding="utf-8") as f:
                    content = f.read().strip()
                    if content:
                        data = json.loads(content)
                        if isinstance(data, list):
                            self.records = data
            except Exception:
                # If file is empty or corrupted, start with fresh empty list
                self.records = []

    def record_incident(
        self,
        affected_service: str,
        event_type: str,
        severity: str,
        description: str,
        timestamp: Optional[datetime] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Append a new structured incident entry and persist to JSON file."""
        if timestamp is None:
            timestamp = datetime.now()

        record = IncidentRecord(
            timestamp=timestamp.isoformat(),
            affected_service=affected_service,
            event_type=event_type,
            severity=severity,
            description=description,
            details=details or {},
        )
        record_dict = record.to_dict()
        self.records.append(record_dict)
        self._save()
        return record_dict

    def _save(self) -> None:
        """Write all records to JSON file with indent formatting."""
        self._ensure_file_dir()
        with open(self.history_file, "w", encoding="utf-8") as f:
            json.dump(self.records, f, indent=2)

    def get_records(self) -> List[Dict[str, Any]]:
        """Return all stored incident records."""
        return self.records
