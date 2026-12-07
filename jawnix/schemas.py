from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    ValidationInfo,
    field_validator,
    model_validator,
)

from .states import normalize_phone, normalize_states


class SignupProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    first_name: str = Field(min_length=1, max_length=120)
    last_name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=1, max_length=40)
    licensed_states: list[str] = Field(default_factory=list, max_length=51)

    @field_validator("first_name", "last_name")
    @classmethod
    def valid_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Enter your first and last name.")
        return value

    @field_validator("phone")
    @classmethod
    def valid_phone(cls, value: str) -> str:
        normalized = normalize_phone(value)
        if normalized is None:
            raise ValueError("Enter a US phone number with ten digits.")
        return normalized

    @field_validator("licensed_states")
    @classmethod
    def valid_signup_states(cls, value: list[str]) -> list[str]:
        return normalize_states(value)

    @model_validator(mode="after")
    def valid_full_name(self):
        if len(f"{self.first_name} {self.last_name}") > 160:
            raise ValueError("Your full name must be 160 characters or fewer.")
        return self


class RegistrationStates(BaseModel):
    model_config = ConfigDict(extra="forbid")
    states: list[str] = Field(min_length=1, max_length=51)

    @field_validator("states")
    @classmethod
    def valid_states(cls, value: list[str]) -> list[str]:
        normalized = normalize_states(value)
        if not normalized:
            raise ValueError("Select at least one appointed state.")
        return normalized


class RegistrationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    decision: Literal["new", "restore", "reject"]
    restore_customer_id: int | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def valid_decision(self):
        if (self.decision == "restore") != (self.restore_customer_id is not None):
            raise ValueError("Select a matching Customer only for restoration.")
        return self


class SessionExchange(BaseModel):
    access_token: str = Field(min_length=20)
    requested_next: str | None = Field(default=None, max_length=200)


class AdminMFAAccessToken(BaseModel):
    model_config = ConfigDict(extra="forbid")

    access_token: str = Field(min_length=20, max_length=10000)


class AdminMFAEnrollStart(AdminMFAAccessToken):
    slot: Literal["primary"] = "primary"
    password: SecretStr | None = Field(default=None, max_length=200)


class AdminMFACode(AdminMFAAccessToken):
    method: Literal["totp", "recovery"] = "totp"
    code: str = Field(min_length=6, max_length=32)

    @field_validator("code")
    @classmethod
    def normalize_code(cls, value: str, info: ValidationInfo) -> str:
        if info.data.get("method") == "recovery":
            return value.strip()
        normalized = "".join(character for character in value if character.isdigit())
        if len(normalized) != 6:
            raise ValueError("Enter the six-digit authenticator code.")
        return normalized


class AdminMFAChallenge(AdminMFACode):
    factor_id: uuid.UUID


class AdminMFAReplacementStart(AdminMFAAccessToken):
    lost_factor_id: uuid.UUID
    password: SecretStr | None = Field(default=None, max_length=200)


class ProfileUpdate(BaseModel):
    first_name: str = Field(default="", max_length=120)
    last_name: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=40)
    licensed_states: list[str]

    @field_validator("licensed_states")
    @classmethod
    def valid_states(cls, value: list[str]) -> list[str]:
        return normalize_states(value)


class RequestCreate(BaseModel):
    lead_count: int = Field(ge=1, le=100_000)
    state_mode: str = Field(default="all_saved", pattern="^(all_saved|selected)$")
    states: list[str] = Field(default_factory=list)
    expected_lead_rate_cents_per_thousand: int | None = Field(default=None, ge=100, le=2_000)

    @field_validator("states")
    @classmethod
    def valid_states(cls, value: list[str]) -> list[str]:
        return normalize_states(value)

    @model_validator(mode="after")
    def selected_requires_states(self):
        if self.state_mode == "selected" and not self.states:
            raise ValueError("Select at least one state for this request.")
        return self


class CustomerMappingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    customer_id: int = Field(
        validation_alias=AliasChoices("customer_id", "agent_id")
    )
    confirmed: bool = True


