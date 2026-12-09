import pytest


async def post(client, csrf, path, payload):
    return await client.post(f"/api/inventory/{path}", headers={"X-CSRF-Token": csrf}, json=payload)


@pytest.mark.parametrize(
    "address",
    ["fe80::1%eth0", "2001:db8::5%foo", "2001:db8::5% ", "fe80::1%" + "a" * 200],
)
async def test_ip_addresses_with_a_zone_are_rejected(empty_inventory_client, address) -> None:
    client, csrf = empty_inventory_client
    assert (await post(client, csrf, "ip-addresses", {"address": address})).status_code == 422
    device = await post(
        client,
        csrf,
        "devices",
        {"name": "srv", "device_type": "server", "interface": {"ip_address": address}},
    )
    assert device.status_code == 422


async def test_zone_and_mapped_forms_cannot_duplicate_an_address(empty_inventory_client) -> None:
    client, csrf = empty_inventory_client
    assert (
        await post(client, csrf, "ip-addresses", {"address": "192.168.1.10"})
    ).status_code == 201
    mapped = await post(client, csrf, "ip-addresses", {"address": "::ffff:c0a8:010a"})
    assert mapped.status_code == 422
    assert "192.168.1.10" in str(mapped.json())


@pytest.mark.parametrize("cidr", ["2001:db8::%x/64", "fe80::%eth0/64", "::ffff:192.168.1.0/120"])
async def test_networks_with_a_zone_or_mapped_prefix_are_rejected(
    empty_inventory_client, cidr
) -> None:
    client, csrf = empty_inventory_client
    response = await post(client, csrf, "networks", {"cidr": cidr, "name": "lan"})
    assert response.status_code == 422


async def test_padded_addresses_are_trimmed_and_blank_gateways_mean_none(
    empty_inventory_client,
) -> None:
    client, csrf = empty_inventory_client
    network = await post(
        client, csrf, "networks", {"cidr": " 10.20.0.0/24 ", "name": "lan", "gateway": "   "}
    )
    assert network.status_code == 201
    assert network.json()["cidr"] == "10.20.0.0/24"
    assert network.json()["gateway"] is None

    address = await post(
        client,
        csrf,
        "ip-addresses",
        {"address": " 10.20.0.5\n", "network_id": network.json()["id"]},
    )
    assert address.status_code == 201
    assert address.json()["address"] == "10.20.0.5"


async def test_cidr_change_cannot_turn_assigned_ips_into_reserved_addresses(
    empty_inventory_client,
) -> None:
    client, csrf = empty_inventory_client
    network = (await post(client, csrf, "networks", {"cidr": "10.0.0.0/16", "name": "lan"})).json()
    for address in ("10.0.1.0", "10.0.1.255"):
        created = await post(
            client, csrf, "ip-addresses", {"address": address, "network_id": network["id"]}
        )
        assert created.status_code == 201

    response = await client.patch(
        f"/api/inventory/networks/{network['id']}",
        headers={"X-CSRF-Token": csrf},
        json={"cidr": "10.0.1.0/24"},
    )

    assert response.status_code == 422
    assert "10.0.1.0" in response.json()["detail"]


async def test_import_rejects_network_and_broadcast_addresses(empty_inventory_client) -> None:
    client, csrf = empty_inventory_client
    backup = {
        "format": "ae-netscope.inventory.v1",
        "vlans": [],
        "networks": [{"id": 1, "cidr": "10.0.0.0/30", "name": "p2p", "gateway": "10.0.0.0"}],
        "devices": [],
        "interfaces": [],
        "ip_addresses": [
            {"id": 1, "address": "10.0.0.3", "network_id": 1},
            {"id": 2, "address": "10.0.0.1", "network_id": 1},
        ],
        "services": [],
    }

    preview = (
        await client.post(
            "/api/inventory/import/preview", headers={"X-CSRF-Token": csrf}, json=backup
        )
    ).json()

    assert preview["valid"] is False
    errors = " ".join(preview["errors"])
    assert "Gateway 10.0.0.0" in errors
    assert "IP 10.0.0.3" in errors
    assert "10.0.0.1 " not in errors
