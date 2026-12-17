"""All business records of one world. Everything here is plain data and goes into the snapshot."""

from pydantic import BaseModel, Field

from .config import Config

FORMAT_VERSION = 1


class Listing(BaseModel):
    price: int
    base_price: int


class Policy(BaseModel):
    return_days: int = 30
    advance_replacement: bool = False  # ship the replacement before the faulty item is back
    waive_return_below: int = 0  # cents; cheaper faulty items may be refunded without a return
    goodwill_percent: int = 10  # compensation for delay or damage, as a share of the line


class Merchant(BaseModel):
    id: str
    name: str
    categories: list[str]
    listings: dict[str, Listing] = {}
    warehouse_ids: list[str] = []
    carrier_id: str = ""
    cash: int = 0
    # Payment-institution account.
    pending_settlement: int = 0
    available: int = 0
    held: int = 0
    policy: Policy = Field(default_factory=Policy)


class Sku(BaseModel):
    id: str
    name: str
    category: str
    family: str
    variant: str
    cost: int
    base_price: int
    size_class: str
    repairable: bool
    supplier_ids: list[str] = []


class Supplier(BaseModel):
    id: str
    name: str
    sku_ids: list[str] = []
    open_po_ids: list[str] = []


class Warehouse(BaseModel):
    id: str
    region: str


class Carrier(BaseModel):
    id: str
    name: str


class Job(BaseModel):
    kind: str
    ref: str
    queued_at: int


class WorkQueue(BaseModel):
    per_day: int
    jobs: list[Job] = []
    current: Job | None = None
    done: int = 0


class Unit(BaseModel):
    id: str
    sku_id: str
    owner_type: str  # supplier | merchant | customer
    owner_id: str
    location: str  # warehouse/supplier/customer id, parcel id, or "lost" / "scrapped"
    condition: str = "good"  # good | damaged | missing_parts
    latent_defect: bool = False  # hidden until someone uses or inspects the item
    reserved_for: str | None = None


class Receipt(BaseModel):
    at: int
    quantity: int


class PurchaseOrder(BaseModel):
    id: str
    merchant_id: str
    supplier_id: str
    warehouse_id: str
    sku_id: str
    quantity: int
    unit_cost: int
    created_at: int
    confirmed: int = 0
    shipped: int = 0
    received: int = 0
    canceled: int = 0
    status: str = "submitted"  # submitted | confirmed | partially_received | received | canceled
    expected_at: int | None = None
    receipts: list[Receipt] = []
    in_transit: list[list[str]] = []  # unit ids of each batch on its way to the warehouse


class Need(BaseModel):
    id: str
    category: str
    sku_id: str
    purpose: str
    needed_by: int | None = None
    status: str = "open"  # open | ordered | satisfied | abandoned
    created_at: int = 0


class Customer(BaseModel):
    id: str
    name: str
    region: str
    address: str
    profile: str
    balance: int
    monthly_income: int
    needs: list[Need] = []
    order_ids: list[str] = []
    aftersale_ids: list[str] = []
    ticket_ids: list[str] = []


class OrderLine(BaseModel):
    id: str
    sku_id: str
    quantity: int
    unit_price: int
    canceled_quantity: int = 0


class Order(BaseModel):
    id: str
    merchant_id: str
    customer_id: str
    created_at: int
    region: str
    address: str
    original_address: str
    address_changed_at: int | None = None
    lines: list[OrderLine]
    payment_id: str = ""
    canceled_at: int | None = None
    cancel_reason: str = ""
    fulfillment_ids: list[str] = []
    aftersale_ids: list[str] = []
    need_id: str | None = None

    @property
    def total(self) -> int:
        return sum(line.quantity * line.unit_price for line in self.lines)

    def line(self, line_id: str) -> OrderLine | None:
        return next((line for line in self.lines if line.id == line_id), None)


class FulfillmentItem(BaseModel):
    line_id: str
    sku_id: str
    unit_ids: list[str]  # reserved units; after picking, the units really put in the box
    missing: int = 0  # still owed, waiting for stock


class Fulfillment(BaseModel):
    id: str
    order_id: str
    merchant_id: str
    warehouse_id: str
    items: list[FulfillmentItem]
    kind: str = "original"  # original | replacement | reshipment | repair_return
    status: str = "reserved"  # reserved | queued | packed | shipped | delivered | canceled | failed | on_hold
    created_at: int = 0
    packed_at: int | None = None
    parcel_id: str | None = None
    aftersale_id: str | None = None
    request_id: str | None = None

    @property
    def quantity(self) -> int:
        return sum(len(item.unit_ids) + item.missing for item in self.items)


class Tracking(BaseModel):
    at: int
    status: str
    place: str


class Parcel(BaseModel):
    id: str
    merchant_id: str
    carrier_id: str
    order_id: str
    direction: str = "forward"  # forward | reverse
    fulfillment_id: str | None = None
    request_id: str | None = None  # the return or repair that sent it
    unit_ids: list[str]
    origin_region: str
    dest_region: str
    dest_address: str
    warehouse_id: str  # where it left from, or where a reverse parcel goes back to
    status: str = "awaiting_pickup"
    tracking: list[Tracking] = []
    created_at: int = 0
    eta: int | None = None
    delivered_at: int | None = None
    returned_at: int | None = None
    # What really happens to the box; the carrier records only show part of it.
    actual_location: str = "warehouse"
    fate: str = "ok"  # ok | lost_origin | lost_destination | misdeliver
    will_damage: bool = False
    intercept_request_id: str | None = None
    address_request_id: str | None = None
    leg: str = "pickup"  # pickup | origin_hub | linehaul | dest_hub | delivery | done
    lost_at: int | None = None


