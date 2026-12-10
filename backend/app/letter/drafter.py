"""Template-based draft letter. Deterministic; an LLM is not required."""
from __future__ import annotations

from ..schemas.common import Decision, Route
from ..schemas.decision import DecisionOutput


def draft_letter(d: DecisionOutput) -> str:
    head = f"DRAFT - NOT SENT - preliminary automated assessment\nClaim reference: {d.claim_id}\n\nDear policyholder,\n\n"
    if d.decision == Decision.COVERED:
        body = (f"Based on the documents supplied, your claim appears to be covered. The eligible amount, after the policy deductible, "
                f"is {d.eligible_amount_eur:g} EUR.\n")
    elif d.decision == Decision.NOT_COVERED:
        body = ("Based on the documents supplied, your claim does not appear to be covered under your policy conditions. "
                f"Reason: {d.explanation}\nYou may contest this assessment and ask for a review by a claims handler.\n")
    elif d.route == Route.FRAUD_REVIEW:
        body = ("Your claim requires additional verification by a claims handler before a decision can be made. "
                "This is a routine step and is not an accusation. We may contact you for further information.\n")
    else:
        body = ("Your claim requires review by a claims handler"
                + (f"; information still needed: {', '.join(d.missing_information)}" if d.missing_information else "")
                + ". We will contact you if further documents are required.\n")
    refs = f"\nReferences used: {', '.join(d.citations)}\n" if d.citations else ""
    return head + body + refs + "\nThis letter is a draft produced by an automated prototype on synthetic data; it has no contractual value.\n"
