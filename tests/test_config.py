import json

import pytest

from app.config import ConfigError, load_settings


def test_defaults_use_shared_umbrel_dns_and_no_tunnel() -> None:
    settings = load_settings({})
    assert settings.crafty_url == "https://crafty_server_1:8443"
    assert settings.playit_url == "http://host.docker.internal:18888"
    assert settings.minecraft.host == "crafty_server_1"
    assert settings.minecraft.port == 25565
    assert settings.tunnels == ()
    assert settings.tunnel is None
    assert settings.extra_http_targets == ()
    assert settings.widget_refresh_seconds == 30
    assert settings.verify_tls is False


def test_explicit_targets_and_ipv6_are_normalized() -> None:
    settings = load_settings(
        {
            "CRAFTY_URL": "HTTPS://Example_1:8443/",
            "PLAYIT_URL": "http://[::1]:1470",
            "MINECRAFT_HOST": "127.0.0.1",
            "MINECRAFT_PORT": "25570",
            "PLAYIT_TUNNEL_HOST": "TUNNEL.EXAMPLE.COM.",
            "PLAYIT_TUNNEL_PORT": "30000",
            "VERIFY_TLS": "true",
        }
    )
    assert settings.crafty_url == "https://example_1:8443"
    assert settings.playit_url == "http://[::1]:1470"
    assert settings.minecraft.port == 25570
    assert [(tunnel.host, tunnel.port) for tunnel in settings.tunnels] == [
        ("tunnel.example.com", 30000)
    ]
    assert settings.tunnel is settings.tunnels[0]
    assert settings.verify_tls is True


def test_additional_http_targets_are_fixed_and_bounded() -> None:
    settings = load_settings(
        {
            "EXTRA_HTTP_TARGETS": (
                "nas=Storage dashboard|http://nas_server_1:5000,"
                "router=Router|https://192.168.1.1"
            )
        }
    )
    assert [(item.id, item.name, item.url) for item in settings.extra_http_targets] == [
        ("nas", "Storage dashboard", "http://nas_server_1:5000"),
        ("router", "Router", "https://192.168.1.1"),
    ]


def test_playit_tunnels_json_is_canonical_and_ordered() -> None:
    settings = load_settings(
        {
            "PLAYIT_TUNNELS": json.dumps(
                [
                    {"host": "First.Example.", "port": 25565},
                    {"host": "second.example", "port": 25566},
                ]
            )
        }
    )
    assert [(tunnel.host, tunnel.port) for tunnel in settings.tunnels] == [
        ("first.example", 25565),
        ("second.example", 25566),
    ]
    assert settings.tunnel is settings.tunnels[0]


def test_empty_playit_tunnels_array_means_no_tunnels() -> None:
    settings = load_settings({"PLAYIT_TUNNELS": "[]"})
    assert settings.tunnels == ()
    assert settings.tunnel is None


def test_legacy_single_tunnel_fallback_still_works() -> None:
    settings = load_settings(
        {"PLAYIT_TUNNEL_HOST": "legacy.example", "PLAYIT_TUNNEL_PORT": "30000"}
    )
    assert [(tunnel.host, tunnel.port) for tunnel in settings.tunnels] == [
        ("legacy.example", 30000)
    ]


def test_canonical_and_legacy_tunnels_are_ambiguous() -> None:
    with pytest.raises(ConfigError, match="legacy"):
        load_settings(
            {"PLAYIT_TUNNELS": "[]", "PLAYIT_TUNNEL_HOST": "legacy.example"}
        )


@pytest.mark.parametrize(
    "value",
    [
        "not-json",
        '{"host": "one.example"}',
        '{"host": "one.example", "port": 25565}',
        '["one.example"]',
        '[{"host": 1, "port": 25565}]',
        '[{"host": "one.example", "port": "25565"}]',
        '[{"host": "one.example", "port": 25565.0}]',
        '[{"host": "bad host", "port": 25565}]',
        '[{"host": "one.example", "port": 0}]',
        '[{"host": "one.example", "port": 65536}]',
        '[{"host": "one.example", "port": 25565, "extra": true}]',
        (
            '[{"host": "one.example", "port": 25565}, '
            '{"host": "ONE.example", "port": 25565}]'
        ),
    ],
)
def test_invalid_playit_tunnels_are_rejected(value: str) -> None:
    with pytest.raises(ConfigError):
        load_settings({"PLAYIT_TUNNELS": value})


def test_playit_tunnels_count_is_limited() -> None:
    value = json.dumps(
        [{"host": f"host-{index}.example", "port": 25565} for index in range(17)]
    )
    with pytest.raises(ConfigError, match="at most 16"):
        load_settings({"PLAYIT_TUNNELS": value})


def test_playit_tunnels_input_is_bounded() -> None:
    value = "[" + " " * (16 * 1024 + 1) + "]"
    with pytest.raises(ConfigError, match="16 KiB"):
        load_settings({"PLAYIT_TUNNELS": value})


@pytest.mark.parametrize(
    ("variable", "value"),
    [
        ("CRAFTY_URL", "file:///etc/passwd"),
        ("CRAFTY_URL", "https://user:password@example.com"),
        ("CRAFTY_URL", "https://example.com/admin"),
        ("CRAFTY_URL", "https://example.com/?next=http://other"),
        ("CRAFTY_URL", "https://exa mple.com"),
        ("CRAFTY_URL", "https://münich.example"),
        ("PLAYIT_URL", "http://example.com:99999"),
        ("MINECRAFT_HOST", "bad/host"),
        ("MINECRAFT_PORT", "0"),
        ("MINECRAFT_PORT", "65536"),
        ("MINECRAFT_PORT", "25565.5"),
        ("HTTP_TIMEOUT_SECONDS", "nan"),
        ("HTTP_TIMEOUT_SECONDS", "inf"),
        ("PROTOCOL_TIMEOUT_SECONDS", "0"),
        ("CACHE_SECONDS", "301"),
        ("WIDGET_REFRESH_SECONDS", "30.5"),
        ("WIDGET_REFRESH_SECONDS", "4"),
        ("VERIFY_TLS", "maybe"),
        ("HTTP_MAX_BYTES", "1023"),
        ("PROTOCOL_MAX_BYTES", "2097153"),
    ],
)
def test_invalid_environment_is_rejected(variable: str, value: str) -> None:
    with pytest.raises(ConfigError):
        load_settings({variable: value})


@pytest.mark.parametrize(
    "value",
    [
        "missing-separator",
        "crafty=Replacement|http://other:80",
        "Bad_ID=Name|http://other:80",
        "one=Name|http://other:80,one=Again|http://other:81",
        "one=Name|http://user:secret@other:80",
        "one=Name|http://other:80/private",
        "one=bad\nname|http://other:80",
        "one=Name|http://other:80,",
    ],
)
def test_invalid_extra_targets_are_rejected(value: str) -> None:
    with pytest.raises(ConfigError):
        load_settings({"EXTRA_HTTP_TARGETS": value})


def test_extra_target_count_is_limited() -> None:
    value = ",".join(f"target-{i}=Target {i}|http://host-{i}:80" for i in range(9))
    with pytest.raises(ConfigError, match="at most 8"):
        load_settings({"EXTRA_HTTP_TARGETS": value})