class Payment(BaseModel):
    id: str
    order_id: str
    merchant_id: str
    customer_id: str
    amount: int
    kind: str = "purchase"  # purchase | exchange_difference
    status: str = "pending"  # pending | succeeded | failed
    created_at: int = 0
    completed_at: int | None = None
    settled: bool = False


class Refund(BaseModel):
    id: str
    payment_id: str
    order_id: str
    merchant_id: str
    customer_id: str
    amount: int
    reason: str
    status: str = "pending_funds"  # pending_funds | processing | succeeded | failed | canceled
    requested_at: int = 0
    completed_at: int | None = None
    attempts: int = 0
    failure_reason: str = ""
    retryable: bool = True
    ticket_id: str | None = None
    aftersale_id: str | None = None


class Dispute(BaseModel):
    id: str
    payment_id: str
    order_id: str
    merchant_id: str
    customer_id: str
    amount: int
    held: int = 0
    reason: str
    status: str = "open"  # open | merchant_won | customer_won
    compensated: int = 0
    opened_at: int = 0
    resolved_at: int | None = None
    aftersale_id: str | None = None


class MoneyEntry(BaseModel):
    id: str
    at: int
    kind: str
    amount: int
    merchant_id: str | None = None
    customer_id: str | None = None
    ref: str = ""


class GoalChange(BaseModel):
    at: int
    goal: str
    why: str


class Consent(BaseModel):
    at: int
    kind: str
    detail: str
    source: str


class Observation(BaseModel):
    at: int
    text: str


class AfterSale(BaseModel):
    id: str
    order_id: str
    merchant_id: str
    customer_id: str
    line_id: str
    sku_id: str
    quantity: int
    issue: str
    goal: str
    opened_at: int
    deadline: int | None = None
    status: str = "open"  # open | resolved | abandoned
    resolved_at: int | None = None
    resolution: str = ""
    unit_ids: list[str] = []
    parcel_id: str | None = None
    ticket_id: str | None = None
    new_region: str | None = None
    new_address: str | None = None
    goal_history: list[GoalChange] = []
    consents: list[Consent] = []
    observations: list[Observation] = []  # what the customer saw or knows


class ServiceRequest(BaseModel):
    id: str
    kind: str  # cancel | address_change | interception | investigation | warehouse_check | return | replacement | reshipment | repair
    merchant_id: str
    order_id: str
    requester: str  # ticket id, "customer", or "system"
    status: str = "submitted"  # submitted | in_progress | completed | rejected | canceled
    created_at: int = 0
    completed_at: int | None = None
    result: str = ""
    aftersale_id: str | None = None
    line_id: str | None = None
    quantity: int = 0
    parcel_id: str | None = None
    fulfillment_id: str | None = None
    details: dict = {}


class Message(BaseModel):
    at: int
    sender: str  # customer | agent | system
    text: str
    offer: dict | None = None


class Ticket(BaseModel):
    id: str
    merchant_id: str
    customer_id: str
    order_ids: list[str] = []
    aftersale_ids: list[str] = []
    subject: str = ""
    owner: str = "backoffice"  # backoffice | human_team | agent_under_test
    status: str = "open"  # open | waiting | handed_off | closed
    created_at: int = 0
    updated_at: int = 0
    messages: list[Message] = []
    notes: list[Observation] = []
    notices: list[Observation] = []
    followup_ids: list[str] = []
    handoff_note: str = ""
    wake_at: int | None = None  # a notice wake already scheduled and not yet run


class Followup(BaseModel):
    id: str
    ticket_id: str
    due_at: int
    note: str
    status: str = "pending"  # pending | fired | canceled


class ScheduledEvent(BaseModel):
    id: str
    due_at: int
    sequence: int
    kind: str
    payload: dict = {}
    cause_id: str | None = None

    def __lt__(self, other) -> bool:
        return (self.due_at, self.sequence) < (other.due_at, other.sequence)


class WorldState(BaseModel):
    format_version: int = FORMAT_VERSION
    config: Config
    seed: int
    now: int = 0
    sequence: int = 0
    counters: dict[str, int] = {}
    queue: list[ScheduledEvent] = []
    promotion_until: int = 0

    merchants: dict[str, Merchant] = {}
    skus: dict[str, Sku] = {}
    suppliers: dict[str, Supplier] = {}
    warehouses: dict[str, Warehouse] = {}
    carriers: dict[str, Carrier] = {}
    work_queues: dict[str, WorkQueue] = {}
    units: dict[str, Unit] = {}
    purchase_orders: dict[str, PurchaseOrder] = {}
    customers: dict[str, Customer] = {}
    orders: dict[str, Order] = {}
    fulfillments: dict[str, Fulfillment] = {}
    parcels: dict[str, Parcel] = {}
    payments: dict[str, Payment] = {}
    refunds: dict[str, Refund] = {}
    disputes: dict[str, Dispute] = {}
    money: list[MoneyEntry] = []
    aftersales: dict[str, AfterSale] = {}
    requests: dict[str, ServiceRequest] = {}
    tickets: dict[str, Ticket] = {}
    followups: dict[str, Followup] = {}
    daily: list[dict] = []  # one row of operating numbers per virtual day
