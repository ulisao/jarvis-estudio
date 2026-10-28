import pytest
from django.contrib.auth import get_user_model


@pytest.fixture
def staff_client(client, db):
    user = get_user_model().objects.create_user("ulises", password="x", is_staff=True)
    client.force_login(user)
    return client


@pytest.fixture
def user_client(client, db):
    user = get_user_model().objects.create_user("otro", password="x", is_staff=False)
    client.force_login(user)
    return client
