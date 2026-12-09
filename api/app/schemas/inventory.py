import ipaddress
import re
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, field_validator, model_validator

from app.core.device_types import DeviceType, normalize_device_type

AssignmentType = Literal["static", "dhcp", "reserved"]


def normalize_assignment_type(value: object) -> object:
    return value.strip().lower() if isinstance(value, str) else value

# Colon or hyphen pairs (Linux, Windows), Cisco dotted groups, or twelve bare digits.
MAC_PATTERNS = (
    re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$"),
    re.compile(r"^[0-9a-f]{2}(-[0-9a-f]{2}){5}$"),
    re.compile(r"^[0-9a-f]{4}(\.[0-9a-f]{4}){2}$"),
    re.compile(r"^[0-9a-f]{12}$"),
)
WARRANTY_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
STATUS_ALIASES = {
    "activo": "active",
    "activa": "active",
    "inactivo": "inactive",
    "inactiva": "inactive",
    "reservado": "reserved",
    "reservada": "reserved",
    "desconocido": "unknown",
    "advertencia": "warning",
    "aviso": "warning",
}
DESCRIPTION_MAX_LENGTH = 16_384
NOTES_MAX_LENGTH = 65_536


def strip_text(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


def normalize_status(value: object) -> object:
    if not isinstance(value, str):
        return value
    normalized = value.strip().lower()
    return STATUS_ALIASES.get(normalized, normalized)


def normalize_mac_address(value: str) -> str:
    """Return a MAC address as lowercase colon pairs, accepting the common notations."""
    candidate = value.strip().lower()
    if not any(pattern.match(candidate) for pattern in MAC_PATTERNS):
        raise ValueError("Invalid MAC address.")
    digits = re.sub(r"[^0-9a-f]", "", candidate)
    return ":".join(digits[index : index + 2] for index in range(0, 12, 2))


def normalize_ip_address(value: str) -> str:
    """Return an IP address in canonical form, as the unique key stores it."""
    candidate = value.strip()
    if "%" in candidate:
        # A zone (fe80::1%eth0) names a local interface, not part of the address, and
        # would make the same address a different record.
        raise ValueError("Enter the IP address without a zone (the part after %).")
    address = ipaddress.ip_address(candidate)
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        raise ValueError(f"Enter IPv4-mapped addresses as IPv4: {address.ipv4_mapped}.")
    return str(address)


def normalize_cidr(value: str) -> str:
    """Return a subnet in canonical CIDR form; host bits are cleared."""
    candidate = value.strip()
    if "%" in candidate:
        raise ValueError("Enter the network CIDR without a zone (the part after %).")
    network = ipaddress.ip_network(candidate, strict=False)
    if isinstance(network, ipaddress.IPv6Network) and network.network_address.ipv4_mapped:
        raise ValueError("Enter IPv4-mapped networks in IPv4 notation.")
    return str(network)


def normalize_warranty_date(value: object) -> object:
    if not isinstance(value, str):
        return value
    stripped = value.strip()
    if not stripped:
        return None
    if not WARRANTY_DATE_PATTERN.match(stripped):
        raise ValueError("Warranty expiry must be a date in YYYY-MM-DD format.")
    try:
        date.fromisoformat(stripped)
    except ValueError as exc:
        raise ValueError("Warranty expiry must be a valid calendar date.") from exc
    return stripped


def blank_to_none(value: object) -> object:
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    return value


# Optional details lose surrounding spaces, and a blank value is stored as empty.
OptionalText = Annotated[str | None, BeforeValidator(blank_to_none)]
# Names are compared and displayed without surrounding spaces, and cannot be blank.
RecordName = Annotated[str, BeforeValidator(strip_text), Field(min_length=1, max_length=120)]
ServiceName = Annotated[str, BeforeValidator(strip_text), Field(min_length=1, max_length=80)]
InterfaceName = Annotated[str, BeforeValidator(strip_text), Field(min_length=1, max_length=80)]
DeviceStatus = Annotated[
    Literal["active", "inactive", "reserved", "unknown"], BeforeValidator(normalize_status)
]
NetworkStatus = Annotated[
    Literal["active", "inactive", "reserved", "unknown"], BeforeValidator(normalize_status)
]
ServiceStatus = Annotated[
    Literal["active", "warning", "inactive", "unknown"], BeforeValidator(normalize_status)
]
ServiceProtocol = Annotated[
    str,
    BeforeValidator(lambda value: value.strip().lower() if isinstance(value, str) else value),
    Field(min_length=1, max_length=20),
]
WarrantyDate = Annotated[str | None, BeforeValidator(normalize_warranty_date)]


def reject_explicit_nulls(model: BaseModel, *fields: str) -> None:
    """Partial updates may omit required fields, but must not clear them."""
    cleared = sorted(
        field
        for field in fields
        if field in model.model_fields_set and getattr(model, field) is None
    )
    if cleared:
        raise ValueError(f"Required fields cannot be null: {', '.join(cleared)}.")


class VlanCreate(BaseModel):
    vlan_id: int = Field(ge=1, le=4094)
    name: RecordName
    description: OptionalText = Field(default=None, max_length=DESCRIPTION_MAX_LENGTH)


class VlanUpdate(BaseModel):
    vlan_id: int | None = Field(default=None, ge=1, le=4094)
    name: RecordName | None = None
    description: OptionalText = Field(default=None, max_length=DESCRIPTION_MAX_LENGTH)

    @model_validator(mode="after")
    def require_non_null_fields(self) -> "VlanUpdate":
        reject_explicit_nulls(self, "vlan_id", "name")
        return self


class VlanResponse(BaseModel):
    id: int
    vlan_id: int
    name: str
    description: str | None


class VlanSummaryResponse(VlanResponse):
    network_count: int = 0
    ip_count: int = 0
    usable_hosts: int = 0
    utilization_percent: float = 0


class NetworkCreate(BaseModel):
    cidr: str
    name: RecordName
    gateway: str | None = None
    location: OptionalText = Field(default=None, max_length=120)
    status: NetworkStatus = "active"
    vlan_id: int | None = None

    @field_validator("cidr")
    @classmethod
    def validate_cidr(cls, value: str) -> str:
        return normalize_cidr(value)

    @field_validator("gateway")
    @classmethod
    def validate_gateway(cls, value: str | None) -> str | None:
        # A blank gateway means none, as the form sends it.
        if value is None or not value.strip():
            return None
        return normalize_ip_address(value)

    @model_validator(mode="after")
    def validate_gateway_in_network(self) -> "NetworkCreate":
        if self.gateway and ipaddress.ip_address(self.gateway) not in ipaddress.ip_network(
            self.cidr,
            strict=False,
        ):
            raise ValueError("Gateway must belong to the network CIDR.")
        return self


class NetworkUpdate(BaseModel):
    cidr: str | None = None
    name: RecordName | None = None
    gateway: str | None = None
    location: OptionalText = Field(default=None, max_length=120)
    status: NetworkStatus | None = None
    vlan_id: int | None = None

    @field_validator("cidr")
    @classmethod
    def validate_cidr(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return normalize_cidr(value)

    @field_validator("gateway")
    @classmethod
    def validate_gateway(cls, value: str | None) -> str | None:
        # A blank gateway means none, as the form sends it.
        if value is None or not value.strip():
            return None
        return normalize_ip_address(value)

    @model_validator(mode="after")
    def require_non_null_fields(self) -> "NetworkUpdate":
        reject_explicit_nulls(self, "cidr", "name", "status")
        return self


class NetworkResponse(BaseModel):
    # Responses describe stored records, which may predate the current input rules.
    id: int
    cidr: str
    name: str
    gateway: str | None = None
    location: str | None = None
    status: str
    vlan_id: int | None = None
    vlan: VlanResponse | None = None
    ip_count: int = 0
    usable_hosts: int = 0
    utilization_percent: float = 0


class DeviceCreate(BaseModel):
    name: RecordName
    device_type: DeviceType
    status: DeviceStatus = "active"
    vendor: OptionalText = Field(default=None, max_length=120)
    model: OptionalText = Field(default=None, max_length=120)
    serial_number: OptionalText = Field(default=None, max_length=120)
    asset_tag: OptionalText = Field(default=None, max_length=120)
    operating_system: OptionalText = Field(default=None, max_length=120)
    firmware_version: OptionalText = Field(default=None, max_length=120)
    cpu: OptionalText = Field(default=None, max_length=160)
    memory: OptionalText = Field(default=None, max_length=120)
    storage: OptionalText = Field(default=None, max_length=160)
    warranty_expires: WarrantyDate = None
    owner: OptionalText = Field(default=None, max_length=120)
    rack_position: OptionalText = Field(default=None, max_length=120)
    location: OptionalText = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=NOTES_MAX_LENGTH)

    @field_validator("device_type", mode="before")
    @classmethod
    def normalize_type(cls, value: object) -> object:
        return normalize_device_type(value) if isinstance(value, str) else value

    @field_validator("notes")
    @classmethod
    def blank_notes_to_none(cls, value: str | None) -> str | None:
        return value if value is None or value.strip() else None


class DeviceUpdate(BaseModel):
    name: RecordName | None = None
    device_type: DeviceType | None = None
    status: DeviceStatus | None = None
    vendor: OptionalText = Field(default=None, max_length=120)
    model: OptionalText = Field(default=None, max_length=120)
    serial_number: OptionalText = Field(default=None, max_length=120)
    asset_tag: OptionalText = Field(default=None, max_length=120)
    operating_system: OptionalText = Field(default=None, max_length=120)
    firmware_version: OptionalText = Field(default=None, max_length=120)
    cpu: OptionalText = Field(default=None, max_length=160)
    memory: OptionalText = Field(default=None, max_length=120)
    storage: OptionalText = Field(default=None, max_length=160)
    warranty_expires: WarrantyDate = None
    owner: OptionalText = Field(default=None, max_length=120)
    rack_position: OptionalText = Field(default=None, max_length=120)
    location: OptionalText = Field(default=None, max_length=120)
    notes: str | None = Field(default=None, max_length=NOTES_MAX_LENGTH)

    @field_validator("device_type", mode="before")
    @classmethod
    def normalize_type(cls, value: object) -> object:
        return normalize_device_type(value) if isinstance(value, str) else value

    @field_validator("notes")
    @classmethod
    def blank_notes_to_none(cls, value: str | None) -> str | None:
        return value if value is None or value.strip() else None

    @model_validator(mode="after")
    def require_non_null_fields(self) -> "DeviceUpdate":
        reject_explicit_nulls(self, "name", "device_type", "status")
        return self


class InterfaceCreate(BaseModel):
    name: InterfaceName = "eth0"
    mac_address: str | None = None
    ip_address: str | None = None
    network_id: int | None = None
    assignment_type: AssignmentType = "static"

    @field_validator("mac_address")
    @classmethod
    def validate_mac(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return normalize_mac_address(value)

    @field_validator("ip_address")
    @classmethod
    def validate_ip(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        return normalize_ip_address(value)

    @field_validator("assignment_type", mode="before")
    @classmethod
    def normalize_assignment(cls, value: object) -> object:
        return normalize_assignment_type(value)


class DeviceWithInterfaceCreate(DeviceCreate):
    interface: InterfaceCreate | None = None


class DeviceResponse(BaseModel):
    id: int
    name: str
    device_type: str
    status: str
    vendor: str | None
    model: str | None
    serial_number: str | None
    asset_tag: str | None
    operating_system: str | None
    firmware_version: str | None
    cpu: str | None
    memory: str | None
    storage: str | None
    warranty_expires: str | None
    owner: str | None
    rack_position: str | None
    location: str | None
    notes: str | None
    primary_ip: str | None = None
    primary_mac: str | None = None


class IpAddressResponse(BaseModel):
    id: int
    address: str
    assignment_type: str
    network_id: int | None


class IpAddressCreate(BaseModel):
    address: str
    assignment_type: AssignmentType = "static"
    network_id: int | None = None
    interface_id: int | None = None

    @field_validator("address")
    @classmethod
    def validate_address(cls, value: str) -> str:
        return normalize_ip_address(value)

    @field_validator("assignment_type", mode="before")
    @classmethod
    def normalize_assignment(cls, value: object) -> object:
        return normalize_assignment_type(value)


class IpAddressUpdate(BaseModel):
    address: str | None = None
    assignment_type: AssignmentType | None = None
    network_id: int | None = None
    interface_id: int | None = None

    @field_validator("address")
    @classmethod
    def validate_address(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return normalize_ip_address(value)

    @model_validator(mode="after")
    def require_non_null_fields(self) -> "IpAddressUpdate":
        reject_explicit_nulls(self, "address", "assignment_type")
        return self

    @field_validator("assignment_type", mode="before")
    @classmethod
    def normalize_assignment(cls, value: object) -> object:
        return normalize_assignment_type(value)


class IpAddressRecordResponse(IpAddressResponse):
    interface_id: int | None
    interface_name: str | None
    mac_address: str | None
    device_id: int | None
    device_name: str | None
    network_cidr: str | None
    vlan_id: int | None
    vlan_name: str | None
    state: str


class InterfaceResponse(BaseModel):
    id: int
    name: str
    mac_address: str | None
    ip_addresses: list[IpAddressResponse]


class InterfaceRecordResponse(BaseModel):
    id: int
    name: str
    mac_address: str | None
    device_id: int
    device_name: str


class ServiceCreate(BaseModel):
    device_id: int
    name: ServiceName
    port: int | None = Field(default=None, ge=1, le=65535)
    protocol: ServiceProtocol = "tcp"
    status: ServiceStatus = "active"


class ServiceUpdate(BaseModel):
    device_id: int | None = None
    name: ServiceName | None = None
    port: int | None = Field(default=None, ge=1, le=65535)
    protocol: ServiceProtocol | None = None
    status: ServiceStatus | None = None

    @model_validator(mode="after")
    def require_non_null_fields(self) -> "ServiceUpdate":
        reject_explicit_nulls(self, "device_id", "name", "protocol", "status")
        return self


class ServiceRecordResponse(BaseModel):
    id: int
    device_id: int
    device_name: str
    device_type: str
    name: str
    port: int | None
    protocol: str
    status: str
    primary_ip: str | None = None


class DeviceDetailResponse(DeviceResponse):
    interfaces: list[InterfaceResponse]


class DashboardStats(BaseModel):
    devices: int
    ip_addresses: int
    networks: int
    vlans: int
    services: int
    notes: int


class RecentDevice(BaseModel):
    id: int
    name: str
    device_type: str
    primary_ip: str | None
    primary_mac: str | None
    status: str
    last_change: str


class ServiceSummary(BaseModel):
    name: str
    device_count: int
    status: str


class NetworkNode(BaseModel):
    cidr: str
    name: str
    device_count: int
    ip_count: int
    usable_hosts: int
    utilization_percent: float
    vlan: VlanResponse | None = None


class DashboardSummary(BaseModel):
    stats: DashboardStats
    recent_devices: list[RecentDevice]
    services: list[ServiceSummary]
    networks: list[NetworkNode]
    busiest_network: NetworkNode | None = None


class InventoryQualityIssue(BaseModel):
    code: str
    severity: Literal["critical", "warning", "info"]
    resource_type: Literal["device", "ip_address", "network", "vlan"]
    resource_id: int
    resource_name: str
    context: dict[str, str | int] = Field(default_factory=dict)


class InventoryQualityCounts(BaseModel):
    critical: int = 0
    warning: int = 0
    info: int = 0


class InventoryRelationshipSummary(BaseModel):
    device_ip_links: int
    ip_network_links: int
    network_vlan_links: int
    disconnected_devices: int
    unassigned_ips: int


class InventoryQualityReport(BaseModel):
    score: int = Field(ge=0, le=100)
    status: Literal["empty", "critical", "attention", "good", "excellent"]
    records_reviewed: int
    checks_completed: int
    checks_passed: int
    issue_counts: InventoryQualityCounts
    issues_total: int
    issues_truncated: bool
    issues: list[InventoryQualityIssue]
    relationships: InventoryRelationshipSummary
