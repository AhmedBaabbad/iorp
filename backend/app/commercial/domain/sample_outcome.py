"""The outcome of each sample item and the final outcome of the sample (SAMPLES-002).

Nothing here is chosen by hand:
- an item follows its latest evaluation; it is "cancelled" when it (or the whole sample) is cancelled, and "revised"
  when a later item of the same sample was added as its modification;
- the final outcome is worked out from the items that still count (neither cancelled nor revised):
  cancelled sample or no item left -> cancelled; any item awaiting evaluation or modification -> pending;
  all accepted -> accepted; all rejected -> rejected; otherwise -> partially accepted.
"""
from app.commercial.domain.enums import SampleEvaluationResultStatus as R
from app.commercial.domain.enums import SampleFinalOutcome as F
from app.commercial.domain.enums import SampleItemOutcome as O

CLOSED = (O.CANCELLED, O.REVISED)  # items that no longer count in the final outcome
OPEN = (O.PENDING, O.NEEDS_MODIFICATION)  # items still waiting for a result


def item_outcome(*, sample_cancelled: bool, item_cancelled: bool, revised: bool, latest_result) -> O:
    if sample_cancelled or item_cancelled:
        return O.CANCELLED
    if revised:
        return O.REVISED
    if latest_result is None:
        return O.PENDING
    return O(R(latest_result).value)


def final_outcome(sample_cancelled: bool, outcomes) -> F:
    if sample_cancelled:
        return F.CANCELLED
    counted = [O(o) for o in outcomes if O(o) not in CLOSED]
    if not counted:
        return F.CANCELLED
    if any(o in OPEN for o in counted):
        return F.PENDING
    if all(o == O.ACCEPTED for o in counted):
        return F.ACCEPTED
    if all(o == O.REJECTED for o in counted):
        return F.REJECTED
    return F.PARTIALLY_ACCEPTED
