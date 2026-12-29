# Publication requirements by product type

The entities in the catalogue have required (at creation) and optional fields and fields that are required before publication of the entity. These requirements differ per product type.

This file covers the live `Product`, `DataContract`, `Team`, `Distribution`, and
`DataService` entities. Revision entities are excluded.

The Application integration column is a proposal, not implemented behavior.
The existing Information product and Dataproduct requirements remain unchanged.

* **🟢 Required** means the entity needs the field or relationship; system-generated values
do not need to be supplied by a user.
* **⚪ Optional** means the field may be absent.
* **🔵 Required for publication** means the application checks the field when publishing.

## Product
A product published in the catalog owned by a team. Describes *what* is being published.

**Dataproduct:** A dataproduct is a coherent curated collection of data.

**Information product:** Presents information from one or more dataproducts for a specific purpose, such as a PowerBI dashboard.

**Application integration (proposed):** Describes an integration between applications,
including its lifecycle and an optional link to its documentation. It may only be
published internally.


| Field | Information product | Dataproduct | Application integration (proposed) |
| --- | --- | --- | --- |
| `id` | 🟢 Required (system-generated) | 🟢 Required (system-generated) |🟢 Required (system-generated) |
| `type` | 🟢 Required to identify the product type | 🔵 Required for publication | 🟢 Required to identify the product type |
| `team` | 🟢 Required | 🟢 Required | 🟢 Required |
| `last_updated` | 🟢 Required (system default) | 🟢 Required (system default) | 🟢 Required (system default) |
| `created_at` | 🟢 Required (system-generated) | 🟢 Required (system-generated) | 🟢 Required (system-generated) |
| `lifecycle_status*` | Not applicable | Not applicable | 🟢 Required (defaults to `available`) |
| `publication_status` | 🟢 Required (set to draft on creation) | 🟢 Required (set to draft on creation) | 🟢 Required (set to draft on creation); only `internally_published` is permitted for publication |
| `name` | ⚪ Optional | 🔵 Required for publication | 🔵 Required for publication |
| `description` | ⚪ Optional | 🔵 Required for publication | 🔵 Required for publication |
| `themes` | ⚪ Optional | 🔵 Required for publication | 🔵 Required for publication (optional for candidate) |
| `contact_email` | ⚪ Optional (defaults to the team's contact email) | 🔵 Required for publication (defaults to the team's contact email) | 🔵 Required for publication |
| `refresh_period` | ⚪ Optional | 🔵 Required for publication | Not applicable |
| `language` | ⚪ Optional | 🔵 Required for publication | Not applicable |
| `is_geo` | ⚪ Optional | 🔵 Required for publication | Not applicable |
| `contracts` | ⚪ Optional | 🔵 Required for publication: at least one published contract | 🔵 Required for publication: one published contract |
| `other_identifier` | ⚪ Optional | ⚪ Optional | 🔵 Required for publication (optional for candidate) |
| `owner` | ⚪ Optional (defaults to the team's product owner) | ⚪ Optional (defaults to the team's product owner) | 🔵 Required for publication |
| `services` | ⚪ Optional | ⚪ Optional | 🔵 Required for publication |
| `source_last_updated` | ⚪ Optional | ⚪ Optional |  Not applicable |
| `data_steward` | ⚪ Optional | ⚪ Optional | ⚪ Optional |
| `publication_date` | ⚪ Optional (set on publication) | ⚪ Optional (set on publication) | ⚪ Optional (set on publication) |
| `last_editor` | ⚪ Optional (system default) | ⚪ Optional (system default) | ⚪ Optional (system default) |
| `schema_url` | ⚪ Optional | ⚪ Optional | ⚪ Optional |
| `endorsement` | Not applicable | ⚪ Optional | Not applicable |
| `sources` | ⚪ Optional | ⚪ Optional | ⚪ Optional |
| `sinks` | ⚪ Optional | ⚪ Optional | ⚪ Optional |
| `documentation_url*` | ⚪ Optional | ⚪ Optional | ⚪ Optional |

`lifecycle_status` is an enum with the values `candidate`, `under development`, and
`available`. It describes the integration's lifecycle independently of its publication
status. The new `lifecycle_status` and `documentation_url` fields apply only to
Application integrations.

Other Product field requirements and the use of distributions and services by
Application integrations are not yet specified by this proposal. Their DataContract
field requirements follow those of Information products.

## DataContract
A Datacontract describes *why* (for what purpose) and under what conditions (a subset of) a product is published.

**Dataproduct:** One or more contracts for a (subset) of a dataproduct.

**Information product:** A single contract for the entire product.

**Integration product:** A single contract for the entire product.