class UserAccountReplace(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auth_user_id: uuid.UUID
    email: EmailStr
    reason: str = Field(
        default="User Account replacement",
        min_length=1,
        max_length=2000,
    )


class NightlyDeliveryReconcile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: str = Field(pattern="^(delivered|not_delivered)$")
    message_id: str | None = Field(default=None, max_length=120)
    reason: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def delivered_requires_message_id(self):
        if self.outcome == "delivered" and not self.message_id:
            raise ValueError(
                "A delivered Nightly Review requires its Telegram "
                "message ID."
            )
        if self.outcome == "not_delivered" and self.message_id is not None:
            raise ValueError(
                "A Nightly Review confirmed not delivered cannot have "
                "a Telegram message ID."
            )
        return self


class AgencyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    active: bool
    reason: str = Field(
        default="Agency record updated",
        min_length=1,
        max_length=2000,
    )


class AgencyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    slug: str | None = Field(default=None, min_length=1, max_length=80)
    reason: str = Field(min_length=1, max_length=2000)


class AgencyAssignment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agency_id: int | None = None
    reason: str = Field(min_length=1, max_length=2000)
    confirmed: bool


class CustomerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    agency_id: int | None = None
    active: bool
    reason: str = Field(
        default="Customer record updated",
        min_length=1,
        max_length=2000,
    )


class CooldownWindowUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    days: int = Field(ge=1)
    reason: str = Field(min_length=1, max_length=2000)


class NichePolicyRowInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: str | None = Field(default=None, min_length=2, max_length=2)
    mode: Literal["exclude", "only"]
    niches: list[str] = Field(min_length=1)


class NichePolicyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rows: list[NichePolicyRowInput] = Field(default_factory=list)
    reason: str = Field(min_length=1, max_length=2000)


class NichePolicyDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rows: list[NichePolicyRowInput] = Field(default_factory=list)


class DeleteConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_slug: str = Field(min_length=1, max_length=80)


class CustomerDelete(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_slug: str = Field(min_length=1, max_length=80)
    hard_delete: bool = False
    reason: str = Field(
        default="Administrative lifecycle action",
        min_length=1,
        max_length=2000,
    )


class CustomerCreate(BaseModel):
    """Create a durable Customer and invite its first User Account.

    There is deliberately no password field. Administrators provision access
    by invitation only, so a posted credential is a validation failure rather
    than something Jawnix could accept and store.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=160)
    email: EmailStr
    slug: str | None = Field(default=None, min_length=1, max_length=80)
    agency_id: int | None = None
    first_name: str = Field(default="", max_length=120)
    last_name: str = Field(default="", max_length=120)
    restore_customer_id: int | None = Field(default=None, gt=0)
    create_new_identity: bool = False


class UserAccountInvite(BaseModel):
    """Invite a replacement User Account for an existing Customer."""

    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    first_name: str = Field(default="", max_length=120)
    last_name: str = Field(default="", max_length=120)
    reason: str = Field(
        default="Invited a replacement User Account",
        min_length=1,
        max_length=2000,
    )


CustomerAdminTone = Literal["neutral", "info", "success", "warning", "danger"]


class CustomerAdminStatus(BaseModel):
    """One standing, stated in administrator vocabulary.

    Screens render the label and tone directly, so the internal lifecycle
    values never have to be re-translated per surface.
    """

    label: str
    description: str
    tone: CustomerAdminTone


class CustomerDirectoryAgency(BaseModel):
    id: int
    name: str
    active: bool


class CustomerNeedOut(BaseModel):
    """One thing a Customer needs from the operator, worst first."""

    kind: str
    label: str
    href: str


class CustomerOpenBatchOut(BaseModel):
    number: int
    leadCount: int
    stage: str
    href: str


class CustomerDirectoryRow(BaseModel):
    id: int
    slug: str
    name: str
    agency_id: int | None
    agency: str
    licensed_states: list[str]
    #: The durable party's standing, which access changes never affect.
    customer_status: CustomerAdminStatus
    #: The replaceable authentication's standing.
    account_status: CustomerAdminStatus
    account_email: str
    last_activity_at: datetime | None
    problems: list[str]
    href: str
    lead_database: Literal["db1", "db2"] = "db1"
    #: What the Customer needs from the operator, worst first. Empty when
    #: nothing is waiting.
    needs: list[CustomerNeedOut] = Field(default_factory=list)
    #: Billing on, from either database. Unbilled Customers show no balance.
    billed: bool = False
    #: Available balance: the Credit Ledger less active Batch Holds.
    balance_cents: int = 0
    held_cents: int = 0
    held_for: list[int] = Field(default_factory=list)
    lead_rate_cents_per_thousand: int | None = None
    open_batches: int = 0
    open_batch: CustomerOpenBatchOut | None = None
    delivered_30d: int = 0
    delivered_30d_batches: int = 0
    last_delivery_at: datetime | None = None
    #: The Customer's last availability snapshot, never counted on read.
    available: int | None = None
    available_as_of: datetime | None = None


class CustomerDirectoryFilters(BaseModel):
    query: str
    status: Literal["all", "active", "deactivated"]
    agency_id: int | None
    state: str
    problems_only: bool
    database: Literal["", "db1", "db2"] = ""
    billing: Literal["", "billed", "not_billed"] = ""
    needs_only: bool = False


class CustomerDirectoryCounts(BaseModel):
    active: int = 0
    deactivated: int = 0


class CustomerDirectoryOut(BaseModel):
    """The searchable Customer directory that replaces hierarchy editing."""

    filters: CustomerDirectoryFilters
    agencies: list[CustomerDirectoryAgency]
    states: list[str]
    total: int
    matched: int
    customers: list[CustomerDirectoryRow]
    counts: CustomerDirectoryCounts = Field(default_factory=CustomerDirectoryCounts)


class CustomerRecord(BaseModel):
    """Durable Customer identity. Replacing access never changes any of it."""

    id: int
    slug: str
    name: str
    agency_id: int | None
    agency: str
    active: bool
    licensed_states: list[str]
    status: CustomerAdminStatus
    last_activity_at: datetime | None
    lead_database: Literal["db1", "db2"] = "db1"


class CustomerHistory(BaseModel):
    """Permanent history a User Account replacement must never reset."""

    requests: int
    distributions: int
    outcomes: int
    reports: int
    first_delivered_at: datetime | None
    last_delivered_at: datetime | None


class UserAccountRecord(BaseModel):
    """Replaceable authentication. Never the party that owns history."""

    auth_user_id: str
    email: str
    name: str
    active: bool
    created_at: datetime
    replaced_at: datetime | None
    replaced_by_auth_user_id: str | None


class UserAccountInvitationRecord(BaseModel):
    """An offer of access that has not been accepted yet."""

    id: str
    email: str
    invited_at: datetime
    replaces_auth_user_id: str | None
    status: CustomerAdminStatus


class CustomerActivityEntry(BaseModel):
    id: str
    action: str
    label: str
    actor: str
    reason: str
    created_at: datetime


class CustomerDeletionGuard(BaseModel):
    """What the existing dependency and tombstone rules currently allow."""

    dependencies: dict[str, int]
    requires_deactivation: bool
    can_hard_delete: bool
    tombstoned: bool


class CustomerDetailsOut(BaseModel):
    """Customer details, with durable identity separated from access."""

    customer: CustomerRecord
    history: CustomerHistory
    user_account: UserAccountRecord | None
    invitation: UserAccountInvitationRecord | None
    former_accounts: list[UserAccountRecord]
    activity: list[CustomerActivityEntry]
    deletion: CustomerDeletionGuard


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    user_id: uuid.UUID
    email: str
    first_name: str
    last_name: str
    phone: str
    licensed_states: list[str]
    customer_id: int | None
    mapping_confirmed_at: datetime | None


class RequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    number: int
    lead_count: int
    state_mode: str
    states_snapshot: list[str]
    status: str
    available_count: int | None
    status_message: str
    created_at: datetime
    delivered_at: datetime | None


class CustomerOverviewStatus(BaseModel):
    """Presentation-safe Batch Request state.

    The backend status and status_message deliberately are not part of this
    contract. Customer screens should not need to understand the fulfillment
    state machine.
    """

    label: str
    description: str
    tone: Literal["neutral", "info", "success", "warning", "danger"]


class CustomerOverviewAction(BaseModel):
    kind: Literal[
        "download_artifact",
        "request_batch",
        "submit_feedback",
        "review_request",
        "review_account",
        "add_licensed_states",
    ]
    label: str
    description: str
    href: str


CustomerMilestoneKey = Literal[
    "submitted",
    "approved",
    "preparing_batch",
    "delivered",
]


class CustomerMilestone(BaseModel):
    """One node of the Customer-facing Batch Request journey.

    `state` carries the whole meaning of the node, so a client can render the
    graph without animation and describe it in text. `not_reached` is
    deliberately distinct from `upcoming`: a stopped request never arrives.
    """

    key: CustomerMilestoneKey
    label: str
    description: str
    state: Literal[
        "complete",
        "current",
        "paused",
        "stopped",
        "upcoming",
        "not_reached",
    ]
    occurred_at: datetime | None


class CustomerRequestPause(BaseModel):
    """An explained wait inside the journey rather than an ending.

    Waiting for Inventory is the only pause the Customer vocabulary exposes.
    It has no next action because there is nothing the Customer can do.
    """

    kind: Literal["inventory_wait"]
    milestone_key: CustomerMilestoneKey
    label: str
    description: str


class CustomerRequestOutcome(BaseModel):
    """Why a Batch Request stopped short of Delivered."""

    kind: Literal["rejected", "canceled", "failed"]
    milestone_key: CustomerMilestoneKey
    label: str
    description: str
    tone: Literal["neutral", "info", "success", "warning", "danger"]
    occurred_at: datetime | None


class CustomerRequestMilestones(BaseModel):
    milestones: list[CustomerMilestone]
    current_key: CustomerMilestoneKey | None
    pause: CustomerRequestPause | None
    outcome: CustomerRequestOutcome | None


class CustomerRequestAction(BaseModel):
    kind: Literal[
        "request_batch",
        "submit_feedback",
        "contact_support",
    ]
    label: str
    description: str
    href: str


class CustomerBatchArtifactPart(BaseModel):
    """One CSV entry inside a Batch Artifact zip."""

    filename: str
    row_count: int


class CustomerBatchArtifact(BaseModel):
    """The safe Customer projection of one delivered Batch Artifact."""

    filename: str
    row_count: int
    parts: list[CustomerBatchArtifactPart]
    #: The CSV columns, in order ("phone", "title", "state").
    columns: list[str] = Field(default_factory=list)
    expires_at: datetime | None
    available: bool
    download_href: str | None


#: Where a batch is, in the Customer's words. ``expiring`` is a live file the
#: Customer has not downloaded that expires within a week; ``file_expired``
#: can be copied again, and ``copy_on_the_way`` is that copy being made.
CustomerBatchStage = Literal[
    "waiting_approval",
    "preparing",
    "ready",
    "expiring",
    "file_expired",
    "copy_on_the_way",
    "delivered",
    "not_approved",
    "canceled",
    "needs_attention",
]


class CustomerBatchCost(BaseModel):
    """What a billed batch costs the Customer, and where the money is.

    ``state`` is ``held`` from submission until delivery, ``charged`` once
    delivered, and ``released`` when the batch closed without delivery; ``at``
    is when it got there.
    """

    rate_cents_per_thousand: int | None
    amount_cents: int | None
    state: Literal["held", "charged", "released"] | None
    at: datetime | None


class CustomerBatchEvent(BaseModel):
    """One line of a batch's history: what happened, or what is still to come."""

    key: Literal[
        "submitted",
        "approved",
        "delivered",
        "file_expired",
        "copy_ready",
        "copy_on_the_way",
        "not_approved",
        "canceled",
        "needs_attention",
    ]
    label: str
    at: datetime | None
    done: bool


class CustomerBatchStateCount(BaseModel):
    """How many of a delivered batch's leads are in one state."""

    state: str
    name: str
    lead_count: int


class CustomerBatchScreenshot(BaseModel):
    """An image the Customer attached to a delivered batch."""

    id: uuid.UUID
    filename: str
    uploaded_at: datetime
    href: str


class CustomerRequestDetail(BaseModel):
    """One Batch Request as the Customer application reads it."""

    id: uuid.UUID
    #: "Batch #1042", the name the Customer and the operator share.
    number: int
    #: True when the batch draws prescrubbed Clean (DB3) leads.
    clean: bool = False
    lead_count: int
    rows_per_file: int
    states: list[str]
    submitted_at: datetime
    delivered_at: datetime | None
    status: CustomerOverviewStatus
    milestones: CustomerRequestMilestones
    can_cancel: bool
    next_action: CustomerRequestAction | None
    #: The batch page ("/app/batches/1042"). ``receipt_href`` is the same page.
    href: str
    receipt_href: str
    artifact: CustomerBatchArtifact | None
    stage: CustomerBatchStage
    #: The file expired and no copy is on the way, so one can be asked for.
    can_request_copy: bool
    #: Absent for batches that are not billed.
    cost: CustomerBatchCost | None
    history: list[CustomerBatchEvent]
    #: Leads per state once delivered; read only for one batch's page.
    leads_by_state: list[CustomerBatchStateCount] | None = None
    #: Screenshots the Customer attached; read only for one batch's page.
    screenshots: list[CustomerBatchScreenshot] | None = None


class CustomerRequestLimits(BaseModel):
    """The domain bounds the request form validates against."""

    minimum_lead_count: int
    maximum_lead_count: int
    licensed_states: list[str]
    #: Full names for the appointed states ("FL" -> "Florida").
    state_names: dict[str, str] = Field(default_factory=dict)
    #: The platform Clean rate. None while Clean is off, and the Standard or
    #: Clean choice stays hidden.
    clean_rate_cents_per_thousand: int | None = None


class CustomerRequestBlocker(BaseModel):
    """Why the guided flow cannot start at all."""

    reason: Literal["mapping_unconfirmed", "no_licensed_states"]
    label: str
    description: str
    action: CustomerOverviewAction


class CustomerRequestHistoryPage(BaseModel):
    """Where one page of request history sits in the Customer's whole history."""

    page: int
    page_size: int
    total: int


class CustomerRequestWorkspaceOut(BaseModel):
    """Stable read contract for the guided Batch Request screen."""

    limits: CustomerRequestLimits
    blocker: CustomerRequestBlocker | None
    requests: list[CustomerRequestDetail]
    history: CustomerRequestHistoryPage


class CustomerRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The client mints this once per guided flow. Replaying it returns the
    # request that already exists instead of creating a second one.
    idempotency_key: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9._:-]+$")
    lead_count: int = Field(ge=1, le=100_000)
    rows_per_file: int | None = Field(default=None, ge=1, le=100_000)
    state_mode: Literal["all_saved", "selected"] = "all_saved"
    states: list[str] = Field(default_factory=list)
    expected_lead_rate_cents_per_thousand: int | None = Field(default=None, ge=100, le=2_000)
    #: Clean draws prescrubbed DB3 leads at the platform rate; Standard draws
    #: the Customer's own Lead Database.
    clean: bool = False

    @field_validator("states")
    @classmethod
    def valid_states(cls, value: list[str]) -> list[str]:
        return normalize_states(value)

    @model_validator(mode="after")
    def selected_requires_states(self):
        if self.state_mode == "selected" and not self.states:
            raise ValueError("Select at least one Licensed State for this request.")
        return self


class CustomerRequestReceipt(BaseModel):
    """The submit response.

    `created` is False when an idempotent replay resolved to the request the
    first attempt already made, which is what lets a client retry safely.
    """

    created: bool
    request: CustomerRequestDetail


class FeedbackLookup(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone: str
    # Finds the Lead within one of the Customer's own batches ("Report a bad
    # lead" on the batch page) rather than their latest delivery of it.
    request_id: uuid.UUID | None = None


class FeedbackSearch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=2, max_length=100)
    # Scopes the search to one of the Customer's own delivered batches.
    request_id: uuid.UUID | None = None

    @field_validator("query")
    @classmethod
    def normalize_query(cls, value: str) -> str:
        query = value.strip()
        if len(query) < 2:
            raise ValueError("Search requires at least two characters.")
        return query


class FeedbackCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    distribution_event_id: int = Field(gt=0)
    disposition: str = Field(
        pattern=(
            "^(no_contact|not_interested|positive_response|"
            "appointment_booked|appointment_canceled|"
            "appointment_no_show|invalid_phone|wrong_business|"
            "do_not_contact|other)$"
        )
    )
    note: str = Field(default="", max_length=2000)
    quality_rating: str | None = Field(
        default=None,
        pattern="^(good|poor)$",
    )
    quality_note: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def other_requires_note(self):
        if self.disposition == "other" and not self.note.strip():
            raise ValueError("Other disposition requires a note.")
        return self


class OutcomeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(
        pattern=(
            "^(good|poor|positive_response|appointment_booked|"
            "appointment_canceled|appointment_no_show)$"
        )
    )
    appointment_at: datetime | None = None
    note: str = Field(default="", max_length=2000)
    supersedes_outcome_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def validate_appointment(self):
        if self.kind == "appointment_booked" and self.appointment_at is None:
            raise ValueError("Appointment Booked requires a scheduled date and time.")
        if self.kind != "appointment_booked" and self.appointment_at is not None:
            raise ValueError("Only Appointment Booked accepts a scheduled date and time.")
        return self


class OutcomeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    distribution_event_id: int
    kind: str
    appointment_at: datetime | None
    note: str
    supersedes_outcome_id: uuid.UUID | None
    created_at: datetime


class SourceSegmentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(min_length=1, max_length=160)
    niche: str = Field(min_length=1, max_length=160)
    query: str = Field(min_length=1, max_length=320)
    geography: str = Field(min_length=1, max_length=320)
    parameters: dict = Field(default_factory=dict)


class AnomalyThresholdsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    down_fraction: float = Field(default=0.5, gt=0, lt=1)
    up_multiplier: float = Field(default=2.0, gt=1)
    history_runs: int = Field(default=7, ge=1, le=30)


class ScraperConfigurationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=2000)
    segments: list[SourceSegmentInput] = Field(min_length=1)
    anomaly_thresholds: AnomalyThresholdsInput = Field(
        default_factory=AnomalyThresholdsInput
    )

    @model_validator(mode="after")
    def unique_segment_keys(self):
        keys = [segment.key.strip().lower() for segment in self.segments]
        if len(keys) != len(set(keys)):
            raise ValueError("Source Segment keys must be unique.")
        return self


