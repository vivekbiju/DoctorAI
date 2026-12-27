"""Generate and parse an invented laboratory-style PDF.

Only server-generated fixtures are accepted by the HTTP API. Numbers and units
are fabricated, not meaningful medical measurements. No interpretation occurs.
"""
from datetime import datetime, timezone
from enum import StrEnum
from hashlib import sha256
import re
from typing import Literal

import pymupdf
from pydantic import BaseModel, ConfigDict


class Verification(StrEnum):
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class VerifyObservation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["verify", "reject"]


class Observation(BaseModel):
    id: str
    analyte: str
    value: str
    unit: str
    reference_range: str
    source_page: int
    source_bbox: tuple[float, float, float, float]
    source_text: str
    verification: Verification = Verification.PENDING
    verified_at: datetime | None = None


class Report(BaseModel):
    synthetic: Literal[True] = True
    fixture_version: str = "synthetic-lab-v1"
    sha256: str
    page_count: int
    extracted_at: datetime
    observations: list[Observation]


class ReportUnavailable(Exception):
    pass


class ObservationNotFound(Exception):
    pass


class ObservationAlreadyReviewed(Exception):
    pass


class ReportNotVerified(Exception):
    pass


class ExtractionError(Exception):
    pass


# Intentionally fictitious laboratory identifiers and units. Do not interpret.
ROWS = (
    "DEMO-A | 7.20 | demo-unit | 4.00 - 9.00",
    "DEMO-B | 12.50 | demo-unit | 10.00 - 15.00",
    "DEMO-C | 3.10 | demo-unit | 2.00 - 5.00",
)
PATTERN = re.compile(r"^(DEMO-[A-Z]) \| ([0-9]+\.[0-9]{2}) \| (demo-unit) \| ([0-9]+\.[0-9]{2} - [0-9]+\.[0-9]{2})$")


def generate_fixture() -> bytes:
    with pymupdf.open() as doc:
        page = doc.new_page(width=595, height=842)
        page.draw_rect(pymupdf.Rect(40, 40, 555, 116), color=None, fill=(0.07, 0.21, 0.25))
        page.insert_text((55, 72), "DoctorAI | Synthetic laboratory report", fontsize=20, color=(1, 1, 1))
        page.insert_text((55, 94), "FICTIONAL FIXTURE - NOT FOR CLINICAL USE", fontsize=10, color=(0.8, 0.95, 0.94))
        page.insert_text((55, 151), "Report ID: SYNTHETIC-LAB-001", fontsize=11)
        page.insert_text((55, 173), "All analytes, values and ranges are invented.", fontsize=11)
        page.insert_text((55, 219), "Analyte | Value | Unit | Printed reference range", fontsize=12)
        for index, row in enumerate(ROWS):
            y = 250 + index * 34
            page.draw_rect(pymupdf.Rect(50, y - 17, 550, y + 10), color=(0.78, 0.85, 0.86), fill=(0.95, 0.97, 0.97) if index % 2 == 0 else None)
            page.insert_text((60, y), row, fontsize=12, fontname="cour")
        page.insert_text((55, 392), "No clinical interpretation or treatment guidance.", fontsize=11)
        doc.set_metadata({"title": "DoctorAI synthetic report", "author": "DoctorAI demo"})
        return doc.tobytes(garbage=4, deflate=True)


def extract_report(pdf: bytes) -> Report:
    """Extract exact printed fields and bounding boxes from text-layer fixture."""
    if len(pdf) > 1_000_000:
        raise ExtractionError("Fixture exceeds size limit.")
    observations = []
    seen = set()
    try:
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            if doc.page_count != 1:
                raise ExtractionError("Expected a one-page fixture.")
            page = doc[0]
            if "FICTIONAL FIXTURE - NOT FOR CLINICAL USE" not in page.get_text():
                raise ExtractionError("Missing synthetic fixture marker.")
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    text = "".join(span["text"] for span in line["spans"]).strip()
                    if not text.startswith("DEMO-"):
                        continue
                    match = PATTERN.fullmatch(text)
                    if match is None:
                        raise ExtractionError("Unexpected fixture row format.")
                    analyte, value, unit, reference_range = match.groups()
                    if analyte in seen:
                        raise ExtractionError("Duplicate analyte.")
                    seen.add(analyte)
                    observations.append(Observation(
                        id=analyte, analyte=analyte, value=value, unit=unit,
                        reference_range=reference_range, source_page=1,
                        source_bbox=tuple(round(x, 2) for x in line["bbox"]),
                        source_text=text,
                    ))
            if seen != {"DEMO-A", "DEMO-B", "DEMO-C"}:
                raise ExtractionError("Expected fixture rows are missing.")
            return Report(
                sha256=sha256(pdf).hexdigest(), page_count=doc.page_count,
                extracted_at=datetime.now(timezone.utc), observations=observations,
            )
    except (pymupdf.FileDataError, ValueError, KeyError) as exc:
        raise ExtractionError("Unable to parse fixture.") from exc