| Field | Information product | Dataproduct | Application integration (proposed) |
| --- | --- | --- | --- |
| `id` | 🟢 Required (system-generated) | 🟢 Required (system-generated) | 🟢 Required (system-generated) |
| `product` | 🟢 Required | 🟢 Required | 🟢 Required |
| `last_updated` | 🟢 Required (system default) | 🟢 Required (system default) | 🟢 Required (system default) |
| `created_at` | 🟢 Required (system-generated) | 🟢 Required (system-generated) | 🟢 Required (system-generated) |
| `name` | ⚪ Optional | 🔵 Required for publication | 🔵 Required for publication |
| `purpose` | ⚪ Optional | 🔵 Required for publication | 🔵 Required for publication |
| `privacy_level` | ⚪ Optional | 🔵 Required for publication | 🔵 Required for publication |
| `confidentiality` | ⚪ Optional | 🔵 Required for publication | 🔵 Required for publication |
| `retainment_period` | ⚪ Optional | 🔵 Required for publication | ⚪ Optional |
| `start_date` | ⚪ Optional | 🔵 Required for publication | ⚪ Optional |
| `scopes` | ⚪ Optional | 🔵 Required for publication | ⚪ Optional |
| `publication_status` | ⚪ Optional | ⚪ Optional | ⚪ Optional |
| `publication_date` | ⚪ Optional (set on publication) | ⚪ Optional (set on publication) | ⚪ Optional (set on publication) |
| `last_editor` | ⚪ Optional (system default) | ⚪ Optional (system default) | ⚪ Optional (system default) |
| `tables` | ⚪ Optional | ⚪ Optional | ⚪ Optional |
| `distributions` | ⚪ Optional | ⚪ Optional | ⚪ Optional |
| `schema_url` | ⚪ Optional (derived from product schema and contract scope/table selection) | ⚪ Optional (derived from product schema and contract scope/table selection) | ⚪ Optional (derived from product schema and contract scope/table selection) |

## Shared entities

These requirements are the same for Information products and Dataproducts.

* A **Team** describes *who* is publishing a product and responsible for its maintenance.
* **Distribution** and **Service** describe *where* data can be accessed.
* A **Distribution** describes the *form* in which the data is published. (e.g. a file or API with a certain resolution )
* A **Service** describes *how* the data can be accessed.


| Team | Distribution | DataService |
| --- | --- | --- |
| 🟢 `id` — Required (system-generated) | 🟢 `id` — Required (system-generated) | 🟢 `id` — Required (system-generated) |
| 🟢 `name` — Required | 🟢 `contract` — Required | 🟢 `product` — Required |
| 🟢 `acronym` — Required | ⚪ `access_url` — Optional | ⚪ `type` — Optional |
| 🟢 `po_name` — Required | ⚪ `download_url` — Optional | ⚪ `endpoint_url` — Optional |
| 🟢 `po_email` — Required | ⚪ `format` — Optional | — |
| 🟢 `contact_email` — Required | ⚪ `filename` — Optional | — |
| 🟢 `scope` — Required | ⚪ `type` — Optional | — |
| ⚪ `description` — Optional | ⚪ `refresh_period` — Optional | — |
| ⚪ `products` — Optional (reverse relationship) | ⚪ `crs` — Optional | — |

Distributions belong to contracts, while DataServices belong directly to products;
there is no direct relationship between a Distribution and a DataService.
Distribution `format` accepts `csv`, `docx`, `pdf`, `txt`, `json`, `geojson`, `xlsx`,
`zip`, `shp`, `dgn`, and `gpkg`.

## Publication rules

- **Proposed:** Application integrations may only be internally published; external
  publication is not permitted. `lifecycle_status` is required and defaults to
  `available`; `documentation_url` is optional. No lifecycle-specific publication
  restrictions are proposed.
- For an externally published Dataproduct, the application checks that `name`,
  `description`, `type`, `team`, `language`, `is_geo`, `themes`, `refresh_period`, and
  `contact_email` are not null, and that at least one contract is published. Dataproducts
  cannot be internally published.
- InformationProducts do not have that product-field publication check. Their `type`
  must identify them as InformationProducts; creating a contract also requires a product
  name and type. An InformationProduct can have at most one contract and that contract
  can have at most one distribution.
- A DataContract can be independently published for a Dataproduct only when `name`,
  `purpose`, `confidentiality`, `privacy_level`, `retainment_period`, `start_date`, and
  `scopes` are not null. InformationProduct contracts cannot be independently published.
- The publication checks test for null values; they do not require strings or lists to
  be non-empty. Publication dates are assigned by the application when the status is
  changed to published.
- Product `owner` and `contact_email` are logical values with optional `_owner` and
  `_contact_email` overrides; each falls back to the corresponding Team value.
- `DataContract.schema_url` is derived, not stored. `sinks`, `services`, `contracts`,
  `distributions`, and `products` are reverse relationships.
