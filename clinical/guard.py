"""Decides whether a new answer, together with every earlier answer, would describe a small group.

Each answered question is a group of patients and its size. Four checks run before a new size is given:

1. The group has at least 10 patients.
2. It differs from every answered group by nobody, or by at least 10 patients.
3. No sum or difference of any three answers is the size of a group of 1 to 9 patients.
4. No weighted combination of any number of answers isolates a small "cell", or two of them. A cell is a set
   of patients who were in exactly the same answered groups. This is a linear query audit.

Not covered: a small group made of three or more cells that needs four or more answers to isolate, what someone
knows from outside, and patterns in which questions are refused.
"""
import numpy as np

MIN_COUNT = 10
MAX_GROUPS = 300  # lifetime budget: more answers always mean more risk, and more work per question
TOLERANCE = 1e-7


class DisclosureGuard:
    def __init__(self, everyone: frozenset[str], max_groups: int = MAX_GROUPS):
        self.position = {patient: i for i, patient in enumerate(sorted(everyone))}
        self.max_groups = max_groups
        self.answered: set[frozenset[str]] = set()
        self.members = np.zeros((0, len(self.position)), dtype=bool)  # one row per answered group
        self.record(everyone)  # the total is public, so it counts as already answered

    def record(self, group: frozenset[str]) -> None:
        if group not in self.answered:
            self.answered.add(group)
            self.members = np.vstack([self.members, self._row(group)])

    def refusal(self, groups: list[frozenset[str]]) -> str | None:
        """Why these groups cannot be answered together, or None if they can."""
        members, fresh = self.members, set()
        for group in groups:
            if len(group) < MIN_COUNT:
                return "SMALL_COUNT"
            if group in self.answered or group in fresh:
                continue
            row = self._row(group)
            if (np.count_nonzero(members ^ row, axis=1) < MIN_COUNT).any():
                return "TOO_CLOSE_TO_EARLIER_QUERY"
            fresh.add(group)
            members = np.vstack([members, row])
            if three_answers_isolate(members):
                return "COMBINATION_RISK"
        if not fresh:
            return None
        if len(members) > self.max_groups:
            return "QUESTION_BUDGET_SPENT"
        return "COMBINATION_RISK" if isolates_small_group(members) else None

    def _row(self, group: frozenset[str]) -> np.ndarray:
        row = np.zeros(len(self.position), dtype=bool)
        row[[self.position[p] for p in group]] = True
        return row


def three_answers_isolate(members: np.ndarray) -> bool:
    """True if the last group, plus or minus two others, is exactly a group of 1 to 9 patients."""
    rows = members.astype(np.int16)
    new, sizes = rows[-1], rows.sum(axis=1, dtype=np.int32)
    for sign_a, sign_b in ((1, 1), (1, -1), (-1, -1)):
        totals = sizes[-1] + sign_a * sizes[:, None] + sign_b * sizes[None, :]
        # The sizes alone rule out nearly every pair, so only a few need the full check.
        for a, b in np.argwhere((np.abs(totals) < MIN_COUNT) & (totals != 0)):
            mix = new + sign_a * rows[a] + sign_b * rows[b]
            if mix.min() >= 0 and mix.max() == 1 or mix.max() <= 0 and mix.min() == -1:
                return True
    return False


def isolates_small_group(members: np.ndarray) -> bool:
    """True if some weighted sum of the group sizes equals the size of one or two small cells."""
    _, first, sizes = np.unique(np.packbits(members, axis=0), axis=1, return_index=True, return_counts=True)
    small = sizes < MIN_COUNT
    if not small.any():
        return False
    cells = members[:, first].astype(float)
    _, strength, directions = np.linalg.svd(cells, full_matrices=False)
    basis = directions[strength > strength[0] * 1e-9][:, small]
    # What is left of each small cell after removing everything the answers can express. Zero means isolated.
    left = np.eye(basis.shape[1]) - basis.T @ basis
    alone = np.diag(left)
    if (alone < TOLERANCE).any():
        return True
    pair_left = alone[:, None] + alone[None, :] + 2 * left
    pair_size = sizes[small][:, None] + sizes[small][None, :]
    np.fill_diagonal(pair_left, 1)
    return bool(((pair_left < TOLERANCE) & (pair_size < MIN_COUNT)).any())
