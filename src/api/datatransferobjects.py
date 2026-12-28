import base64
import binascii
from collections.abc import Sequence
from datetime import date, datetime
from typing import TYPE_CHECKING, Literal, overload

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from domain.base import BaseObject
from domain.product import enums, objects
from domain.team import Team as DomainTeam

if TYPE_CHECKING:
    from beheeromgeving.models import DataContract as ORMDataContract
    from beheeromgeving.models import Product as ORMProduct


@overload
def to_response_object(obj: Sequence[BaseObject], dto_type: str | None = None) -> list[dict]: ...


@overload
def to_response_object(obj: BaseObject, dto_type: str | None = None) -> dict: ...


def to_response_object(
    obj: BaseObject | Sequence[BaseObject], dto_type: str | None = None
) -> dict | list[dict]:
    if not isinstance(obj, BaseObject):
        return [to_dto(el, dto_type=dto_type or "list").model_dump() for el in obj]
    return to_dto(obj, dto_type=dto_type or "detail").model_dump()


def to_dto(domain_object: BaseObject, dto_type: str = "detail") -> BaseModel:
    OBJECT_MAPPING: dict[type[BaseObject], dict[str, type[BaseModel]]] = {
        DomainTeam: {
            "detail": Team,
            "list": TeamList,
            "me": TeamList,
        },
        objects.DataContract: {
            "detail": DataContract,
            "list": DataContractList,
        },
        objects.Product: {
            "detail": ProductDetail,
            "list": ProductList,
            "me": MyProduct,
        },
        objects.DataService: {
            "detail": DataService,
            "list": DataService,
        },
        objects.Distribution: {
            "detail": Distribution,
            "list": Distribution,
        },
    }
    dto_model = OBJECT_MAPPING[type(domain_object)][dto_type]
    return dto_model.model_validate(domain_object)


class ModelMixin:
    model_config = ConfigDict(from_attributes=True)

    @field_validator("sources", "sinks", "team", mode="before", check_fields=False)
    def cast_to_id(cls, v: object):
        if isinstance(v, objects.AllObjects):
            return v.id
        return v


class IdMixin:
    """A mixin class that only adds a mandatory id field."""

    id: int


class TeamCreate(ModelMixin, BaseModel):
    """Create view of the team"""

    description: str | None = None
    name: str
    acronym: str
    po_name: str
    po_email: EmailStr | Literal[""]
    contact_email: EmailStr | Literal[""]
    scope: str


class Team(IdMixin, ModelMixin, BaseModel):
    """Team Detail view"""

    description: str | None = None
    name: str
    acronym: str
    po_name: str
    contact_email: EmailStr | Literal[""]
    scope: str


class TeamPartial(ModelMixin, BaseModel):
    """Strictly used for partial updates."""

    name: str | None = None
    description: str | None = None
    acronym: str | None = None
    po_name: str | None = None
    po_email: EmailStr | Literal[""] | None = None
    contact_email: EmailStr | Literal[""] | None = None
    scope: str | None = None


class TeamList(ModelMixin, BaseModel):
    id: int
    name: str
    acronym: str
    product_count: int


class DataServiceCreateOrUpdate(ModelMixin, BaseModel):
    type: enums.DataServiceType | None = None
    endpoint_url: str | None = None


class DataService(IdMixin, DataServiceCreateOrUpdate):
    """DataService detail view"""

    has_revision: bool = False
    revision_url: str | None = None


class RefreshPeriod(ModelMixin, BaseModel):
    frequency: int
    unit: enums.TimeUnit


class SetState(ModelMixin, BaseModel):
    publication_status: enums.PublicationStatus


