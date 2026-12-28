"""
Tests for the views.

NB: Since the services are instantiated outside the viewsets, they will need to be
refreshed if objects are created or altered outside the regular flow (i.e. directly through the
django ORM models). This is done in the api_client fixture, so any time a orm_* fixture is used,
the api_client or client_with_token fixtures need to be the last one.
"""

import base64
from datetime import UTC, datetime

import pytest
from django.conf import settings

from beheeromgeving.models import (
    DataContract,
    DataContractRevision,
    Product,
    ProductRevision,
    Team,
)


@pytest.mark.django_db
def test_health(api_client):
    response = api_client.get("/pulse")
    assert response.status_code == 200
    assert response.data == {"status": "OK"}


@pytest.mark.django_db
class TestViews:
    @pytest.mark.parametrize(
        "path",
        [
            "/products/1337",
            "/products/1337/contracts",
            "/products/1337/contracts/1337",
            "/products/1337/services",
            "/products/1337/services/1337",
            "/teams/1337",
        ],
    )
    def test_404(self, api_client, path):
        response = api_client.get(path)
        assert response.status_code == 404

    def test_teams_list(self, orm_team, api_client):
        response = api_client.get("/teams")
        assert response.status_code == 200
        assert response.data[0]["acronym"] == "DADI"
        assert response.data[0]["product_count"] == 0
        assert response.data[0].get("po_email") is None

    @pytest.mark.parametrize("value", ["true", "1", "yes"])
    def test_teams_list_filter_has_published_products_true(
        self, orm_team, orm_other_team, orm_product, api_client, value
    ):
        response = api_client.get(f"/teams?has_published_products={value}")
        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]["id"] == orm_team.id
        assert response.data[0]["product_count"] == 1

    @pytest.mark.parametrize("value", ["false", "0", "no"])
    def test_teams_list_filter_has_published_products_false(
        self, orm_team, orm_other_team, orm_product, api_client, value
    ):
        response = api_client.get(f"/teams?has_published_products={value}")
        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]["id"] == orm_other_team.id
        assert response.data[0]["product_count"] == 0

    def test_teams_list_filter_has_published_products_invalid(self, orm_team, api_client):
        response = api_client.get("/teams?has_published_products=notabool")
        assert response.status_code == 400

    def test_teams_detail(self, orm_team, api_client):
        response = api_client.get(f"/teams/{orm_team.id}")
        assert response.status_code == 200
        assert response.data["acronym"] == "DADI"

    def test_teams_create_by_admin(self, client_with_token):
        response = client_with_token([settings.ADMIN_ROLE_NAME]).post(
            "/teams",
            data={
                "name": "Basis- en Kernregistratie",
                "description": "Beschrijving",
                "acronym": "BENK",
                "po_name": "Iemand",
                "po_email": "iemand@amsterdam.nl",
                "contact_email": "benk@amsterdam.nl",
                "scope": "scope_benk",
            },
        )
        assert response.status_code == 201
        result = client_with_token().get(f"/teams/{response.data}")
        assert result.data["acronym"] == "BENK"

    def test_teams_create_unauthorized(self, client_with_token):
        response = client_with_token(["some_unauthorized_scope"]).post(
            "/teams",
            data={
                "name": "Basis- en Kernregistratie",
                "description": "Beschrijving",
                "acronym": "BENK",
                "po_name": "Iemand",
                "po_email": "iemand@amsterdam.nl",
                "contact_email": "benk@amsterdam.nl",
                "scope": "scope_benk",
            },
        )
        assert response.status_code == 403
        # No team created
        result = client_with_token([]).get("/teams")
        assert len(result.data) == 0

    def test_teams_update(self, orm_team, client_with_token):
        response = client_with_token([settings.ADMIN_ROLE_NAME]).patch(
            f"/teams/{orm_team.id}",
            data={
                "po_name": "Iemand Anders",
            },
        )
        assert response.status_code == 200

        orm_team.refresh_from_db()
        assert orm_team.po_name == "Iemand Anders"

    def test_teams_delete_by_admin(self, orm_team, client_with_token):
        response = client_with_token([settings.ADMIN_ROLE_NAME]).delete(f"/teams/{orm_team.id}")
        assert response.status_code == 204
        assert Team.objects.count() == 0

    def test_teams_delete_unauthorized(self, orm_team, client_with_token):
        response = client_with_token(["some_unauthorized_scope"]).delete(f"/teams/{orm_team.id}")
        assert response.status_code == 403
        assert Team.objects.count() == 1

    def test_products_list(self, orm_product, api_client):
        orm_product.endorsement = "P"
        orm_product.save(update_fields=["endorsement"])

        response = api_client.get("/products")
        assert response.status_code == 200
        product = response.data["results"][0]
        assert product["name"] == orm_product.name
        assert product["endorsement"] == orm_product.endorsement
        assert product["created_at"] == orm_product.created_at
        assert product["summary"] == {
            "availability": ["API", "DASHBOARD", "FILE"],
            "service_types": ["REST"],
            "file_formats": ["CSV"],
        }
        for key in [
            "description",
            "language",
            "owner",
            "type",
            "themes",
            "last_updated",
            "created_at",
            "team_id",
            "is_geo",
            "schema_url",
            "contract_count",
            "publication_status",
            "endorsement",
        ]:
            assert key in product

    @pytest.mark.parametrize(
        "query_string,expected",
        [
            ("", ("http://testserver/products?page=2", None, 10)),
            (
                "?page=2",
                ("http://testserver/products?page=3", "http://testserver/products", 10),
            ),
            ("?page=3", (None, "http://testserver/products?page=2", 6)),
            (
                "?pagesize=13",
                ("http://testserver/products?page=2&pagesize=13", None, 13),
            ),
            (
                "?pagesize=13&page=2",
                (None, "http://testserver/products?pagesize=13", 13),
            ),
            ("?pagesize=50", (None, None, 26)),
        ],
    )
    def test_products_list_pagination(self, many_orm_products, api_client, query_string, expected):
        response = api_client.get(f"/products{query_string}")
        assert response.status_code == 200
        assert response.data["count"] == 26
        assert response.data["next"] == expected[0]
        assert response.data["previous"] == expected[1]
        assert len(response.data["results"]) == expected[2]

    def test_products_list_pagination_invalid_page(self, many_orm_products, api_client):
        response = api_client.get("/products?page=5")
        assert response.status_code == 404
        assert response.data == "Page not found: 5. Page must be between 1 and 3 (inclusive)."

    def test_products_list_omits_non_published_by_default(
        self, many_orm_products, non_published_products, api_client
    ):
        """
        Ensure that non-published products are not shown in the list view.
        """
        response = api_client.get("/products")
        assert response.status_code == 200
        assert response.data["count"] == 26

    def test_products_list_cannot_filter_on_publication_status(
        self, many_orm_products, non_published_products, api_client
    ):
        """
        Ensure that the list view cannot filter on publication_status draft.
        """
        response = api_client.get("/products?publication_status=D")
        assert response.status_code == 200
        assert response.data["count"] == 26

    def test_product_list_does_not_show_draft_products(self, orm_draft_product, api_client):
        response = api_client.get("/products")
        assert response.status_code == 200
        assert response.data["count"] == 0

    def test_product_list_does_not_count_non_pubished_contracts(self, orm_product, api_client):
        response = api_client.get("/products")
        assert response.status_code == 200
        assert response.data["count"] == 1
        assert response.data["results"][0]["contract_count"] == 1

    def test_product_list_query_by_name(self, orm_product, api_client):
        """Assert we can query the products based on name.

        This name can be snakecased with a version suffix."""
        response = api_client.get("/products?name=bomen")
        assert response.status_code == 200
        product = response.data
        assert product["name"] == orm_product.name
        # check a property that is only in detail view, as this should return a ProductDetail.
        assert product["contact_email"] == orm_product.contact_email

    def test_product_list_shows_internal_products_for_employee(
        self, many_orm_information_products, client_with_token
    ):
        response = client_with_token([settings.EMPLOYEE_ROLE_NAME]).get("/products")
        assert response.status_code == 200
        assert response.data["count"] == len(many_orm_information_products)

    def test_product_list_hides_internal_products_for_non_employee(
        self, many_orm_information_products, api_client
    ):
        response = api_client.get("/products")
        assert response.status_code == 200
        assert response.data["count"] == 0

    def test_product_list_query_by_name_404(self, api_client, orm_product):
        """Assert query by name returns 404 when we cannot find the product."""
        response = api_client.get("/products?name=fietspaaltjes_v1")
        assert response.status_code == 404
        assert response.data == "Product with name fietspaaltjes_v1 does not exist."

    def test_product_list_query_by_name_draft_non_team_404(self, api_client, orm_draft_product):
        response = api_client.get("/products?name=bomen")  # product doesn't exist
        assert response.status_code == 404

    def test_product_list_query_by_name_draft_team_200(
        self, orm_draft_product, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).get("/products?name=bomen draft")
        assert response.status_code == 200
        assert response.data["name"] == orm_draft_product.name

    def test_product_list_query_matches_product_name(self, orm_product, orm_product2, api_client):
        """Assert that we can query the products on product name."""
        response = api_client.get("/products?q=fietspaaltjes")
        assert response.status_code == 200
        # only product2 is returned
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["name"] == orm_product2.name

    def test_product_list_query_and_filter_matches(self, orm_product, orm_product2, api_client):
        """Assert that we can query and filter products."""
        response = api_client.get(f"/products?q=fietspaaltjes&team={orm_product2.team.id}")
        assert response.status_code == 200
        # only product2 is returned
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["name"] == orm_product2.name

    def test_product_list_query_and_filter_do_not_match(
        self, orm_product, orm_product2, api_client
    ):
        """Assert that no products return when there are no query and filter matches."""
        response = api_client.get(f"/products?q=fietspaaltjes&team={orm_product.team.id}")
        assert response.status_code == 200
        # no product is returned
        assert len(response.data["results"]) == 0

    def test_product_list_filter_matches_team_name(self, orm_product, orm_product2, api_client):
        """Assert that we can filter the products on team id."""
        response = api_client.get(f"/products?team={orm_product.team.id}")
        assert response.status_code == 200

        # only product1 is returned
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["team_id"] == orm_product.team.id

    def test_product_list_filter_matches_team_multiple(
        self, orm_product, orm_product2, api_client
    ):
        """Assert that we can filter the products on team id."""
        response = api_client.get(f"/products?team={orm_product.team.id},{orm_product2.team.id}")
        assert response.status_code == 200

        # both products are returned
        assert len(response.data["results"]) == 2

    def test_product_list_filter_matches_theme(self, orm_product, orm_product2, api_client):
        """Assert that we can filter the products on theme."""
        response = api_client.get("/products?theme=MI")
        assert response.status_code == 200
        # only product2 is returned
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["themes"] == orm_product2.themes

    def test_product_list_filter_matches_themes(self, orm_product, orm_product2, api_client):
        """Assert that we can filter the products on multiple themes."""
        response = api_client.get("/products?theme=NM,MI")
        assert response.status_code == 200
        # both products are returned
        assert len(response.data["results"]) == 2
        assert response.data["results"][0]["themes"] == orm_product.themes
        assert response.data["results"][1]["themes"] == orm_product2.themes

    @pytest.mark.parametrize("type", ["D", "I"])
    def test_product_list_filter_matches_product_type(self, many_orm_products, api_client, type):
        """Assert that we can filter the products on product type."""
        response = api_client.get(f"/products?product_type={type}")
        assert response.status_code == 200
        assert response.data["count"] == 13
        for result in response.data["results"]:
            assert result["type"] == type

    def test_product_list_filter_matches_confidentiality(
        self, orm_product, orm_product2, api_client
    ):
        """Assert that we can filter the contracts on confidentiality."""
        response = api_client.get("/products?confidentiality=I")
        assert response.status_code == 200
        # only product1 is returned
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["name"] == orm_product.name

    def test_product_list_filter_matches_confidentiality_multiple(
        self, orm_product, orm_product2, api_client
    ):
        """Assert that we can filter the contracts on multiple confidentiality levels."""
        response = api_client.get("/products?confidentiality=I,V")
        assert response.status_code == 200
        # both products are returned
        assert len(response.data["results"]) == 2

    def test_product_list_filter_matches_type(self, orm_product, orm_product2, api_client):
        """Assert that we can filter the products on distribution type."""
        response = api_client.get("/products?type=D")
        assert response.status_code == 200
        # only product1 is returned
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["name"] == orm_product.name

    def test_product_list_filter_matches_type_multiple(
        self, orm_product, orm_product2, api_client
    ):
        """Assert that we can filter the products on distribution type."""
        response = api_client.get("/products?type=F,D")
        assert response.status_code == 200
        # both products are returned
        assert len(response.data["results"]) == 2

    def test_product_list_filter_matches_language(self, orm_product, orm_product2, api_client):
        """Assert that we can filter the products on language."""
        response = api_client.get("/products?language=NL")
        assert response.status_code == 200
        # only product1 is returned
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["name"] == orm_product.name

    def test_product_list_filter_matches_language_multiple(
        self, orm_product, orm_product2, api_client
    ):
        """Assert that we can filter the products on multiple languages."""
        response = api_client.get("/products?language=NL,EN")
        assert response.status_code == 200
        # both products are returned
        assert len(response.data["results"]) == 2

    @pytest.mark.parametrize(
        "order,expected_name",
        [
            ("-name", "naam z"),
            ("name", "naam a"),
            ("last_updated", "naam m"),  # m has the earliest update date
            ("-last_updated", "naam n"),  # n has the lastest update date
            ("created_at", "naam m"),  # m has the earliest creation date
            ("-created_at", "naam n"),  # n has the latest creation date
        ],
    )
    def test_product_list_order(self, many_orm_products, api_client, order, expected_name):
        response = api_client.get(f"/products?order={order}")
        assert response.status_code == 200
        assert response.data["results"][0]["name"] == expected_name

    def test_product_list_filter_matches_is_geo(self, orm_product, orm_product2, api_client):
        """Assert that we can filter the products on is_geo."""
        response = api_client.get("/products?is_geo=False")
        assert response.status_code == 200
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["name"] == orm_product2.name

    def test_product_list_filter_does_not_match_is_geo(
        self, orm_product, orm_product2, api_client
    ):
        """Assert that we can filter the products on is_geo."""
        response = api_client.get("/products?is_geo=True")
        assert response.status_code == 200
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["name"] == orm_product.name

    def test_product_list_filter_matches_has_schema_url(
        self, orm_product2, orm_product, api_client
    ):
        """Assert that we can filter the products on has_schema_url."""
        response = api_client.get("/products?has_schema_url=True")
        assert response.status_code == 200
        # only product2 is returned
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["name"] == orm_product2.name

    def test_product_list_filter_does_not_have_schema_url(
        self, orm_product, orm_product2, api_client
    ):
        """Assert that we can filter the products on has_schema_url."""
        response = api_client.get("/products?has_schema_url=False")
        assert response.status_code == 200
        # only product1 is returned
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["name"] == orm_product.name

    def test_product_list_filter_matches_multiple_filter_params(
        self, orm_product, orm_product2, api_client
    ):
        """Assert that we can filter on multiple parameters in no particular order."""
        response = api_client.get(f"/products?confidentiality=I&team={orm_product.team.id}&type=F")
        assert response.status_code == 200
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["name"] == orm_product.name

    def test_product_list_no_filter_matches(self, orm_product, orm_product2, api_client):
        """Return status code 200 if no results return when filtered on."""
        response = api_client.get(f"/products?confidentiality=I&team={orm_product.team.id}&type=R")

        assert response.status_code == 200

    def test_product_list_non_existing_team_filter(self, orm_product, orm_product2, api_client):
        """Assert filter by team id returns empty results when we cannot find the team."""
        response = api_client.get("/products?team=0")

        assert response.status_code == 200
        assert len(response.data["results"]) == 0

    def test_product_list_query_matches_product_description(
        self, orm_product, orm_product2, api_client
    ):
        """Assert that we can query the products on product description."""
        response = api_client.get("/products?q=weg")
        assert response.status_code == 200
        # only product2 is returned
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["name"] == orm_product2.name

    def test_product_list_query_matches_contract_name(self, orm_product, orm_product2, api_client):
        """Assert that we can query the products on contract name."""
        response = api_client.get("/products?q=fietspaaltjes")
        assert response.status_code == 200
        # only product2 is returned
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["name"] == orm_product2.name

    def test_product_list_query_matches_contract_description(
        self, orm_product, orm_product2, api_client
    ):
        """Assert that we can query the products on contract description."""
        response = api_client.get("/products?q=fietspaden")
        assert response.status_code == 200
        # only product2 is returned
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["name"] == orm_product2.name

    def test_product_list_query_matches_some_words(self, orm_product, orm_product2, api_client):
        """Assert that a query matches on one or more words rather than all words."""
        response = api_client.get("/products?q=fietspaaltjes bomen")
        assert response.status_code == 200
        # both are returned
        assert len(response.data["results"]) == 2

    def test_product_list_query_orders_by_no_of_occurences(
        self, orm_product, orm_product2, api_client
    ):
        """Assert that the query result is ordered by number of occurences."""
        response = api_client.get("/products?q=fietspaaltjes fietspaden bomen")
        assert response.status_code == 200
        # both are returned
        assert len(response.data["results"]) == 2
        assert (
            response.data["results"][0]["id"] == orm_product2.id
        )  # fietspaaltjes, fietspaden; count: 2
        assert response.data["results"][1]["id"] == orm_product.id  # bomen; count: 1

    def test_product_list_fields_parameter(self, orm_product, api_client):
        response = api_client.get("/products?fields=name,other_identifier")
        assert response.status_code == 200
        for product in response.data["results"]:
            # id is always included.
            assert set(product.keys()) == {"id", "name", "other_identifier"}

    def test_product_list_fields_parameter_all(self, orm_product, api_client):
        response = api_client.get("/products?fields=*")
        assert response.status_code == 200
        for product in response.data["results"]:
            assert set(product.keys()) == {
                "id",
                "name",
                "description",
                "language",
                "owner",
                "type",
                "themes",
                "last_updated",
                "created_at",
                "source_last_updated",
                "team_id",
                "is_geo",
                "schema_url",
                "contract_count",
                "publication_status",
                "other_identifier",
                "summary",
                "endorsement",
            }

    def test_product_list_fields_parameter_invalid_field_ignored(self, orm_product, api_client):
        response = api_client.get("/products?fields=name,invalid_field")
        assert response.status_code == 200
        for product in response.data["results"]:
            # id is always included.
            assert set(product.keys()) == {"id", "name"}

    def test_product_detail_does_not_show_draft_product(self, orm_draft_product, api_client):
        response = api_client.get(f"/products/{orm_draft_product.id}")
        assert response.status_code == 401

    def test_product_detail_omits_non_published_contracts_when_not_logged_in(
        self, orm_product, api_client
    ):
        response = api_client.get(f"/products/{orm_product.id}")
        assert response.status_code == 200
        assert len(response.data["contracts"]) == 1

    def test_product_detail(self, orm_product, api_client):
        response = api_client.get(f"/products/{orm_product.id}")
        assert response.status_code == 200
        assert response.data["name"] == orm_product.name
        assert response.data["created_at"] == orm_product.created_at
        assert response.data["missing_fields"] == []

    def test_product_detail_shows_internal_product_for_employee(
        self, many_orm_information_products, client_with_token
    ):
        product_id = many_orm_information_products[0].id
        response = client_with_token([settings.EMPLOYEE_ROLE_NAME]).get(f"/products/{product_id}")
        assert response.status_code == 200
        assert response.data["name"] == many_orm_information_products[0].name

    def test_product_detail_shows_internal_product_for_team_member(
        self, orm_information_product, client_with_token
    ):
        response = client_with_token([orm_information_product.team.scope]).get(
            f"/products/{orm_information_product.id}"
        )
        assert response.status_code == 200
        assert response.data["name"] == orm_information_product.name

    def test_product_detail_requires_token_for_internal_product(
        self, many_orm_information_products, api_client
    ):
        product_id = many_orm_information_products[0].id
        response = api_client.get(f"/products/{product_id}")
        assert response.status_code == 401

    def test_product_detail_forbidden_for_internal_product_when_logged_in_with_wrong_scope(
        self, many_orm_information_products, client_with_token
    ):
        product_id = many_orm_information_products[0].id
        response = client_with_token(["some_scope"]).get(f"/products/{product_id}")
        assert response.status_code == 403

    def test_employee_can_access_published_product(self, orm_product, client_with_token):
        response = client_with_token([settings.EMPLOYEE_ROLE_NAME]).get(
            f"/products/{orm_product.id}"
        )
        assert response.status_code == 200
        assert response.data["id"] == orm_product.id
        assert response.data["publication_status"] == "P"

    def test_employee_cannot_see_unpublished_contracts_under_internally_published_product(
        self, orm_team, client_with_token
    ):
        internal_product = Product.objects.create(
            name="Interne bomen",
            description="intern product",
            team=orm_team,
            data_steward="intern@amsterdam.nl",
            language="NL",
            is_geo=True,
            schema_url="",
            type="I",
            themes=["NM"],
            refresh_period="3.MONTH",
            publication_status="I",
        )

        DataContract.objects.create(
            product=internal_product,
            publication_status="D",
            purpose="concept",
            name="draft contract",
            privacy_level="NPI",
            scopes=["intern"],
            confidentiality="I",
            start_date="2025-01-01",
            retainment_period=12,
        )
        DataContract.objects.create(
            product=internal_product,
            publication_status="P",
            publication_date=datetime(2024, 1, 1, tzinfo=UTC),
            purpose="gepubliceerd",
            name="published contract",
            privacy_level="NPI",
            scopes=["intern"],
            confidentiality="I",
            start_date="2025-01-01",
            retainment_period=12,
        )
        internal_contract = DataContract.objects.create(
            product=internal_product,
            publication_status="I",
            publication_date=datetime(2024, 1, 1, tzinfo=UTC),
            purpose="intern gepubliceerd",
            name="internal contract",
            privacy_level="NPI",
            scopes=["intern"],
            confidentiality="I",
            start_date="2025-01-01",
            retainment_period=12,
        )

        response = client_with_token([settings.EMPLOYEE_ROLE_NAME]).get(
            f"/products/{internal_product.pk}/contracts"
        )

        assert response.status_code == 200
        assert len(response.data) == 2
        assert {contract["publication_status"] for contract in response.data} == {"P", "I"}
        assert internal_contract.pk in {contract["id"] for contract in response.data}

    def test_anonymous_user_cannot_see_internally_published_contracts_under_published_product(
        self, orm_product, api_client
    ):
        internal_contract = DataContract.objects.create(
            product=orm_product,
            name="intern contract",
            publication_status="I",
            publication_date=datetime(2024, 1, 1, tzinfo=UTC),
        )

        response = api_client.get(f"/products/{orm_product.id}/contracts")
        assert response.status_code == 200
        assert all(contract["publication_status"] == "P" for contract in response.data)
        assert internal_contract.pk not in {contract["id"] for contract in response.data}

        detail = api_client.get(f"/products/{orm_product.id}/contracts/{internal_contract.pk}")
        assert detail.status_code == 404

    def test_employee_can_see_internally_published_contract_under_published_product(
        self, orm_product, client_with_token
    ):
        internal_contract = DataContract.objects.create(
            product=orm_product,
            name="intern contract",
            publication_status="I",
            publication_date=datetime(2024, 1, 1, tzinfo=UTC),
        )

        response = client_with_token([settings.EMPLOYEE_ROLE_NAME]).get(
            f"/products/{orm_product.id}/contracts"
        )
        assert response.status_code == 200
        assert {contract["publication_status"] for contract in response.data} == {"P", "I"}
        assert internal_contract.pk in {contract["id"] for contract in response.data}

        detail = client_with_token([settings.EMPLOYEE_ROLE_NAME]).get(
            f"/products/{orm_product.id}/contracts/{internal_contract.pk}"
        )
        assert detail.status_code == 200
        assert detail.data["id"] == internal_contract.pk
        assert detail.data["publication_status"] == "I"

    def test_product_detail_missing_fields(
        self, orm_incomplete_product, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_incomplete_product.id}"
        )
        assert response.status_code == 200
        assert response.data["name"] == orm_incomplete_product.name
        assert response.data["missing_fields"] == ["language"]

    def test_product_create(self, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).post(
            "/products",
            data={"type": "D", "team_id": orm_team.id},
        )
        assert response.status_code == 201

    def test_product_create_ignores_client_last_updated(self, orm_team, client_with_token):
        supplied_last_updated = "2000-01-01T00:00:00Z"

        response = client_with_token([orm_team.scope]).post(
            "/products",
            data={
                "type": "D",
                "team_id": orm_team.id,
                "last_updated": supplied_last_updated,
            },
        )

        assert response.status_code == 201
        assert response.data["last_updated"] != supplied_last_updated

        orm_product = Product.objects.get(id=response.data["id"])
        assert orm_product.last_updated.isoformat() != "2000-01-01T00:00:00+00:00"

    def test_product_create_with_source_last_updated(self, orm_team, client_with_token):
        source_last_updated = "2024-05-06T12:30:00Z"

        response = client_with_token([orm_team.scope]).post(
            "/products",
            data={
                "type": "D",
                "team_id": orm_team.id,
                "source_last_updated": source_last_updated,
            },
        )

        assert response.status_code == 201
        assert response.data["source_last_updated"].isoformat() == "2024-05-06T12:30:00+00:00"

        orm_product = Product.objects.get(id=response.data["id"])
        assert orm_product.source_last_updated.isoformat() == "2024-05-06T12:30:00+00:00"

    def test_product_create_information_product_with_access_url(self, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).post(
            "/products",
            data={
                "type": "I",
                "name": "Information Product",
                "team_id": orm_team.id,
                "access_url": "https://data.amsterdam.nl/report/1",
            },
        )
        assert response.status_code == 201, response.data
        assert (
            response.data["contracts"][0]["distributions"][0]["access_url"]
            == "https://data.amsterdam.nl/report/1"
        )
        orm_product = Product.objects.get(id=response.data["id"])
        assert (
            orm_product.contracts.first().distributions.first().access_url
            == "https://data.amsterdam.nl/report/1"
        )

    def test_product_create_fails_with_access_url_on_data_product(
        self, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).post(
            "/products",
            data={
                "type": "D",
                "team_id": orm_team.id,
                "access_url": "https://data.amsterdam.nl/report/1",
            },
        )
        assert response.status_code == 400
        assert (
            "access_url is only allowed when the product is an information product"
            in response.data
        )

    @pytest.mark.parametrize(
        "input,output",
        [
            ("description", "description"),
            (base64.b64encode(b"description").decode("utf-8"), "description"),
            ("ZGVzY3JpcHRpb24=", "description"),  # base64 for "description"
        ],
    )
    def test_product_create_with_description(self, orm_team, client_with_token, input, output):
        response = client_with_token([orm_team.scope]).post(
            "/products",
            data={"type": "D", "team_id": orm_team.id, "description": input},
        )
        assert response.status_code == 201
        assert response.data["description"] == output
        orm_product = Product.objects.get(id=response.data["id"])
        assert orm_product.description == output

    def test_product_delete(self, orm_team, orm_draft_product, client_with_token):
        response = client_with_token([orm_team.scope]).delete(f"/products/{orm_draft_product.id}")
        assert response.status_code == 204
        with pytest.raises(Product.DoesNotExist):
            orm_draft_product.refresh_from_db()

    def test_published_product_is_soft_deleted(self, orm_team, orm_product, client_with_token):
        response = client_with_token([orm_team.scope]).delete(f"/products/{orm_product.id}")
        assert response.status_code == 204
        orm_product.refresh_from_db()
        assert orm_product.publication_status == "X"  # DELETED

    def test_published_product_delete_clears_revision(
        self, orm_product, orm_team, client_with_token
    ):
        create_draft_response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"name": "Draft Name"},
        )
        assert create_draft_response.status_code == 200, create_draft_response.data

        delete_response = client_with_token([orm_team.scope]).delete(f"/products/{orm_product.id}")

        assert delete_response.status_code == 204
        assert not ProductRevision.objects.filter(product_id=orm_product.id).exists()

    def test_product_delete_unauthorized(self, orm_product, client_with_token):
        response = client_with_token([]).delete(f"/products/{orm_product.id}")
        assert response.status_code == 401

    @pytest.mark.parametrize(
        "data",
        [
            {"refresh_period": 2},  # Wrong type
        ],
    )
    def test_product_create_bad_data(self, data, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).post(
            "/products",
            data={**data, "team_id": orm_team.id},
        )
        assert response.status_code == 400

    @pytest.mark.parametrize(
        "data",
        [
            # fields that can be updated
            {"name": "New Name"},
            {"description": "New Description"},
            {"language": "EN"},
            {"is_geo": True},
            {"schema_url": "https://schemas.data.amsterdam.nl/datasets/new_url"},
            {"owner": "New Owner"},
            {"contact_email": "newmail@contact.nl"},
            {"data_steward": "newmail@steward.nl"},
            {"endorsement": "P"},
            {"other_identifier": "df6c6daa-4923-11f1-8ec6-b9f5b97669e8"},
        ],
    )
    def test_product_update(self, orm_draft_product, orm_team, data, client_with_token):
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}",
            data=data,
        )
        assert response.status_code == 200
        orm_draft_product.refresh_from_db()
        for key, val in data.items():
            assert response.data[key] == val
            assert getattr(orm_draft_product, key) == val
        assert response.data["last_updated"] == orm_draft_product.last_updated
        assert orm_draft_product.last_editor == "test@example.com"

    def test_product_update_information_product_with_access_url(
        self, orm_team, orm_information_product, client_with_token
    ):
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_information_product.id}",
            data={
                "access_url": "https://data.amsterdam.nl/report/test/2",
            },
        )
        assert response.status_code == 200, response.data
        assert (
            response.data["contracts"][0]["distributions"][0]["access_url"]
            == "https://data.amsterdam.nl/report/test/2"
        )
        orm_information_product.refresh_from_db()
        assert (
            orm_information_product.contracts.first().distributions.first().access_url
            == "https://data.amsterdam.nl/report/test/2"
        )

    def test_product_update_fails_with_access_url_on_data_product(
        self, orm_team, orm_draft_product, client_with_token
    ):
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}",
            data={
                "type": "D",
                "access_url": "https://data.amsterdam.nl/report/1",
            },
        )
        assert response.status_code == 400, response.data
        assert (
            "access_url is only allowed when the product is an information product"
            in response.data
        )

    def test_product_update_fails_with_invalid_email(
        self, orm_team, orm_draft_product, client_with_token
    ):
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}",
            data={
                "data_steward": "newmail@steward",
            },
        )
        assert response.status_code == 400, response.data
        assert "value is not a valid email address" in response.data

    def test_product_update_type_fails_for_product_with_multiple_distributions(
        self, orm_team, orm_draft_product, client_with_token
    ):
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}",
            data={
                "type": "I",
            },
        )
        assert response.status_code == 400, response.data
        assert (
            "Information product cannot have multiple contracts or distributions." in response.data
        )

    def test_product_update_type_fails_for_product_with_multiple_contracts(
        self, orm_team, orm_information_product, client_with_token
    ):
        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_information_product.id}",
            data={"type": "D"},
        )
        client_with_token([orm_team.scope]).post(
            f"/products/{orm_information_product.id}/contracts/"
            f"{orm_information_product.contracts.first().id}/distributions",
            data={"type": "F"},
        )
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_information_product.id}",
            data={"type": "I"},
        )
        assert response.status_code == 400, response.data
        assert (
            "Information product cannot have multiple contracts or distributions." in response.data
        )

    def test_product_update_base64_description(
        self, orm_draft_product, orm_team, client_with_token
    ):
        data = {"description": base64.b64encode(b"New Description").decode("utf-8")}
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}",
            data=data,
        )
        assert response.status_code == 200
        orm_draft_product.refresh_from_db()
        assert response.data["description"] == "New Description"
        assert orm_draft_product.description == "New Description"
        assert response.data["last_updated"] == orm_draft_product.last_updated
        assert orm_draft_product.last_editor == "test@example.com"

    def test_product_update_ignores_client_last_updated(
        self, orm_draft_product, orm_team, client_with_token
    ):
        supplied_last_updated = "2000-01-01T00:00:00Z"

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}",
            data={"name": "New Name", "last_updated": supplied_last_updated},
        )

        assert response.status_code == 200
        orm_draft_product.refresh_from_db()
        assert response.data["last_updated"] != supplied_last_updated
        assert orm_draft_product.last_updated.isoformat() != "2000-01-01T00:00:00+00:00"

    def test_product_update_source_last_updated(
        self, orm_draft_product, orm_team, client_with_token
    ):
        source_last_updated = "2024-05-06T12:30:00Z"

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}",
            data={"source_last_updated": source_last_updated},
        )

        assert response.status_code == 200
        assert response.data["source_last_updated"].isoformat() == "2024-05-06T12:30:00+00:00"

        orm_draft_product.refresh_from_db()
        assert orm_draft_product.source_last_updated.isoformat() == "2024-05-06T12:30:00+00:00"

    def test_product_update_can_clear_source_last_updated(
        self, orm_draft_product, orm_team, client_with_token
    ):
        orm_draft_product.source_last_updated = datetime(2024, 5, 6, 12, 30, tzinfo=UTC)
        orm_draft_product.save(update_fields=["source_last_updated"])

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}",
            data={"source_last_updated": None},
        )

        assert response.status_code == 200
        assert response.data["source_last_updated"] is None

        orm_draft_product.refresh_from_db()
        assert orm_draft_product.source_last_updated is None

    def test_product_update_fails_on_published_product(
        self, orm_product, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}",
            data={"name": "New Name"},
        )
        assert response.status_code == 400
        orm_product.refresh_from_db()
        assert orm_product.name != "New Name"

    def test_product_revision_update_for_published_product_keeps_live_product_unchanged(
        self, orm_product, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"name": "New Name"},
        )

        assert response.status_code == 200, response.data
        assert response.data["name"] == "New Name"

        live_response = client_with_token([orm_team.scope]).get(f"/products/{orm_product.id}")

        assert live_response.status_code == 200
        assert live_response.data["name"] == "Bomen"

    def test_product_revision_can_be_retrieved_explicitly(
        self, orm_product, orm_team, client_with_token
    ):
        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"name": "New Name"},
        )

        response = client_with_token([orm_team.scope]).get(f"/products/{orm_product.id}/revision")

        assert response.status_code == 200
        assert response.data["name"] == "New Name"

    def test_product_revision_detail_includes_staged_services(
        self, orm_product, orm_team, client_with_token
    ):
        service_id = orm_product.services.first().id

        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision/services/{service_id}",
            data={"type": "WMS"},
        )

        response = client_with_token([orm_team.scope]).get(f"/products/{orm_product.id}/revision")

        assert response.status_code == 200
        assert response.data["services"][0]["id"] == service_id
        assert response.data["services"][0]["type"] == "WMS"
        assert (
            response.data["services"][0]["endpoint_url"]
            == "https://api.data.amsterdam.nl/v1/bomen"
        )

    def test_product_detail_makes_revision_discoverable(
        self, orm_product, orm_team, client_with_token, script_prefix
    ):
        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"name": "New Name"},
        )

        response = client_with_token([orm_team.scope]).get(f"/products/{orm_product.id}")

        assert response.status_code == 200
        assert response.data["name"] == "Bomen"
        assert response.data["has_revision"] is True
        assert response.data["revision_url"] == (
            f"http://testserver{script_prefix}/products/{orm_product.id}/revision"
        )

    def test_product_revision_detail_fails_for_non_published_product(
        self, orm_draft_product, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_draft_product.id}/revision"
        )

        assert response.status_code == 400
        assert "only available for externally published products" in response.data

    def test_product_revision_reuses_the_same_pending_copy(
        self, orm_product, orm_team, client_with_token
    ):
        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"name": "New Name"},
        )

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"description": "New Description"},
        )

        assert response.status_code == 200, response.data
        assert response.data["name"] == "New Name"
        assert response.data["description"] == "New Description"

    def test_product_revision_update_fails_for_non_published_product(
        self, orm_draft_product, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}/revision",
            data={"name": "New Name"},
        )

        assert response.status_code == 400
        assert "only available for externally published products" in response.data

    def test_product_revision_update_rejects_access_url(
        self, orm_product, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"access_url": "https://data.amsterdam.nl/report/1"},
        )

        assert response.status_code == 400
        assert "Cannot update access_url through a product revision." in response.data

    def test_product_revision_update_refresh_period(
        self, orm_product, orm_team, client_with_token
    ):
        data = {"refresh_period": {"unit": "MONTH", "frequency": 2}}

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data=data,
        )

        assert response.status_code == 200, response.data
        assert response.data["refresh_period"] == data["refresh_period"]

        live_response = client_with_token([orm_team.scope]).get(f"/products/{orm_product.id}")
        assert live_response.status_code == 200
        assert live_response.data["refresh_period"] == {"unit": "MONTH", "frequency": 3}

    def test_product_revision_update_custom_owner_and_contact_email(
        self, orm_product, orm_team, client_with_token
    ):
        data = {
            "owner": "new.owner@amsterdam.nl",
            "contact_email": "new.contact@amsterdam.nl",
        }

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data=data,
        )

        assert response.status_code == 200, response.data
        assert response.data["owner"] == data["owner"]
        assert response.data["contact_email"] == data["contact_email"]

        revision_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/revision"
        )
        live_response = client_with_token([orm_team.scope]).get(f"/products/{orm_product.id}")

        assert revision_response.status_code == 200
        assert revision_response.data["owner"] == data["owner"]
        assert revision_response.data["contact_email"] == data["contact_email"]
        assert live_response.status_code == 200
        assert live_response.data["owner"] == orm_team.po_name
        assert live_response.data["contact_email"] == orm_team.contact_email

    def test_product_revision_update_source_last_updated(
        self, orm_product, orm_team, client_with_token
    ):
        source_last_updated = "2024-05-06T12:30:00Z"

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"source_last_updated": source_last_updated},
        )

        assert response.status_code == 200, response.data
        assert response.data["source_last_updated"].isoformat() == "2024-05-06T12:30:00+00:00"

        revision_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/revision"
        )
        live_response = client_with_token([orm_team.scope]).get(f"/products/{orm_product.id}")

        assert revision_response.status_code == 200
        assert revision_response.data["source_last_updated"].isoformat() == (
            "2024-05-06T12:30:00+00:00"
        )
        assert live_response.status_code == 200
        assert live_response.data["source_last_updated"] is None

    def test_product_revision_can_clear_source_last_updated(
        self, orm_product, orm_team, client_with_token
    ):
        orm_product.source_last_updated = datetime(2024, 5, 6, 12, 30, tzinfo=UTC)
        orm_product.save(update_fields=["source_last_updated"])

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"source_last_updated": None},
        )

        assert response.status_code == 200, response.data
        assert response.data["source_last_updated"] is None

        revision_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/revision"
        )
        assert revision_response.status_code == 200
        assert revision_response.data["source_last_updated"] is None

    def test_product_revision_publish_applies_source_last_updated(
        self, orm_product, orm_team, client_with_token
    ):
        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"source_last_updated": "2024-05-06T12:30:00Z"},
        )

        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/revision/publish",
            data={},
        )

        assert response.status_code == 200, response.data
        assert response.data["source_last_updated"].isoformat() == "2024-05-06T12:30:00+00:00"

        orm_product.refresh_from_db()
        assert orm_product.source_last_updated.isoformat() == "2024-05-06T12:30:00+00:00"

    def test_product_revision_can_be_discarded(self, orm_product, orm_team, client_with_token):
        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"name": "New Name"},
        )

        response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_product.id}/revision"
        )

        assert response.status_code == 204

        revision_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/revision"
        )
        live_response = client_with_token([orm_team.scope]).get(f"/products/{orm_product.id}")

        assert revision_response.status_code == 404
        assert live_response.status_code == 200
        assert live_response.data["name"] == "Bomen"

    def test_product_revision_discard_keeps_live_source_last_updated_unchanged(
        self, orm_product, orm_team, client_with_token
    ):
        orm_product.source_last_updated = datetime(2024, 1, 1, 0, 0, tzinfo=UTC)
        orm_product.save(update_fields=["source_last_updated"])

        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"source_last_updated": "2024-05-06T12:30:00Z"},
        )

        response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_product.id}/revision"
        )

        assert response.status_code == 204

        live_response = client_with_token([orm_team.scope]).get(f"/products/{orm_product.id}")
        assert live_response.status_code == 200
        assert live_response.data["source_last_updated"].isoformat() == "2024-01-01T00:00:00+00:00"

    def test_product_revision_can_be_published(self, orm_product, orm_team, client_with_token):
        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"name": "New Name"},
        )

        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/revision/publish",
            data={},
        )

        assert response.status_code == 200, response.data
        assert response.data["id"] == orm_product.id
        assert response.data["name"] == "New Name"

        revision_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/revision"
        )
        live_response = client_with_token([orm_team.scope]).get(f"/products/{orm_product.id}")

        assert revision_response.status_code == 404
        assert live_response.status_code == 200
        assert live_response.data["id"] == orm_product.id
        assert live_response.data["name"] == "New Name"

    def test_product_revision_publish_rejects_stale_revision(
        self, orm_product, orm_team, client_with_token
    ):
        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"name": "New Name"},
        )

        now = datetime.now(tz=UTC)
        orm_product.last_updated = now
        orm_product.save()

        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/revision/publish",
            data={},
        )

        assert response.status_code == 400
        assert "live product has changed" in response.data

        revision_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/revision"
        )
        live_response = client_with_token([orm_team.scope]).get(f"/products/{orm_product.id}")

        assert revision_response.status_code == 200
        assert revision_response.data["name"] == "New Name"
        assert live_response.status_code == 200
        assert live_response.data["name"] == "Bomen"
        assert live_response.data["last_updated"] == now

    def test_product_revision_discard_fails_for_non_published_product(
        self, orm_draft_product, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_draft_product.id}/revision"
        )

        assert response.status_code == 400
        assert "only available for externally published products" in response.data

    def test_product_update_reflected_in_me_view(
        self, orm_draft_product, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}",
            data={"name": "New Name"},
        )
        assert response.status_code == 200
        product_list = client_with_token([orm_team.scope]).get("/me")
        assert product_list.data["products"]["results"][0]["name"] == "New Name"

    def test_product_update_refresh_period(self, orm_draft_product, orm_team, client_with_token):
        data = {"refresh_period": {"unit": "MONTH", "frequency": 2}}
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}",
            data=data,
        )
        assert response.status_code == 200
        orm_draft_product.refresh_from_db()
        assert orm_draft_product.refresh_period == "2.MONTH"  # DB stores in this way.
        assert response.data["refresh_period"] == data["refresh_period"]
        assert response.data["last_updated"] == orm_draft_product.last_updated

    def test_product_patch_updates_product_timestamp_only(
        self, orm_draft_product, orm_team, client_with_token
    ):
        original_product_last_updated = orm_draft_product.last_updated
        contract = orm_draft_product.contracts.first()
        assert contract is not None
        original_contract_last_updated = contract.last_updated
        assert original_product_last_updated is not None
        assert original_contract_last_updated is not None

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}",
            data={"name": "New Name"},
        )

        assert response.status_code == 200
        orm_draft_product.refresh_from_db()
        contract.refresh_from_db()

        assert orm_draft_product.last_updated > original_product_last_updated
        assert contract.last_updated == original_contract_last_updated
        assert response.data["last_updated"] == orm_draft_product.last_updated

    @pytest.mark.parametrize(
        "data",
        [
            {"publication_status": "D"},
            {"publication_status": "P"},
        ],
    )
    def test_set_state_product(self, orm_product, orm_team, data, client_with_token):
        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/set-state",
            data=data,
        )
        assert response.status_code == 200
        orm_product.refresh_from_db()

        assert orm_product.publication_status == data["publication_status"]
        assert orm_product.publication_date is not None
        assert response.data["publication_status"] == orm_product.publication_status

    def test_set_state_product_soft_delete_clears_revision(
        self, orm_product, orm_team, client_with_token
    ):
        create_draft_response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"name": "Draft Name"},
        )
        assert create_draft_response.status_code == 200, create_draft_response.data

        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/set-state",
            data={"publication_status": "X"},
        )

        assert response.status_code == 200, response.data
        assert not ProductRevision.objects.filter(product_id=orm_product.id).exists()

    def test_set_state_dataproduct_internal_not_possible(
        self, orm_product, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/set-state",
            data={"publication_status": "I"},  # publish internally
        )
        assert response.status_code == 400
        orm_product.refresh_from_db()
        assert orm_product.publication_status == "P"  # unchanged

    def test_set_state_contract(self, orm_product, orm_team, client_with_token):
        first_contract_id = orm_product.contracts.first().id
        second_contract_id = orm_product.contracts.last().id
        update_to_published = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{second_contract_id}/set-state",
            data={"publication_status": "P"},
        )
        assert update_to_published.status_code == 200
        orm_product.refresh_from_db()
        update_to_draft = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{first_contract_id}/set-state",
            data={"publication_status": "D"},
        )
        assert update_to_draft.status_code == 200
        orm_product.refresh_from_db()
        assert orm_product.contracts.first().publication_status == "D"
        assert orm_product.contracts.last().publication_status == "P"
        assert orm_product.contracts.last().publication_date is not None
        assert (
            update_to_published.data["publication_status"]
            == orm_product.contracts.last().publication_status
        )
        assert (
            update_to_draft.data["publication_status"]
            == orm_product.contracts.first().publication_status
        )

    def test_set_state_contract_soft_delete_clears_revision(
        self, orm_product, orm_team, client_with_token
    ):
        published_contract = DataContract.objects.create(
            product=orm_product,
            name="published contract with draft",
            publication_status="P",
            publication_date=datetime(2024, 1, 1, tzinfo=UTC),
        )

        create_draft_response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{published_contract.pk}/revision",
            data={"name": "Draft contract"},
        )
        assert create_draft_response.status_code == 200, create_draft_response.data

        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{published_contract.pk}/set-state",
            data={"publication_status": "X"},
        )

        assert response.status_code == 200, response.data
        assert not DataContractRevision.objects.filter(contract_id=published_contract.pk).exists()

    def test_contract_list_shows_only_published_contracts(self, orm_product, api_client):
        response = api_client.get(f"/products/{orm_product.id}/contracts")

        assert response.status_code == 200
        assert len(response.data) == 1

    def test_contract_list_shows_all_contracts_when_logged_in(
        self, orm_product, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).get(f"/products/{orm_product.id}/contracts")

        assert response.status_code == 200
        assert len(response.data) == 2

    def test_contract_list_shows_internal_contracts_for_employee(
        self, orm_team, client_with_token
    ):
        internal_product = Product.objects.create(
            name="Interne bomen",
            description="intern product",
            team=orm_team,
            data_steward="intern@amsterdam.nl",
            language="NL",
            is_geo=True,
            schema_url="",
            type="I",
            themes=["NM"],
            refresh_period="3.MONTH",
            publication_status="I",
        )
        contract = DataContract.objects.create(
            product=internal_product,
            publication_status="P",
            purpose="intern gebruik",
            name="intern contract",
            privacy_level="NPI",
            scopes=["intern"],
            confidentiality="I",
            start_date="2025-01-01",
            retainment_period=12,
        )

        response = client_with_token([settings.EMPLOYEE_ROLE_NAME]).get(
            f"/products/{internal_product.pk}/contracts"
        )

        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]["name"] == contract.name

    def test_contract_list_shows_confidentiality(self, orm_product, api_client):
        response = api_client.get(f"/products/{orm_product.id}/contracts")

        assert response.status_code == 200
        assert len(response.data) == 1
        assert response.data[0]["confidentiality"] == "I"

    def test_contract_detail(self, orm_product, api_client):
        contract_id = orm_product.contracts.first().id
        response = api_client.get(f"/products/{orm_product.id}/contracts/{contract_id}")

        assert response.status_code == 200
        assert response.data["name"] == orm_product.contracts.first().name
        assert response.data["missing_fields"] == []
        # orm_product has no schema_url so contract schema_url is none
        assert response.data["schema_url"] is None

    def test_contract_detail_missing_fields(
        self, orm_incomplete_product, orm_team, client_with_token
    ):
        contract_id = orm_incomplete_product.contracts.first().id
        response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_incomplete_product.id}/contracts/{contract_id}"
        )

        assert response.status_code == 200
        assert response.data["name"] == orm_incomplete_product.contracts.first().name
        assert response.data["missing_fields"] == ["confidentiality"]
        assert orm_incomplete_product.schema_url in response.data["schema_url"]

    def test_contract_detail_schema_url(self, orm_incomplete_product, orm_team, client_with_token):
        contract_id = orm_incomplete_product.contracts.first().id
        response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_incomplete_product.id}/contracts/{contract_id}"
        )

        assert response.status_code == 200
        assert response.data["name"] == orm_incomplete_product.contracts.first().name
        assert response.data["missing_fields"] == ["confidentiality"]
        assert orm_incomplete_product.schema_url in response.data["schema_url"]
        assert (
            response.data["schema_url"]
            == "https://schemas.data.amsterdam.nl/datasets/bomen/dataset?"
            "scopes=bomen_beheer&tables=stamgegevens,takgegevens"
        )

    def test_contract_detail_no_tables_in_schema_url(
        self, orm_draft_product, orm_team, client_with_token
    ):
        contract_id = orm_draft_product.contracts.first().id
        response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_draft_product.id}/contracts/{contract_id}"
        )

        assert response.status_code == 200
        assert response.data["name"] == orm_draft_product.contracts.first().name
        assert response.data["missing_fields"] == []
        assert (
            response.data["schema_url"]
            == "https://schemas.data.amsterdam.nl/datasets/bomen/dataset?scopes=bomen_beheer"
        )

    def test_contract_detail_unavailable_when_draft(self, orm_product, api_client):
        contract_id = orm_product.contracts.last().id
        response = api_client.get(f"/products/{orm_product.id}/contracts/{contract_id}")

        assert response.status_code == 404

    def test_contract_create(self, orm_product, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts",
            data={
                "name": "contract1",
                "purpose": base64.b64encode(b"Purpose of contract").decode("utf-8"),
            },
        )
        assert response.status_code == 201
        assert response.data["purpose"] == "Purpose of contract"
        orm_contract = DataContract.objects.get(id=response.data["id"])
        assert orm_contract.purpose == "Purpose of contract"

    def test_contract_create_ignores_client_last_updated(
        self, orm_product, orm_team, client_with_token
    ):
        supplied_last_updated = "2000-01-01T00:00:00Z"

        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts",
            data={
                "name": "contract1",
                "purpose": "Purpose of contract",
                "last_updated": supplied_last_updated,
            },
        )

        assert response.status_code == 201
        assert response.data["last_updated"] != supplied_last_updated

        orm_contract = DataContract.objects.get(id=response.data["id"])
        assert orm_contract.last_updated.isoformat() != "2000-01-01T00:00:00+00:00"

    @pytest.mark.parametrize(
        "data",
        [
            # fields that can be updated
            {"name": "New Name"},
            {"purpose": "New Purpose"},
            {"privacy_level": "BI"},
            {"scopes": ["another_scope"]},
            {"confidentiality": "V"},
            {"start_date": "2025-02-02"},
            {"retainment_period": 100},
            {"tables": ["stamgegevens", "takgegevens"]},
            {"tables": None},
        ],
    )
    def test_contract_update(self, orm_draft_product, orm_team, data, client_with_token):
        contract_id = orm_draft_product.contracts.first().id
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}/contracts/{contract_id}", data=data
        )
        assert response.status_code == 200
        for key, value in data.items():
            response_value = response.data.get(key)
            assert (
                response_value == value
                or response_value == datetime.strptime(value, "%Y-%m-%d").date()  # noqa: DTZ007
            )
            assert orm_draft_product.contracts.first().last_editor == "test@example.com"

    def test_contract_update_base64_purpose(self, orm_draft_product, orm_team, client_with_token):
        contract_id = orm_draft_product.contracts.first().id
        data = {"purpose": base64.b64encode(b"New Purpose").decode("utf-8")}
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}/contracts/{contract_id}", data=data
        )
        assert response.status_code == 200
        assert response.data["purpose"] == "New Purpose"
        orm_draft_product.refresh_from_db()
        assert orm_draft_product.contracts.first().purpose == "New Purpose"
        assert orm_draft_product.contracts.first().last_editor == "test@example.com"

    def test_contract_update_ignores_client_last_updated(
        self, orm_draft_product, orm_team, client_with_token
    ):
        contract = orm_draft_product.contracts.first()
        supplied_last_updated = "2000-01-01T00:00:00Z"

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}/contracts/{contract.id}",
            data={"name": "New Name", "last_updated": supplied_last_updated},
        )

        assert response.status_code == 200
        contract.refresh_from_db()
        assert response.data["last_updated"] != supplied_last_updated
        assert contract.last_updated.isoformat() != "2000-01-01T00:00:00+00:00"

    def test_contract_update_fails_on_published_contract(
        self, orm_product, orm_team, client_with_token
    ):
        contract_id = orm_product.contracts.first().id
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract_id}",
            data={"name": "New Name"},
        )
        assert response.status_code == 400
        assert orm_product.contracts.first().name != "New Name"

    def test_contract_update_fails_for_invalid_retainment_period(
        self, orm_draft_product, orm_team, client_with_token
    ):
        contract_id = orm_draft_product.contracts.first().id
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}/contracts/{contract_id}",
            data={"name": "New Name", "retainment_period": -3},
        )
        assert response.status_code == 400
        assert "Input should be greater than or equal to 0" in response.data

    def test_contract_patch_updates_contract_timestamp_only(
        self, orm_draft_product, orm_team, client_with_token
    ):
        original_product_last_updated = orm_draft_product.last_updated
        contract = orm_draft_product.contracts.first()
        assert contract is not None
        original_contract_last_updated = contract.last_updated
        assert original_product_last_updated is not None
        assert original_contract_last_updated is not None

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}/contracts/{contract.id}",
            data={"name": "New Name"},
        )

        assert response.status_code == 200
        orm_draft_product.refresh_from_db()
        contract.refresh_from_db()

        assert orm_draft_product.last_updated == original_product_last_updated
        assert contract.last_updated > original_contract_last_updated
        assert response.data["last_updated"] == contract.last_updated

    def test_contract_revision_update_for_published_contract_keeps_live_contract_unchanged(
        self, orm_product, orm_team, client_with_token
    ):
        contract_id = orm_product.contracts.first().id

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision",
            data={"name": "New Name"},
        )

        assert response.status_code == 200, response.data
        assert response.data["name"] == "New Name"

        live_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}"
        )

        assert live_response.status_code == 200
        assert live_response.data["name"] == "beheer bomen"

    def test_contract_revision_can_be_retrieved_explicitly(
        self, orm_product, orm_team, client_with_token
    ):
        contract_id = orm_product.contracts.first().id

        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision",
            data={"name": "New Name"},
        )

        response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision"
        )

        assert response.status_code == 200
        assert response.data["name"] == "New Name"

    def test_contract_revision_detail_includes_staged_distributions(
        self, orm_product, orm_team, client_with_token
    ):
        contract = orm_product.contracts.first()
        contract_id = contract.id
        distribution = contract.distributions.order_by("id").first()
        assert distribution is not None

        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions/{distribution.id}",
            data={"filename": "draft.geojson"},
        )

        response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision"
        )

        assert response.status_code == 200
        updated_distribution = next(
            item for item in response.data["distributions"] if item["id"] == distribution.id
        )
        assert updated_distribution["filename"] == "draft.geojson"

    def test_contract_detail_makes_revision_discoverable(
        self, orm_product, orm_team, client_with_token, script_prefix
    ):
        contract_id = orm_product.contracts.first().id

        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision",
            data={"name": "New Name"},
        )

        response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}"
        )

        assert response.status_code == 200
        assert response.data["name"] == "beheer bomen"
        assert response.data["has_revision"] is True
        assert response.data["revision_url"] == (
            f"http://testserver{script_prefix}/products/{orm_product.id}"
            f"/contracts/{contract_id}/revision"
        )

    def test_contract_revision_can_be_published(self, orm_product, orm_team, client_with_token):
        contract = orm_product.contracts.first()
        contract_id = contract.id

        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision",
            data={"name": "New Name"},
        )

        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/publish",
            data={},
        )

        assert response.status_code == 200, response.data
        assert response.data["id"] == contract_id
        assert response.data["name"] == "New Name"

        revision_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision"
        )
        live_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}"
        )

        assert revision_response.status_code == 404
        assert live_response.status_code == 200
        assert live_response.data["id"] == contract_id
        assert live_response.data["name"] == "New Name"

    def test_contract_revision_publish_rejects_stale_revision(
        self, orm_product, orm_team, client_with_token
    ):
        contract = orm_product.contracts.first()
        contract_id = contract.id

        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision",
            data={"name": "New Name"},
        )

        now = datetime.now(tz=UTC)
        contract.last_updated = now
        contract.save()

        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/publish",
            data={},
        )

        assert response.status_code == 400
        assert "live contract has changed" in response.data

        revision_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision"
        )
        live_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}"
        )

        assert revision_response.status_code == 200
        assert revision_response.data["name"] == "New Name"
        assert live_response.status_code == 200
        assert live_response.data["name"] == contract.name
        assert live_response.data["last_updated"] == now

    def test_contract_revision_publish_without_service_reference_validation(
        self, orm_product, orm_team, client_with_token
    ):
        contract = orm_product.contracts.first()
        contract_id = contract.id

        create_response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions",
            data={
                "download_url": "https://bomen.amsterdam.nl/draft.geojson",
                "format": "geojson",
                "type": "F",
            },
        )

        assert create_response.status_code == 201, create_response.data

        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/publish",
            data={},
        )

        assert response.status_code == 200, response.data
        assert len(response.data["distributions"]) == 3
        assert any(
            distribution["download_url"] == "https://bomen.amsterdam.nl/draft.geojson"
            for distribution in response.data["distributions"]
        )

        revision_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision"
        )
        live_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}"
        )

        assert revision_response.status_code == 404
        assert live_response.status_code == 200

    def test_contract_revision_detail_fails_for_non_published_contract(
        self, orm_draft_product, orm_team, client_with_token
    ):
        contract_id = orm_draft_product.contracts.first().id

        response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_draft_product.id}/contracts/{contract_id}/revision"
        )

        assert response.status_code == 400
        assert "only available for externally published dataproduct contracts" in response.data

    def test_contract_revision_reuses_the_same_pending_copy(
        self, orm_product, orm_team, client_with_token
    ):
        contract_id = orm_product.contracts.first().id

        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision",
            data={"name": "New Name"},
        )

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision",
            data={"purpose": "New Purpose"},
        )

        assert response.status_code == 200, response.data
        assert response.data["name"] == "New Name"
        assert response.data["purpose"] == "New Purpose"

    def test_contract_revision_patch_ignores_embedded_distribution_mutation(
        self, orm_product, orm_team, client_with_token
    ):
        contract_id = orm_product.contracts.first().id

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision",
            data={
                "purpose": "New Purpose",
                "distributions": [
                    {"type": "F", "download_url": "https://example.com/ignored.csv"}
                ],
            },
        )

        assert response.status_code == 200
        assert response.data["purpose"] == "New Purpose"

        revision_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision"
        )
        assert revision_response.status_code == 200
        assert revision_response.data["purpose"] == "New Purpose"
        assert len(revision_response.data["distributions"]) == 2

    def test_contract_revision_can_add_a_new_distribution_without_mutating_live_contract(
        self, orm_product, orm_team, client_with_token
    ):
        contract = orm_product.contracts.first()
        contract_id = contract.id
        live_distributions = list(contract.distributions.order_by("id"))

        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions",
            data={
                "download_url": "https://bomen.amsterdam.nl/draft.geojson",
                "format": "geojson",
                "type": "F",
            },
        )

        assert response.status_code == 201, response.data
        assert response.data["id"] not in {distribution.id for distribution in live_distributions}

        revision_list_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions"
        )
        assert revision_list_response.status_code == 200
        assert len(revision_list_response.data) == 3
        assert {distribution["id"] for distribution in revision_list_response.data} == {
            live_distributions[0].id,
            live_distributions[1].id,
            response.data["id"],
        }

        live_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}"
        )
        revision_detail_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions/{response.data['id']}"
        )

        assert live_response.status_code == 200
        assert len(live_response.data["distributions"]) == 2
        assert revision_detail_response.status_code == 200
        assert revision_detail_response.data["download_url"] == (
            "https://bomen.amsterdam.nl/draft.geojson"
        )

    def test_contract_revision_distribution_update_keeps_live_distribution_unchanged(
        self, orm_product, orm_team, client_with_token
    ):
        contract = orm_product.contracts.first()
        contract_id = contract.id

        create_response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions",
            data={
                "download_url": "https://bomen.amsterdam.nl/draft.geojson",
                "format": "geojson",
                "type": "F",
            },
        )
        assert create_response.status_code == 201, create_response.data
        revision_only_distribution = create_response.data

        update_response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions/{revision_only_distribution['id']}",
            data={
                "download_url": "https://bomen.amsterdam.nl/draft-updated.geojson",
                "format": "geojson",
                "filename": "draft.geojson",
                "type": "F",
            },
        )

        assert update_response.status_code == 200, update_response.data
        assert update_response.data["id"] == revision_only_distribution["id"]
        assert update_response.data["download_url"] == (
            "https://bomen.amsterdam.nl/draft-updated.geojson"
        )
        assert update_response.data["filename"] == "draft.geojson"

        live_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}"
        )
        assert len(live_response.data["distributions"]) == 2

    def test_contract_revision_distribution_update_lazily_creates_parent_revision(
        self, orm_product, orm_team, client_with_token
    ):
        contract = orm_product.contracts.first()
        contract_id = contract.id
        live_distribution = contract.distributions.order_by("id").first()
        assert live_distribution is not None

        update_response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions/{live_distribution.id}",
            data={"filename": "draft.geojson"},
        )

        assert update_response.status_code == 200, update_response.data
        assert update_response.data["id"] == live_distribution.id
        assert update_response.data["filename"] == "draft.geojson"

        revision_list_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions"
        )
        assert revision_list_response.status_code == 200
        assert len(revision_list_response.data) == 2
        updated_distribution = next(
            distribution
            for distribution in revision_list_response.data
            if distribution["id"] == live_distribution.id
        )
        assert updated_distribution["filename"] == "draft.geojson"

        live_detail_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}/distributions/{live_distribution.id}"
        )
        assert live_detail_response.status_code == 200
        assert live_detail_response.data["filename"] != "draft.geojson"

    def test_distribution_detail_makes_revision_discoverable(
        self, orm_product, orm_team, client_with_token, script_prefix
    ):
        contract = orm_product.contracts.first()
        contract_id = contract.id
        distribution = contract.distributions.order_by("id").first()
        assert distribution is not None

        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions/{distribution.id}",
            data={"filename": "draft.geojson"},
        )

        response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}/distributions/{distribution.id}"
        )

        assert response.status_code == 200
        assert response.data["filename"] != "draft.geojson"
        assert response.data["has_revision"] is True
        assert response.data["revision_url"] == (
            f"http://testserver{script_prefix}/products/"
            f"{orm_product.id}/contracts/{contract_id}/revision/distributions/{distribution.id}"
        )

    def test_contract_revision_distribution_delete_removes_only_staged_distribution(
        self, orm_product, orm_team, client_with_token
    ):
        contract = orm_product.contracts.first()
        contract_id = contract.id

        create_response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions",
            data={
                "download_url": "https://bomen.amsterdam.nl/draft.geojson",
                "format": "geojson",
                "type": "F",
            },
        )
        assert create_response.status_code == 201, create_response.data

        response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions/{create_response.data['id']}"
        )

        assert response.status_code == 204

        revision_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions"
        )
        live_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}"
        )

        assert revision_response.status_code == 200
        assert len(revision_response.data) == 2
        assert live_response.status_code == 200
        assert len(live_response.data["distributions"]) == 2

    def test_contract_revision_distribution_delete_lazily_creates_parent_revision(
        self, orm_product, orm_team, client_with_token
    ):
        contract = orm_product.contracts.first()
        contract_id = contract.id
        live_distributions = list(contract.distributions.order_by("id"))

        response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions/{live_distributions[1].id}"
        )

        assert response.status_code == 204

        revision_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions"
        )
        live_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}"
        )

        assert revision_response.status_code == 200
        assert [distribution["id"] for distribution in revision_response.data] == [
            live_distributions[0].id
        ]
        assert live_response.status_code == 200
        assert len(live_response.data["distributions"]) == 2

    def test_contract_revision_distribution_publish_updates_live_contract(
        self, orm_product, orm_team, client_with_token
    ):
        contract = orm_product.contracts.first()
        contract_id = contract.id

        create_response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/distributions",
            data={
                "download_url": "https://bomen.amsterdam.nl/draft.geojson",
                "format": "geojson",
                "type": "F",
            },
        )
        assert create_response.status_code == 201, create_response.data

        publish_response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision/publish",
            data={},
        )

        assert publish_response.status_code == 200, publish_response.data
        assert any(
            distribution["download_url"] == "https://bomen.amsterdam.nl/draft.geojson"
            for distribution in publish_response.data["distributions"]
        )

        revision_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision"
        )
        live_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}"
        )

        assert revision_response.status_code == 404
        assert live_response.status_code == 200
        assert any(
            distribution["download_url"] == "https://bomen.amsterdam.nl/draft.geojson"
            for distribution in live_response.data["distributions"]
        )

    def test_contract_revision_can_be_discarded(self, orm_product, orm_team, client_with_token):
        contract_id = orm_product.contracts.first().id

        client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision",
            data={"name": "New Name"},
        )

        response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision"
        )

        assert response.status_code == 204

        revision_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision"
        )
        live_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/contracts/{contract_id}"
        )

        assert revision_response.status_code == 404
        assert live_response.status_code == 200
        assert live_response.data["name"] == "beheer bomen"

    @pytest.mark.parametrize(
        "data",
        [
            {"name": 2},  # Wrong type
        ],
    )
    def test_contract_update_bad_data(self, data, orm_draft_product, orm_team, client_with_token):
        contract_id = orm_draft_product.contracts.first().id
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}/contracts/{contract_id}", data=data
        )
        assert response.status_code == 400

    def test_contract_delete(self, orm_draft_product, orm_team, client_with_token):
        contract_id = orm_draft_product.contracts.first().id
        response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_draft_product.id}/contracts/{contract_id}"
        )

        assert response.status_code == 204
        orm_draft_product.refresh_from_db()

        assert len(orm_draft_product.contracts.all()) == 0

    def test_published_contract_is_soft_deleted(self, orm_product, orm_team, client_with_token):
        published_contract = DataContract.objects.create(
            product=orm_product,
            name="published contract",
            publication_status="P",
            publication_date=datetime(2024, 1, 1, tzinfo=UTC),
        )

        response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_product.id}/contracts/{published_contract.pk}"
        )

        assert response.status_code == 204
        published_contract.refresh_from_db()
        assert published_contract.publication_status == "X"  # DELETED

    def test_published_contract_delete_clears_revision(
        self, orm_product, orm_team, client_with_token
    ):
        published_contract = DataContract.objects.create(
            product=orm_product,
            name="published contract with draft",
            publication_status="P",
            publication_date=datetime(2024, 1, 1, tzinfo=UTC),
        )

        create_draft_response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{published_contract.pk}/revision",
            data={"name": "Draft contract"},
        )
        assert create_draft_response.status_code == 200, create_draft_response.data

        delete_response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_product.id}/contracts/{published_contract.pk}"
        )

        assert delete_response.status_code == 204
        assert not DataContractRevision.objects.filter(contract_id=published_contract.pk).exists()

    def test_distribution_list(self, orm_product, api_client):
        contract_id = orm_product.contracts.first().id
        response = api_client.get(
            f"/products/{orm_product.id}/contracts/{contract_id}/distributions"
        )
        assert response.status_code == 200
        assert len(response.data) == 2

    def test_distribution_list_draft_non_team_401(self, orm_draft_product, api_client):
        contract_id = orm_draft_product.contracts.first().id
        response = api_client.get(
            f"/products/{orm_draft_product.id}/contracts/{contract_id}/distributions"
        )
        assert response.status_code == 401

    def test_distribution_list_draft_team_200(
        self, orm_draft_product, orm_team, client_with_token
    ):
        contract_id = orm_draft_product.contracts.first().id
        response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_draft_product.id}/contracts/{contract_id}/distributions"
        )
        assert response.status_code == 200

    def test_distribution_create_fails_on_published_contract(
        self, orm_product, orm_team, client_with_token
    ):
        contract = orm_product.contracts.filter(publication_status="P").first()
        assert contract is not None

        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract.id}/distributions",
            data={
                "download_url": "https://bomen.amsterdam.nl/new.csv",
                "format": "csv",
                "type": "F",
            },
        )

        assert response.status_code == 400
        assert "revision" in response.data

        contract.refresh_from_db()
        assert contract.distributions.count() == 2

    def test_unpublished_contract_on_published_product_uses_live_contract_update(
        self, orm_product, orm_team, client_with_token
    ):
        contract = orm_product.contracts.filter(publication_status="D").first()
        assert contract is not None

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract.id}",
            data={"name": "Draft contract update"},
        )

        assert response.status_code == 200, response.data
        assert response.data["name"] == "Draft contract update"

        contract.refresh_from_db()
        assert contract.name == "Draft contract update"

    def test_unpublished_contract_on_published_product_uses_live_distribution_crud(
        self, orm_product, orm_team, client_with_token
    ):
        contract = orm_product.contracts.filter(publication_status="D").first()
        assert contract is not None

        create_response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract.id}/distributions",
            data={
                "download_url": "https://bomen.amsterdam.nl/draft-live.csv",
                "format": "csv",
                "type": "F",
            },
        )

        assert create_response.status_code == 201, create_response.data
        distribution_id = create_response.data["id"]

        update_response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract.id}/distributions/{distribution_id}",
            data={"format": "geojson", "type": "F"},
        )

        assert update_response.status_code == 200, update_response.data
        assert update_response.data["format"] == "geojson"

        delete_response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_product.id}/contracts/{contract.id}/distributions/{distribution_id}"
        )

        assert delete_response.status_code == 204

        contract.refresh_from_db()
        assert contract.distributions.count() == 0

    def test_distribution_update_fails_on_published_contract_requires_revision_flow(
        self, orm_product, orm_team, client_with_token
    ):
        contract = orm_product.contracts.filter(publication_status="P").first()
        assert contract is not None
        distribution = contract.distributions.order_by("id").last()
        assert distribution is not None

        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract.id}/distributions/{distribution.id}",
            data={"format": "geojson", "type": distribution.type},
        )

        assert response.status_code == 400
        assert "revision flow" in response.data

        distribution.refresh_from_db()
        assert distribution.format == ("csv" if distribution.download_url else None)

    def test_distribution_delete_fails_on_published_contract_requires_revision_flow(
        self, orm_product, orm_team, client_with_token
    ):
        contract = orm_product.contracts.filter(publication_status="P").first()
        assert contract is not None
        distribution = contract.distributions.order_by("id").last()
        assert distribution is not None

        response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_product.id}/contracts/{contract.id}/distributions/{distribution.id}"
        )

        assert response.status_code == 400
        assert "revision flow" in response.data

        contract.refresh_from_db()
        assert contract.distributions.count() == 2

    def test_distribution_detail(self, orm_product, api_client):
        contract_id = orm_product.contracts.first().id
        distribution_id = orm_product.contracts.first().distributions.first().id
        response = api_client.get(
            f"/products/{orm_product.id}/contracts/{contract_id}/distributions/{distribution_id}"
        )
        assert response.status_code == 200
        assert response.data["type"] == "F"

    def test_distribution_detail_404(self, orm_product, api_client):
        contract_id = orm_product.contracts.first().id
        response = api_client.get(
            f"/products/{orm_product.id}/contracts/{contract_id}/distributions/1337"
        )
        assert response.status_code == 404

    def test_distribution_detail_draft_non_team_401(self, orm_draft_product, api_client):
        contract_id = orm_draft_product.contracts.first().id
        distribution_id = orm_draft_product.contracts.first().distributions.first().id
        response = api_client.get(
            f"/products/{orm_draft_product.id}/contracts/{contract_id}/distributions/{distribution_id}"
        )
        assert response.status_code == 401

    def test_distribution_detail_draft_team_200(
        self, orm_draft_product, orm_team, client_with_token
    ):
        contract_id = orm_draft_product.contracts.first().id
        distribution_id = orm_draft_product.contracts.first().distributions.first().id
        response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_draft_product.id}/contracts/{contract_id}/distributions/{distribution_id}"
        )
        assert response.status_code == 200

    def test_distribution_create(self, orm_product, orm_team, client_with_token):
        contract = orm_product.contracts.filter(publication_status="D").first()
        assert contract is not None
        data = {"format": "pdf", "type": "F"}
        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract.id}/distributions",
            data=data,
        )
        assert response.status_code == 201

    def test_live_distribution_create_fails_on_published_contract_requires_revision_flow(
        self, orm_product, orm_team, client_with_token
    ):
        contract = orm_product.contracts.filter(publication_status="P").first()
        assert contract is not None

        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract.id}/distributions",
            data={"format": "geojson", "type": "F"},
        )

        assert response.status_code == 400
        assert "revision flow" in response.data
        contract.refresh_from_db()
        assert contract.distributions.count() == 2

    def test_distribution_create_empty(self, orm_product, orm_team, client_with_token):
        contract = orm_product.contracts.filter(publication_status="D").first()
        assert contract is not None
        data = {}
        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract.id}/distributions",
            data=data,
        )
        assert response.status_code == 201

    def test_distribution_create_not_allowed(self, orm_product, orm_other_team, client_with_token):
        contract_id = orm_product.contracts.first().id
        data = {"format": "csv", "type": "F"}
        response = client_with_token([orm_other_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract_id}/distributions",
            data=data,
        )
        assert response.status_code == 403

    def test_distribution_invalid_filename_extension(
        self, orm_product, orm_other_team, client_with_token
    ):
        contract_id = orm_product.contracts.first().id
        data = {"format": "csv", "type": "F", "filename": "test.invalid"}
        response = client_with_token([orm_other_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract_id}/distributions",
            data=data,
        )
        assert response.status_code == 400
        assert "Filename must end with one of the following extensions" in response.data

    def test_distribution_filename_without_extension(
        self, orm_product, orm_other_team, client_with_token
    ):
        contract_id = orm_product.contracts.first().id
        data = {"format": "csv", "type": "F", "filename": "testcsv"}
        response = client_with_token([orm_other_team.scope]).post(
            f"/products/{orm_product.id}/contracts/{contract_id}/distributions",
            data=data,
        )
        assert response.status_code == 400
        assert "Filename must end with one of the following extensions" in response.data

    def test_distribution_update(self, orm_draft_product, orm_team, client_with_token):
        contract_id = orm_draft_product.contracts.first().id
        distribution_id = orm_draft_product.contracts.first().distributions.first().id
        data = {"format": "json", "type": "F"}
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}/contracts/{contract_id}/distributions/{distribution_id}",
            data=data,
        )
        assert response.status_code == 200
        assert response.data["format"] == "json"

    def test_distribution_patch_and_then_get(self, orm_draft_product, orm_team, client_with_token):
        contract_id = orm_draft_product.contracts.first().id
        distribution_id = orm_draft_product.contracts.first().distributions.first().id
        data = {
            "format": "csv",
            "type": "F",
            "filename": "test.csv",
            "refresh_period": {"frequency": 3, "unit": "DAY"},
        }
        url = (
            f"/products/{orm_draft_product.id}/contracts/{contract_id}/"
            f"distributions/{distribution_id}"
        )
        client_with_token([orm_team.scope]).patch(
            url,
            data=data,
        )
        response = client_with_token([orm_team.scope]).get(url)
        assert response.status_code == 200
        for k, v in data.items():
            assert response.data[k] == v

    def test_distribution_update_not_allowed(self, orm_draft_product, client_with_token):
        contract_id = orm_draft_product.contracts.first().id
        distribution_id = orm_draft_product.contracts.first().distributions.first().id
        data = {"format": "docx", "type": "F"}
        response = client_with_token([]).patch(
            f"/products/{orm_draft_product.id}/contracts/{contract_id}/distributions/{distribution_id}",
            data=data,
        )
        assert response.status_code == 401

    def test_distribution_delete(self, orm_draft_product, orm_team, client_with_token):
        contract_id = orm_draft_product.contracts.first().id
        distribution_id = orm_draft_product.contracts.first().distributions.first().id
        response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_draft_product.id}/contracts/{contract_id}/distributions/{distribution_id}"
        )
        assert response.status_code == 204

        orm_draft_product.refresh_from_db()
        orm_contract = orm_draft_product.contracts.first()
        assert not orm_contract.distributions.filter(pk=distribution_id).exists()

    def test_distribution_delete_not_allowed(
        self, orm_draft_product, orm_other_team, client_with_token
    ):
        contract_id = orm_draft_product.contracts.first().id
        distribution_id = orm_draft_product.contracts.first().distributions.first().id
        response = client_with_token([orm_other_team.scope]).delete(
            f"/products/{orm_draft_product.id}/contracts/{contract_id}/distributions/{distribution_id}"
        )
        assert response.status_code == 403

        orm_draft_product.refresh_from_db()
        orm_contract = orm_draft_product.contracts.first()
        assert orm_contract.distributions.filter(pk=distribution_id).exists()

    def test_service_list(self, orm_product, api_client):
        response = api_client.get(f"/products/{orm_product.id}/services")

        assert response.status_code == 200
        assert len(response.data) == 1

    def test_service_list_draft_non_team_401(self, orm_draft_product, api_client):
        response = api_client.get(f"/products/{orm_draft_product.id}/services")

        assert response.status_code == 401

    def test_service_list_draft_team_200(self, orm_draft_product, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_draft_product.id}/services"
        )

        assert response.status_code == 200

    def test_service_detail(self, orm_product, api_client):
        response = api_client.get(
            f"/products/{orm_product.id}/services/{orm_product.services.first().id}"
        )

        assert response.status_code == 200
        assert response.data["id"] == orm_product.services.first().id

    def test_service_detail_draft_non_team_401(self, orm_draft_product, api_client):
        response = api_client.get(
            f"/products/{orm_draft_product.id}/services/{orm_draft_product.services.first().id}"
        )

        assert response.status_code == 401

    def test_service_detail_draft_team_200(self, orm_draft_product, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_draft_product.id}/services/{orm_draft_product.services.first().id}"
        )

        assert response.status_code == 200

    def test_service_create(self, orm_draft_product, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_draft_product.id}/services",
            data={
                "type": "REST",
                "endpoint_url": "https://api.data.amsterdam.nl/v1/bomen/v2",
            },
        )
        assert response.status_code == 201

    def test_service_create_empty(self, orm_draft_product, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_draft_product.id}/services",
            data={},
        )
        assert response.status_code == 201

    def test_service_create_fails_on_published_product(
        self, orm_product, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/services",
            data={
                "type": "REST",
                "endpoint_url": "https://api.data.amsterdam.nl/v1/bomen/v2",
            },
        )

        assert response.status_code == 400
        assert "service revision flow" in response.data

    def test_service_revision_update_keeps_live_service_unchanged_and_exposes_metadata(
        self, orm_product, orm_team, client_with_token, script_prefix
    ):
        live_service_id = orm_product.services.first().id

        update_response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision/services/{live_service_id}",
            data={"type": "WMS"},
        )

        assert update_response.status_code == 200
        assert update_response.data["id"] == live_service_id
        assert update_response.data["type"] == "WMS"

        live_detail_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/services/{live_service_id}"
        )
        assert live_detail_response.status_code == 200
        assert live_detail_response.data["type"] == "REST"
        assert live_detail_response.data["has_revision"] is True
        assert live_detail_response.data["revision_url"] == (
            f"http://testserver{script_prefix}/products/{orm_product.id}"
            f"/revision/services/{live_service_id}"
        )

        revision_detail_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/revision/services/{live_service_id}"
        )
        assert revision_detail_response.status_code == 200
        assert revision_detail_response.data["type"] == "WMS"

    def test_product_revision_patch_ignores_embedded_service_mutation(
        self, orm_product, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={
                "description": "a fancy product",
                "services": [{"type": "WMS"}],
            },
        )

        assert response.status_code == 200
        assert response.data["description"] == "a fancy product"

        revision_services_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/revision/services"
        )
        assert revision_services_response.status_code == 200
        assert len(revision_services_response.data) == 1
        assert revision_services_response.data[0]["type"] == "REST"

    def test_service_revision_create_is_staged_only(
        self, orm_product, orm_team, client_with_token
    ):
        live_service_id = orm_product.services.first().id

        create_response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/revision/services",
            data={
                "type": "WFS",
                "endpoint_url": "https://api.data.amsterdam.nl/v1/bomen/wfs",
            },
        )
        assert create_response.status_code == 201
        assert create_response.data["id"] < 0
        draft_service_id = create_response.data["id"]

        revision_list_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/revision/services"
        )
        assert revision_list_response.status_code == 200
        assert {service["id"] for service in revision_list_response.data} == {
            live_service_id,
            draft_service_id,
        }

        live_list_response = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/services"
        )
        assert live_list_response.status_code == 200
        assert [service["id"] for service in live_list_response.data] == [live_service_id]

    def test_service_revision_delete_removes_only_staged_service(
        self, orm_product, orm_team, client_with_token
    ):
        live_service_id = orm_product.services.first().id

        create_response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/revision/services",
            data={
                "type": "WFS",
                "endpoint_url": "https://api.data.amsterdam.nl/v1/bomen/wfs",
            },
        )
        assert create_response.status_code == 201
        draft_service_id = create_response.data["id"]

        delete_response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_product.id}/revision/services/{draft_service_id}"
        )
        assert delete_response.status_code == 204

        revision_list_after_delete = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/revision/services"
        )
        assert revision_list_after_delete.status_code == 200
        assert [service["id"] for service in revision_list_after_delete.data] == [live_service_id]

    def test_service_revision_publish_updates_live_service(
        self, orm_product, orm_team, client_with_token
    ):
        live_service_id = orm_product.services.first().id

        update_response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision/services/{live_service_id}",
            data={"type": "WMS"},
        )
        assert update_response.status_code == 200

        publish_response = client_with_token([orm_team.scope]).post(
            f"/products/{orm_product.id}/revision/publish",
            data={},
        )
        assert publish_response.status_code == 200

        published_live_detail = client_with_token([orm_team.scope]).get(
            f"/products/{orm_product.id}/services/{live_service_id}"
        )
        assert published_live_detail.status_code == 200
        assert published_live_detail.data["type"] == "WMS"

    def test_service_update(self, orm_draft_product, orm_team, client_with_token):
        service_id = orm_draft_product.services.first().id
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}/services/{service_id}",
            data={"type": "WMS"},
        )
        assert response.status_code == 200

    def test_service_update_fails_on_published_product(
        self, orm_product, orm_team, client_with_token
    ):
        service_id = orm_product.services.first().id
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/services/{service_id}", data={"type": "WMS"}
        )
        assert response.status_code == 400
        assert orm_product.services.first().type != "WMS"

    @pytest.mark.parametrize(
        "data",
        [
            {"type": "API"},  # Wrong type
        ],
    )
    def test_service_update_bad_data(self, data, orm_draft_product, orm_team, client_with_token):
        service_id = orm_draft_product.services.first().id
        response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_draft_product.id}/services/{service_id}", data=data
        )
        assert response.status_code == 400

    def test_service_delete(self, orm_draft_product, orm_team, client_with_token):
        # first delete the distribution referencing the service:
        contract = orm_draft_product.contracts.first()
        distribution_id = contract.distributions.first().id
        client_with_token([orm_team.scope]).delete(
            f"/products/{orm_draft_product.id}/contracts/{contract.id}/distributions/{distribution_id}"
        )
        # delete the service:
        service_id = orm_draft_product.services.first().id
        response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_draft_product.id}/services/{service_id}"
        )

        assert response.status_code == 204
        orm_draft_product.refresh_from_db()
        assert len(orm_draft_product.services.all()) == 0

    def test_service_delete_fails_on_published_product(
        self, orm_product, orm_team, client_with_token
    ):
        # first delete the distribution referencing the service:
        contract = orm_product.contracts.first()
        distribution_id = contract.distributions.first().id
        client_with_token([orm_team.scope]).delete(
            f"/products/{orm_product.id}/contracts/{contract.id}/distributions/{distribution_id}"
        )
        # delete the service:
        service_id = orm_product.services.first().id
        response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_product.id}/services/{service_id}"
        )

        assert response.status_code == 400

    def test_service_delete_allowed(self, orm_draft_product, orm_team, client_with_token):
        service_id = orm_draft_product.services.first().id
        response = client_with_token([orm_team.scope]).delete(
            f"/products/{orm_draft_product.id}/services/{service_id}"
        )

        assert response.status_code == 204
        orm_draft_product.refresh_from_db()
        assert len(orm_draft_product.services.all()) == 0

    def test_me_with_scopes(self, orm_product, orm_team, orm_other_team, client_with_token):
        response = client_with_token([orm_team.scope]).get("/me")

        assert response.status_code == 200
        # team
        assert len(response.data["teams"]) == 1
        assert response.data["teams"][0]["name"] == orm_team.name
        assert "acronym" in response.data["teams"][0]
        # product
        assert len(response.data["products"]["results"]) == 1
        assert response.data["products"]["results"][0]["name"] == orm_product.name
        assert response.data["products"]["results"][0]["created_at"] == orm_product.created_at
        for key in [
            "team_id",
            "id",
            "type",
            "last_updated",
            "created_at",
            "publication_status",
            "has_revision",
            "revision_url",
            "contracts",
        ]:
            assert key in response.data["products"]["results"][0]
        # contract
        assert len(response.data["products"]["results"][0]["contracts"]) == 2
        for key in [
            "id",
            "name",
            "privacy_level",
            "confidentiality",
            "last_updated",
            "publication_status",
            "has_revision",
            "revision_url",
        ]:
            assert key in response.data["products"]["results"][0]["contracts"][0]

    def test_me_includes_product_revision_metadata(
        self, orm_product, orm_team, client_with_token, script_prefix
    ):
        patch_response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/revision",
            data={"name": "New Name"},
        )
        assert patch_response.status_code == 200, patch_response.data

        response = client_with_token([orm_team.scope]).get("/me")

        assert response.status_code == 200
        product = response.data["products"]["results"][0]
        assert product["has_revision"] is True
        assert product["revision_url"] == (
            f"http://testserver{script_prefix}/products/{orm_product.id}/revision"
        )

    def test_me_includes_contract_revision_metadata(
        self, orm_product, orm_team, client_with_token, script_prefix
    ):
        contract_id = orm_product.contracts.first().id

        patch_response = client_with_token([orm_team.scope]).patch(
            f"/products/{orm_product.id}/contracts/{contract_id}/revision",
            data={"name": "New Name"},
        )
        assert patch_response.status_code == 200, patch_response.data

        response = client_with_token([orm_team.scope]).get("/me")

        assert response.status_code == 200
        contract = response.data["products"]["results"][0]["contracts"][0]
        assert contract["has_revision"] is True
        assert contract["revision_url"] == (
            f"http://testserver{script_prefix}/products/{orm_product.id}"
            f"/contracts/{contract_id}/revision"
        )

    def test_revision_urls_without_pending_revision(
        self, orm_product, orm_draft_product, orm_team, client_with_token, script_prefix
    ):
        client = client_with_token([orm_team.scope])
        base_url = f"http://testserver{script_prefix}"

        for product in (orm_product, orm_draft_product):
            suffix = "/revision" if product.publication_status == "P" else ""
            response = client.get(f"/products/{product.id}")
            assert response.status_code == 200
            assert response.data["has_revision"] is False
            assert response.data["revision_url"] == f"{base_url}/products/{product.id}{suffix}"

            for contract in product.contracts.all():
                suffix = "/revision" if contract.publication_status == "P" else ""
                response = client.get(f"/products/{product.id}/contracts/{contract.id}")
                assert response.status_code == 200
                assert response.data["has_revision"] is False
                assert response.data["revision_url"] == (
                    f"{base_url}/products/{product.id}/contracts/{contract.id}{suffix}"
                )

        response = client.get("/me")
        assert response.status_code == 200
        assert len(response.data["products"]["results"]) == 2
        for product in response.data["products"]["results"]:
            suffix = "/revision" if product["publication_status"] == "P" else ""
            assert product["has_revision"] is False
            assert product["revision_url"] == f"{base_url}/products/{product['id']}{suffix}"
            for contract in product["contracts"]:
                suffix = "/revision" if contract["publication_status"] == "P" else ""
                assert contract["has_revision"] is False
                assert contract["revision_url"] == (
                    f"{base_url}/products/{product['id']}/contracts/{contract['id']}{suffix}"
                )

    def test_me_admin_scope(
        self, orm_product, orm_product2, orm_team, orm_other_team, client_with_token
    ):
        response = client_with_token([settings.ADMIN_ROLE_NAME]).get("/me")

        assert response.status_code == 200
        # all teams in response
        assert len(response.data["teams"]) == 2
        assert {team["name"] for team in response.data["teams"]} == {
            orm_team.name,
            orm_other_team.name,
        }
        # all products of all teams in response
        assert len(response.data["products"]["results"]) == 2
        assert {product["name"] for product in response.data["products"]["results"]} == {
            orm_product.name,
            orm_product2.name,
        }

    @pytest.mark.parametrize(
        "query_string,expected",
        [
            ("", ("http://testserver/me?page=2", None, 10)),
            ("?page=2", ("http://testserver/me?page=3", "http://testserver/me", 10)),
            ("?pagesize=50", (None, None, 26)),
            ("?page=2&pagesize=20", (None, "http://testserver/me?pagesize=20", 6)),
        ],
    )
    def test_me_pagination(
        self, many_orm_products, orm_team, client_with_token, query_string, expected
    ):
        response = client_with_token([orm_team.scope]).get(f"/me{query_string}")

        assert response.status_code == 200
        products = response.data["products"]
        assert products["next"] == expected[0]
        assert products["previous"] == expected[1]
        assert len(products["results"]) == expected[2]

    def test_me_pagination_invalid_page(self, many_orm_products, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).get("/me?page=5")

        assert response.status_code == 404
        assert response.data == "Page not found: 5. Page must be between 1 and 3 (inclusive)."

    def test_me_without_scopes(self, orm_product, orm_team, orm_other_team, client_with_token):
        response = client_with_token([]).get("/me")

        assert response.status_code == 200
        assert response.data == {
            "teams": [],
            "products": {"count": 0, "next": None, "previous": None, "results": []},
        }

    def test_me_default_product_order(self, many_orm_products, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).get("/me")
        assert response.status_code == 200
        products = response.data["products"]["results"]
        assert products[0]["last_updated"] > products[1]["last_updated"]

    def test_me_custom_product_order(self, many_orm_products, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).get("/me?order=name")
        assert response.status_code == 200
        products = response.data["products"]["results"]
        assert products[0]["name"] == "naam a"

    def test_me_bad_request(self, many_orm_products, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).get("/me?language=FR")
        assert response.status_code == 400
        assert "Input should be 'NL' or 'EN'" in response.data

    def test_me_includes_unpublished_products_by_default(
        self, many_orm_products, non_published_products, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).get("/me?pagesize=50")
        assert response.status_code == 200
        assert response.data["products"]["count"] == 30
        for product in response.data["products"]["results"]:
            assert (
                product["revision_url"] == f"http://testserver/products/{product['id']}/revision"
                if product["publication_status"] == "P"
                else f"http://testserver/products/{product['id']}"
            )

    def test_me_can_filter_on_publication_status(
        self, many_orm_products, non_published_products, orm_team, client_with_token
    ):
        response = client_with_token([orm_team.scope]).get("/me?publication_status=D")
        assert response.status_code == 200
        assert response.data["products"]["count"] == 1

    @pytest.mark.parametrize("type", ["D", "I"])
    def test_me_can_filter_on_product_type(
        self, many_orm_products, orm_team, client_with_token, type
    ):
        response = client_with_token([orm_team.scope]).get(f"/me?product_type={type}")
        assert response.status_code == 200
        assert response.data["products"]["count"] == 13

    def test_me_can_search(self, many_orm_products, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).get("/me?q=z")
        assert response.status_code == 200
        assert response.data["products"]["count"] == 1
        assert response.data["products"]["results"][0]["name"] == "naam z"

    def test_me_can_filter_on_schema_url(self, many_orm_products, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).get("/me?has_schema_url=false")
        assert response.status_code == 200
        assert response.data["products"]["count"] == 0

    def test_me_fields_parameter(self, many_orm_products, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).get(
            "/me?fields=name,publication_status,other_identifier"
        )
        assert response.status_code == 200
        for product in response.data["products"]["results"]:
            assert set(product.keys()) == {"id", "name", "publication_status", "other_identifier"}

    def test_me_fields_parameter_all(self, many_orm_products, orm_team, client_with_token):
        response = client_with_token([orm_team.scope]).get("/me?fields=*")
        assert response.status_code == 200
        for product in response.data["products"]["results"]:
            assert set(product.keys()) == {
                "id",
                "name",
                "team_id",
                "type",
                "publication_status",
                "last_updated",
                "created_at",
                "source_last_updated",
                "other_identifier",
                "has_revision",
                "revision_url",
                "contracts",
            }