class ActionReason(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1, max_length=2000)


class CustomerLeadDatabaseChange(BaseModel):
    """Which database a Customer's future allocations draw from."""

    model_config = ConfigDict(extra="forbid")

    lead_database: Literal["db1", "db2"]
    reason: str = Field(min_length=1, max_length=2000)


class CustomerBillingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    billing_enabled: bool
    lead_rate_cents_per_thousand: int | None = Field(
        default=None,
        ge=100,
        le=2_000,
    )
    reason: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def enabled_requires_lead_rate(self):
        if self.billing_enabled and self.lead_rate_cents_per_thousand is None:
            raise ValueError(
                "A Lead Rate is required when billing is enabled."
            )
        return self


class CreditAdjustmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_cents: int
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("amount_cents")
    @classmethod
    def nonzero_amount(cls, value: int) -> int:
        if value == 0:
            raise ValueError("An adjustment must change the wallet balance.")
        return value


class CreditPurchaseCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount_dollars: int = Field(ge=1)
    # The portal page the purchase started on. Validated against an allow-list
    # before Stripe sees it; anything else returns the Customer to Account.
    return_to: str | None = Field(default=None, max_length=500)


class LeadCorrectionApply(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, max_length=500)
    state: str | None = None
    reason: str = Field(min_length=1, max_length=2000)

    @field_validator("state")
    @classmethod
    def valid_optional_state(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_states([value])[0]

    @model_validator(mode="after")
    def has_correction(self):
        if self.title is None and self.state is None:
            raise ValueError("Correct the title, state, or both.")
        if self.title is not None and not self.title.strip():
            raise ValueError("Corrected title cannot be empty.")
        return self


class LeadReportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(
        pattern=(
            "^(invalid_phone|wrong_business_or_title|wrong_state|duplicate|"
            "do_not_contact_or_legal|other)$"
        )
    )
    details: str = Field(default="", max_length=2000)


class LeadReportNote(BaseModel):
    """The required administrator note behind one Lead Report decision.

    Dismissing and suppressing take nothing else: neither proposes a value,
    so neither has anywhere for a title or state to go.
    """

    model_config = ConfigDict(extra="forbid")

    note: str = Field(min_length=1, max_length=2000)


class LeadReportCorrect(LeadReportNote):
    """Correcting is the one resolution that proposes a replacement value."""

    title: str | None = Field(default=None, max_length=500)
    state: str | None = None

    @field_validator("state")
    @classmethod
    def valid_optional_state(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_states([value])[0]

    @model_validator(mode="after")
    def correction_has_value(self):
        if self.title is None and self.state is None:
            raise ValueError(
                "A Lead Correction must propose a title, a state, or both."
            )
        if self.title is not None and not self.title.strip():
            raise ValueError("Corrected title cannot be empty.")
        return self


class SourceNicheDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    niche: str = Field(min_length=1, max_length=160)
    reason: str = Field(min_length=1, max_length=2000)


class RecommendationDecision(BaseModel):
    """A Source Recommendation decision, bound to the evidence it was made on.

    Telegram binds every decision to the evidence checksum printed on the card
    and refuses a callback whose evidence has moved on. A caller that shows the
    evidence sends back the checksum it showed, so approving numbers that have
    since changed is refused rather than quietly applied to different ones.

    Optional because the legacy administrator page decides without ever
    rendering the evidence; unsent means unbound, exactly as today.
    """

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    reason: str = Field(min_length=1, max_length=2000)
    evidence_checksum: str | None = Field(
        default=None,
        max_length=64,
        validation_alias=AliasChoices(
            "evidenceChecksum",
            "evidence_checksum",
        ),
    )
