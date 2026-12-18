"""Virtual clock, event queue, work queues, seeded randomness, fact log and snapshots."""

import gzip
import hashlib
import heapq
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

from .state import FORMAT_VERSION, Job, ScheduledEvent, WorldState

EPOCH = datetime(2026, 1, 5)
HOUR = 60
DAY = 24 * HOUR

HANDLERS = {}  # event kind -> function(world, **payload)
JOB_HANDLERS = {}  # work-queue job kind -> function(world, ref)


def on(kind):
    def register(function):
        HANDLERS[kind] = function
        return function

    return register


def job(kind):
    def register(function):
        JOB_HANDLERS[kind] = function
        return function

    return register


def fmt(t: int | None) -> str | None:
    if t is None:
        return None
    return (EPOCH + timedelta(minutes=t)).strftime("%Y-%m-%d %H:%M")


class World:
    def __init__(self, state: WorldState):
        self.s = state
        self.log: list[dict] = []
        self.cause: str | None = None
        self.before_event = []  # observers called with (world, event) before it runs
        self.after_event = []  # observers called with (world, event) once it is fully handled
        self.agent_hook = None  # set by the runner that answers tickets owned by the agent under test
        self.customer_hook = None  # likewise the simulated customer of such a ticket
        self.tool_observer = None  # called with (actor, ticket_id, tool, args, result)
        self.scripted_customer = False  # rule-based customer also for the tested ticket
        self.available_index: dict[tuple, set] = {}
        self.supplier_index: dict[tuple, set] = {}
        for unit in state.units.values():
            self.index_unit(unit)

    # ---- basics -------------------------------------------------------------------------------
    @property
    def now(self) -> int:
        return self.s.now

    @property
    def cfg(self):
        return self.s.config

    def new_id(self, prefix: str) -> str:
        number = self.s.counters.get(prefix, 0) + 1
        self.s.counters[prefix] = number
        return f"{prefix}-{number:05d}"

    def rng(self, *key) -> random.Random:
        """A random source that depends only on the seed, the mechanism and the object, so unrelated
        activity never shifts it and nothing random has to be saved."""
        text = "|".join(map(str, (self.s.seed, *key)))
        return random.Random(int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "big"))

    def chance(self, probability: float, *key) -> bool:
        return self.rng(*key).random() < probability

    # ---- unit indexes (derived, rebuilt on load) ----------------------------------------------
    def index_unit(self, unit) -> None:
        if (unit.owner_type == "merchant" and unit.location.startswith("WH-")
                and unit.condition == "good" and unit.reserved_for is None):
            self.available_index.setdefault((unit.owner_id, unit.sku_id, unit.location), set()).add(unit.id)
        elif unit.owner_type == "supplier" and unit.location == unit.owner_id:
            self.supplier_index.setdefault((unit.owner_id, unit.sku_id), set()).add(unit.id)

    def unindex_unit(self, unit) -> None:
        if unit.owner_type == "merchant":
            self.available_index.get((unit.owner_id, unit.sku_id, unit.location), set()).discard(unit.id)
        elif unit.owner_type == "supplier":
            self.supplier_index.get((unit.owner_id, unit.sku_id), set()).discard(unit.id)

    def change_unit(self, unit_id: str, **changes):
        unit = self.s.units[unit_id]
        self.unindex_unit(unit)
        for key, value in changes.items():
            setattr(unit, key, value)
        self.index_unit(unit)
        return unit

    # ---- scheduling ---------------------------------------------------------------------------
    def schedule(self, kind: str, delay: int = 0, at: int | None = None, **payload) -> ScheduledEvent:
        self.s.sequence += 1
        due = max(self.now, at if at is not None else self.now + int(delay))
        event = ScheduledEvent(id=f"Q-{self.s.sequence:07d}", due_at=due, sequence=self.s.sequence,
                               kind=kind, payload=payload, cause_id=self.cause)
        heapq.heappush(self.s.queue, event)
        return event

    def fact(self, kind: str, actor_type: str, actor_id: str, refs: dict, changes: dict | None = None,
             request_id: str | None = None) -> str:
        """Record something that really happened. Facts written one after another form a causal chain."""
        event_id = self.new_id("E")
        self.log.append({
            "event_id": event_id, "time": self.now, "kind": kind,
            "actor_type": actor_type, "actor_id": actor_id,
            "object_refs": {k: v for k, v in refs.items() if v},
            "cause_id": self.cause, "request_id": request_id, "changes": changes or {},
        })
        self.cause = event_id
        return event_id

    def step(self) -> ScheduledEvent | None:
        if not self.s.queue:
            return None
        event = self.s.queue[0]
        self.s.now = event.due_at
        for observer in self.before_event:
            observer(self, event)
        heapq.heappop(self.s.queue)
        self.cause = event.cause_id
        HANDLERS[event.kind](self, **event.payload)
        self.cause = None
        for observer in self.after_event:
            observer(self, event)
        return event

    def advance_to(self, t: int) -> int:
        count = 0
        while self.s.queue and self.s.queue[0].due_at <= t:
            self.step()
            count += 1
        self.s.now = max(self.s.now, t)
        return count

    def advance(self, minutes: int) -> int:
        return self.advance_to(self.now + minutes)

    def advance_next(self) -> ScheduledEvent | None:
        return self.step()

    def run_until(self, predicate, deadline: int) -> bool:
        while self.s.queue and self.s.queue[0].due_at <= deadline:
            if predicate(self):
                return True
            self.step()
        self.s.now = max(self.s.now, deadline)
        return predicate(self)

    # ---- capacity-limited work ----------------------------------------------------------------
    def enqueue_job(self, queue_key: str, kind: str, ref: str) -> None:
        queue = self.s.work_queues[queue_key]
        queue.jobs.append(Job(kind=kind, ref=ref, queued_at=self.now))
        if queue.current is None:
            self._start_next(queue_key)

    def _start_next(self, queue_key: str) -> None:
        queue = self.s.work_queues[queue_key]
        if queue.jobs:
            queue.current = queue.jobs.pop(0)
            self.schedule("queue.done", delay=max(1, DAY // queue.per_day), queue_key=queue_key)

    # ---- snapshots ----------------------------------------------------------------------------
    def save(self, path, log_path=None, extra=None) -> Path:
        """Write the whole state. By default the fact log goes next to it; a case snapshot instead
        points at an existing log and records how many lines of it belong to this moment."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if log_path is None:
            log_path = path.with_name(path.name.split(".")[0] + ".events.jsonl")
            write_log(log_path, self.log)
        try:
            reference = Path(log_path).resolve().relative_to(path.parent.resolve(), walk_up=True)
        except ValueError:  # another drive
            reference = Path(log_path).resolve()
        document = {"format_version": FORMAT_VERSION, "log": {"path": Path(reference).as_posix(), "count": len(self.log)},
                    "extra": extra or {}, "state": self.s.model_dump(mode="json")}
        data = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode()
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_bytes(gzip.compress(data, 5, mtime=0) if path.suffix == ".gz" else data)
        temporary.replace(path)
        return path

    @classmethod
    def load(cls, path) -> "World":
        path = Path(path)
        raw = path.read_bytes()
        document = json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)
        if document["format_version"] != FORMAT_VERSION:
            raise ValueError(f"Unsupported snapshot format {document['format_version']}")
        state = WorldState.model_validate(document["state"])
        heapq.heapify(state.queue)
        world = cls(state)
        reference = document["log"]
        log_path = path.parent / reference["path"]
        with open(log_path, encoding="utf-8") as handle:
            for _ in range(reference["count"]):
                world.log.append(json.loads(handle.readline()))
        return world

    def fork(self) -> "World":
        world = World(self.s.model_copy(deep=True))
        world.log = [dict(row) for row in self.log]
        return world


def write_log(path, rows) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


@on("queue.done")
def _queue_done(world: World, queue_key: str) -> None:
    queue = world.s.work_queues[queue_key]
    current, queue.current = queue.current, None
    queue.done += 1
    JOB_HANDLERS[current.kind](world, current.ref)
    if queue.current is None:
        world._start_next(queue_key)
