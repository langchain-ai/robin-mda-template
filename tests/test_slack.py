import pytest
from channels.slack import DEFAULT_SLACK_APP_NAME, deployment_suffix, slack_app_name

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