class DistributionCreateOrUpdate(ModelMixin, BaseModel):
    access_url: str | None = None
    download_url: str | None = None
    format: enums.FileFormatType | None = None
    filename: str | None = None
    type: enums.DistributionType | None = None
    refresh_period: RefreshPeriod | None = None  # Hoort volgens DCAT op Dataset
    crs: list[enums.CoordRefSystem] | None = None

    @field_validator("filename")
    def validate_filename_extension(cls, value: str) -> str | None:
        """Check if the filename has an extension equal to one of the accepted formats"""

        extensions = tuple(f".{format_type.value}" for format_type in enums.FileFormatType)

        if value is not None and not value.lower().endswith(extensions):
            raise ValueError(
                f"Filename must end with one of the following extensions: {', '.join(extensions)}"
            )
        return value


class Distribution(IdMixin, DistributionCreateOrUpdate):
    """Distribution detail view"""

    has_revision: bool = False
    revision_url: str | None = None


class DistributionDraft(DistributionCreateOrUpdate):
    id: int | None = None


class DataContractList(ModelMixin, BaseModel):
    id: int
    publication_status: enums.PublicationStatus | None = None
    name: str | None = None
    confidentiality: enums.ConfidentialityLevel | None = None


class DataContractCreateOrUpdate(ModelMixin, BaseModel):
    purpose: str | None = None
    name: str | None = None
    privacy_level: enums.PrivacyLevel | None = None
    scopes: list[str] | None = None
    confidentiality: enums.ConfidentialityLevel | None = None
    start_date: date | None = None
    retainment_period: int | None = Field(default=None, ge=0)
    tables: list[str] | None = None

    @field_validator("purpose")
    def decode_base64_purpose(cls, v) -> str | None:
        """If the purpose is base64 encoded, decode it. Otherwise, return it as is."""
        if v is not None:
            try:
                return str(base64.b64decode(v.encode("utf-8"), validate=True), encoding="utf-8")
            except binascii.Error, ValueError:
                return v
        return v


class DataContract(IdMixin, DataContractCreateOrUpdate):
    """DataContract detail view"""

    has_revision: bool = False
    revision_url: str | None = None
    last_updated: datetime | None = None
    publication_status: enums.PublicationStatus
    publication_date: datetime | None = None
    distributions: list[Distribution] | None = None
    missing_fields: list[str] | None = None
    schema_url: str | None = None


class MyContract(ModelMixin, BaseModel):
    id: int
    name: str | None = None
    privacy_level: enums.PrivacyLevel | None = None
    confidentiality: enums.ConfidentialityLevel | None = None
    last_updated: datetime | None = None
    publication_status: enums.PublicationStatus | None = None
    has_revision: bool = False
    revision_url: str | None = None

    @classmethod
    def from_django(cls, contract: ORMDataContract) -> MyContract:
        return cls(
            id=contract.pk,
            name=contract.name,
            privacy_level=contract.privacy_level,
            confidentiality=contract.confidentiality,
            last_updated=contract.last_updated,
            publication_status=contract.publication_status,
            has_revision=hasattr(contract, "revision"),
        )


class MyProduct(ModelMixin, BaseModel):
    team_id: int
    id: int
    name: str | None = None
    other_identifier: str | None = None
    type: enums.ProductType | None = None
    last_updated: datetime | None = None
    created_at: datetime | None = None
    source_last_updated: datetime | None = None
    publication_status: enums.PublicationStatus | None = None
    has_revision: bool = False
    revision_url: str | None = None
    contracts: list[MyContract]

    @classmethod
    def from_django(cls, product: ORMProduct) -> MyProduct:
        return cls(
            id=product.pk,
            team_id=product.team.pk,
            name=product.name,
            other_identifier=product.other_identifier,
            type=product.type,
            last_updated=product.last_updated,
            created_at=product.created_at,
            source_last_updated=product.source_last_updated,
            publication_status=product.publication_status,
            has_revision=hasattr(product, "revision"),
            contracts=[MyContract.from_django(c) for c in product.contracts.order_by("id")],
        )


