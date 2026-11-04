"""Current native/browser/original proof with a closed new method translation."""
from dataclasses import replace

from production_reel_workflow_candidate.facts import BrowserVideoFacts
from production_reel_workflow_candidate.contracts import require


class BrowserVideoFactsV3(BrowserVideoFacts):
    def read(self, p, native_plan_id, job_key, resolved_inputs):
        # All current owner/source/browser acceptance/original byte hashing,
        # technical probes, role order and upload receipt checks run unchanged.
        value = super().read(p, native_plan_id, job_key, resolved_inputs)
        if value.production_method != "seedance_first_frame":
            return value
        require(value.engine == "seedance2" and len(value.inputs) == 1 and
                value.inputs[0].role == "first_frame", "native_seedance_frame_facts_changed")
        # Frozen v1 class only knows wan_one_take as first_frame; the exact v3
        # route maps to the same native payload method without editing a job.
        return replace(value, method="first_frame")
