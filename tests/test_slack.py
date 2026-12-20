import struct
from pathlib import Path

import pytest
from channels.slack import (
    AGENT_ICONS,
    DEFAULT_AGENT_ICON,
    DEFAULT_SLACK_APP_NAME,
    agent_icon_path,
    deployment_suffix,
    slack_app_name,
)

CHANNELS = Path(__file__).resolve().parent.parent / "channels"
# What the MDA build accepts as a Slack channel icon.
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
SLACK_ICON_MAX_BYTES = 1_000_000

KEY = "lsv2_sk_example"
OTHER_KEY = "lsv2_sk_other"


@pytest.mark.parametrize(
    ("agent_name", "deployment_key", "want"),
    [
        pytest.param("Jarvis", KEY, "Jarvis", id="given name"),
        pytest.param("  Jarvis  ", KEY, "Jarvis", id="spaces around"),
        pytest.param("a" * 40, KEY, "a" * 35, id="longer than Slack allows"),
        pytest.param("a" * 34 + " bcd", KEY, "a" * 34, id="cut at a space"),
        pytest.param(
            "", KEY, f"{DEFAULT_SLACK_APP_NAME}-{deployment_suffix(KEY)}", id="not set"
        ),
        pytest.param(
            "   ",
            KEY,
            f"{DEFAULT_SLACK_APP_NAME}-{deployment_suffix(KEY)}",
            id="only spaces",
        ),
        pytest.param("", "", DEFAULT_SLACK_APP_NAME, id="no name and no key"),
    ],
)
def test_the_slack_app_takes_the_agent_name(
    agent_name: str, deployment_key: str, want: str
) -> None:
    assert slack_app_name(agent_name, deployment_key) == want


def test_the_default_name_differs_by_deployment_and_stays_the_same_per_deployment() -> None:
    assert slack_app_name("", KEY) == slack_app_name("", KEY)
    assert slack_app_name("", KEY) != slack_app_name("", OTHER_KEY)
    assert len(slack_app_name("", KEY)) <= 35
    assert KEY not in slack_app_name("", KEY)


@pytest.mark.parametrize("agent_icon", AGENT_ICONS)
def test_every_agent_icon_is_a_png_the_build_accepts(agent_icon: str) -> None:
    image = (CHANNELS / agent_icon_path(agent_icon)).read_bytes()

    assert image[:8] == PNG_SIGNATURE
    assert image[12:16] == b"IHDR"
    assert struct.unpack(">II", image[16:24]) == (512, 512)
    assert len(image) <= SLACK_ICON_MAX_BYTES


@pytest.mark.parametrize(
    ("agent_icon", "want"),
    [
        pytest.param("puffin-dark", "icons/puffin-dark.png", id="picked"),
        pytest.param(" heron-light ", "icons/heron-light.png", id="spaces around"),
        pytest.param("", f"icons/{DEFAULT_AGENT_ICON}.png", id="not set"),
        pytest.param("   ", f"icons/{DEFAULT_AGENT_ICON}.png", id="only spaces"),
    ],
)
def test_the_slack_app_takes_the_picked_icon(agent_icon: str, want: str) -> None:
    assert agent_icon_path(agent_icon) == want


@pytest.mark.parametrize("agent_icon", ["robin-light", "puffin", "Puffin-Dark"])
def test_an_unknown_icon_names_the_ones_setup_offers(agent_icon: str) -> None:
    with pytest.raises(ValueError, match="jay-light, jay-dark"):
        agent_icon_path(agent_icon)