class ProductCreate(ModelMixin, BaseModel):
    team_id: int
    name: str | None = Field(None, min_length=2)
    description: str | None = None
    other_identifier: str | None = None
    language: enums.Language | None = None
    is_geo: bool | None = None
    schema_url: str | None = None
    type: enums.ProductType | None = None
    contracts: list[DataContract] | None = None
    themes: list[enums.Theme] | None = None
    source_last_updated: datetime | None = None
    refresh_period: RefreshPeriod | None = None
    owner: str | None = None
    contact_email: EmailStr | Literal[""] | None = None
    data_steward: EmailStr | Literal[""] | None = None
    services: list[DataService] | None = None
    endorsement: enums.EndorsementLevel | None = None
    access_url: str | None = None
    sources: list[int] | None = None
    sinks: list[int] | None = None

    @field_validator("description")
    def decode_base64_description(cls, v) -> str | None:
        """If the description is base64 encoded, decode it. Otherwise, return it as is."""
        if v is not None:
            try:
                return str(base64.b64decode(v.encode("utf-8"), validate=True), encoding="utf-8")
            except binascii.Error, ValueError:
                return v
        return v

    @model_validator(mode="after")
    def validate_access_url(self):
        if self.access_url and self.type == enums.ProductType.DATAPRODUCT:
            raise ValueError(
                "access_url is only allowed when the product is an information product."
            )
        return self


class ProductDetail(IdMixin, ProductCreate):
    """Product detail view"""

    has_revision: bool = False
    revision_url: str | None = None
    last_updated: datetime | None = None
    created_at: datetime | None = None
    publication_status: enums.PublicationStatus
    publication_date: datetime | None = None
    missing_fields: list[str] | None = None
    summary: dict[str, list[str]] = Field(default_factory=dict)


class ProductUpdate(ModelMixin, BaseModel):
    """Used for partial update"""

    team_id: int | None = None
    name: str | None = Field(None, min_length=2)
    description: str | None = None
    other_identifier: str | None = None
    language: enums.Language | None = None
    is_geo: bool | None = None
    schema_url: str | None = None
    type: enums.ProductType | None = None
    contracts: list[DataContract] | None = None
    themes: list[enums.Theme] | None = None
    source_last_updated: datetime | None = None
    refresh_period: RefreshPeriod | None = None
    owner: str | None = None
    contact_email: EmailStr | Literal[""] | None = None
    data_steward: EmailStr | Literal[""] | None = None
    endorsement: enums.EndorsementLevel | None = None
    access_url: str | None = None
    sources: list[int] | None = None
    sinks: list[int] | None = None

    @field_validator("description")
    def decode_base64_description(cls, v) -> str | None:
        """If the description is base64 encoded, decode it. Otherwise, return it as is."""
        if v is not None:
            try:
                return str(base64.b64decode(v.encode("utf-8"), validate=True), encoding="utf-8")
            except binascii.Error, ValueError:
                return v
        return v

    @model_validator(mode="after")
    def validate_access_url(self):
        if self.access_url and self.type == enums.ProductType.DATAPRODUCT:
            raise ValueError(
                "access_url is only allowed when the product is an information product."
            )
        return self


