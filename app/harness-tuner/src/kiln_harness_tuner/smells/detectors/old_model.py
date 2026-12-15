"""The baseline's model was released more than the reference time before the
run: smell `old-model`.

The release date comes from the run's model catalogue. A model with no
known date, such as a fine-tune or a custom model, is never reported.
"""

from __future__ import annotations

from kiln_server.smell_checks import ModelRelease, check_old_model

from kiln_harness_tuner.schemas import Detection
from kiln_harness_tuner.smells.config import findings
from kiln_harness_tuner.smells.model import Detector, DetectorInputs
from kiln_harness_tuner.smells.thresholds import OLD_MODEL_MONTHS_SOURCE


def detect(inputs: DetectorInputs) -> list[Detection]:
    facts = inputs.model
    if facts is None:
        return []
    model = ModelRelease(facts.model, facts.name, facts.release_date)
    detected = findings(
        check_old_model(model, inputs.run_date), OLD_MODEL_MONTHS_SOURCE
    )
    for row in detected:
        row.fact = (
            f"The baseline's model, {facts.name[:80]} ({facts.model[:80]}), was released on "
            f"{facts.release_date}, {row.value:g} months before this run. The reference is {row.reference:g} months."
        )
    return detected


def blind(inputs: DetectorInputs) -> bool:
    return (
        inputs.model is None
        or inputs.model.release_date is None
        or inputs.run_date is None
    )


DETECTOR = Detector(id="old_model", smell="old-model", run=detect, blind=blind)
