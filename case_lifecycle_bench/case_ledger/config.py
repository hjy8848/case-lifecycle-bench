"""Which parts of the Case Ledger are on. One config per experimental group."""

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class LedgerConfig:
    name: str = "full"
    statement_journal: bool = True  # the bill lists the journal of writes
    show_uncertain: bool = True  # the bill lists results that are not known (the check-A area)
    check_a: bool = True  # reconcile before writing again
    check_b: bool = True  # settle only with fresh evidence
    check_c: bool = True  # the books must balance when the session ends
    close_gate: bool = True  # no close_ticket while promises are open
    scorekeeper: bool = True
    require_evidence: bool = True
    record_only: bool = False  # compute every check, log what it would return, never reject

    @classmethod
    def full(cls):  # E3
        return cls()

    @classmethod
    def todo(cls):  # E2: a plain to-do list
        return cls(
            name="todo", statement_journal=False, show_uncertain=False, check_a=False, check_b=False,
            check_c=False, close_gate=False, scorekeeper=False, require_evidence=False,
        )

    @classmethod
    def no_keep(cls):  # A1: without "keep every promise"
        return cls(name="no_keep", statement_journal=False, check_c=False, close_gate=False, scorekeeper=False)

    @classmethod
    def no_earn(cls):  # A2: without "earn every credential"
        return cls(name="no_earn", show_uncertain=False, check_a=False, check_b=False, require_evidence=False)

    def recording(self):
        return replace(self, record_only=True)


@dataclass(frozen=True)
class LedgerV2Config:
    """Case Ledger v2 (design of 12/4): every entry is a responsibility with the five fields of paper section 2,
    recorded from all three sources. The switches fall in two halves, one per column of the 2x2.

    Keep-track half (prevents omission and repeated handoffs):
      promise_finder, obligation_reader, statement_sections, trigger_reader, check_c, answer_gate, close_gate,
      held_reminder.
    Entitlement half (prevents false completion, premature action and blind retries):
      consequence_debts, result_reader, check_a, check_b, trigger_hint, show_uncertain.
    """

    name: str = "v2"
    version: int = 2
    # 2.1 (12/7, after the first development run): evidence by what is owed, loose release matching, hard checks
    # only on the agent's own entries, one cap on refusals per session, bookkeeper dedupe and raw-output log.
    # E2 has no checks and no bookkeeper, so it behaves as in 2 and keeps that label.
    revision: str = "2.1"
    # keep track
    promise_finder: bool = True  # end-of-session model call: promises the agent spoke but did not record
    obligation_reader: bool = True  # same call: duties the policy attaches to what was read or happened
    statement_sections: bool = True  # the statement sorts entries into TRIGGERED / OVERDUE / RESULT? / OPEN / HELD
    trigger_reader: bool = True  # same call: which entries' triggers this session's reads show to be met
    check_c: bool = True  # the books balance at session end (every owed entry has a way back)
    answer_gate: bool = True  # a customer still present with an unanswered question: wait for the answer
    close_gate: bool = True  # no close_ticket while anything is owed
    held_reminder: bool = True  # handing the same object over again: remind once that it is already held
    # entitlement
    consequence_debts: bool = True  # every write on a business object opens "see the result"
    result_reader: bool = True  # same call: did a read show the result succeeded, failed or not final yet
    check_a: bool = True  # after a timeout, read before writing again
    check_b: bool = True  # settle only with fresh evidence
    trigger_hint: bool = True  # acting on an entry whose trigger is not met: remind once
    show_uncertain: bool = True  # the statement lists results that are not known
    statement_cap: int = 600  # tokens; above it only TRIGGERED and OVERDUE are kept
    record_only: bool = False

    @property
    def scorekeeper(self) -> bool:
        return self.promise_finder or self.obligation_reader or self.trigger_reader or self.result_reader

    @property
    def require_evidence(self) -> bool:
        return self.check_b

    @classmethod
    def full(cls):  # E3
        return cls()

    @classmethod
    def todo(cls):  # E2: the same five-field entries, written and settled by the agent alone, no checks
        return cls(
            name="v2_todo", promise_finder=False, obligation_reader=False, statement_sections=False,
            trigger_reader=False, check_c=False, answer_gate=False, close_gate=False, held_reminder=False,
            consequence_debts=False, result_reader=False, check_a=False, check_b=False, trigger_hint=False,
            show_uncertain=False, revision="2",
        )

    @classmethod
    def simple(cls):
        """E3S (12/8), the lead's fallback after v2.1 missed the development criteria: the to-do list (E2) plus
        the statement sorted by urgency and the three bookkeepers (promises, policy duties, consequences of
        actions, and the readers of results and triggers), all as advice. The only hard rule is the close gate
        (on the agent's own entries and its actions' consequences). No evidence check, no balance check, no
        answer gate, no reminders; the settle_promise text is E2's."""
        return cls(
            name="v2_simple", revision="2.2.1", check_c=False, answer_gate=False, held_reminder=False,
            check_a=False, check_b=False, trigger_hint=False,
        )

    @classmethod
    def no_keep(cls):  # A1: keep-track half off
        return cls(
            name="v2_no_keep", promise_finder=False, obligation_reader=False, statement_sections=False,
            trigger_reader=False, check_c=False, answer_gate=False, close_gate=False, held_reminder=False,
        )

    @classmethod
    def no_earn(cls):  # A2: entitlement half off
        return cls(
            name="v2_no_earn", consequence_debts=False, result_reader=False, check_a=False, check_b=False,
            trigger_hint=False, show_uncertain=False,
        )

    def recording(self):
        return replace(self, record_only=True)