class ProductList(ModelMixin, BaseModel):
    id: int
    name: str | None = Field(None, min_length=2)
    description: str | None = None
    other_identifier: str | None = None
    type: enums.ProductType | None = None
    owner: str | None = None
    themes: list[enums.Theme] | None = None
    last_updated: datetime | None = None
    created_at: datetime | None = None
    source_last_updated: datetime | None = None
    language: enums.Language | None = None
    summary: dict[str, list[str]] | None = None
    is_geo: bool | None = None
    schema_url: str | None = None
    publication_status: enums.PublicationStatus | None
    contract_count: int
    team_id: int
    endorsement: enums.EndorsementLevel | None = None

    @classmethod
    def _build_summary(cls, services, distributions) -> dict[str, list[str]]:
        service_types = sorted(
            {
                enums.DataServiceType(service.type).name
                for service in services
                if service.type is not None
            }
        )

        availability = set()
        if service_types:
            availability.add("API")
        file_formats = set()
        for distribution in distributions:
            if distribution.type is None:
                continue

            availability.add(enums.DistributionType(distribution.type).name)
            if distribution.type == enums.DistributionType.FILE.value and distribution.format:
                file_formats.add(distribution.format.strip().upper())

        return {
            "availability": sorted(availability),
            "service_types": service_types,
            "file_formats": sorted(file_formats),
        }

    @classmethod
    def from_django(cls, product: ORMProduct) -> ProductList:
        return cls(
            id=product.pk,
            name=product.name,
            description=product.description,
            other_identifier=product.other_identifier,
            type=product.type,
            owner=product.owner,
            themes=product.themes,
            last_updated=product.last_updated,
            created_at=product.created_at,
            source_last_updated=product.source_last_updated,
            language=product.language,
            is_geo=product.is_geo,
            schema_url=product.schema_url,
            publication_status=product.publication_status,
            contract_count=product.contracts.filter(
                publication_status=enums.PublicationStatus.PUBLISHED.value
            ).count(),
            team_id=product.team.pk,
            endorsement=product.endorsement,
            summary=cls._build_summary(
                services=product.services.all(),
                distributions=[
                    distribution
                    for contract in product.contracts.all()
                    for distribution in contract.distributions.all()
                ],
            ),
        )


class PaginatedResponse[T](BaseModel):
    count: int
    next: str | None
    previous: str | None
    results: list[T]


class MeDetail(BaseModel):
    """Used for openapi spec"""

    teams: list[Team]
    products: PaginatedResponse[MyProduct]


class TeamQueryParams(BaseModel):
    has_published_products: bool | None = None


class ProductQueryParams(BaseModel):
    name: str | None = None
    team: list[int] | None = None
    theme: list[enums.Theme] | None = None
    type: list[enums.DistributionType] | None = None
    product_type: enums.ProductType | None = None
    confidentiality: list[enums.ConfidentialityLevel] | None = None
    publication_status: enums.PublicationStatus | Literal["*"] = enums.PublicationStatus.PUBLISHED
    language: list[enums.Language] | None = None
    order: tuple[str, bool] | None = None
    query: str | None = Field(alias="q", default=None)
    fields: list[str] | None = None
    is_geo: bool | None = None
    has_schema_url: bool | None = None

    @field_validator("theme", mode="before")
    def validate_themes(cls, raw):
        return raw.split(",")

    @field_validator("confidentiality", mode="before")
    def validate_confidentiality(cls, raw):
        return raw.split(",")

    @field_validator("language", mode="before")
    def validate_language(cls, raw):
        return raw.split(",")

    @field_validator("team", mode="before")
    def validate_team(cls, raw):
        return raw.split(",")

    @field_validator("type", mode="before")
    def validate_type(cls, raw):
        return raw.split(",")

    @field_validator("order", mode="before")
    def validate_order(cls, raw):
        reversed = raw.startswith("-")
        if reversed:
            return raw[1:], reversed
        else:
            return raw, reversed

    @field_validator("fields", mode="before")
    def validate_fields(cls, raw):
        if raw == "*":
            return None
        return ["id"] + raw.split(",")

    @property
    def filter(self) -> dict:
        result = {}
        for attr, lookup in {
            "team": "team_id__in",
            "theme": "themes__overlap",
            "type": "contracts__distributions__type__in",
            "product_type": "type",
            "confidentiality": "contracts__confidentiality__in",
            "language": "language__in",
            "publication_status": "publication_status",
            "is_geo": "is_geo",
        }.items():
            attr_value = getattr(self, attr)
            if attr_value is not None and attr_value != "*":
                result[lookup] = attr_value
        return result

    @property
    def exclude(self) -> dict:
        if self.has_schema_url is True:
            return {"schema_url__exact": ""}
        elif self.has_schema_url is False:
            return {"schema_url__regex": r"schema"}
        return {}
