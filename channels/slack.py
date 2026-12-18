"""Slack, through the deployment's own Slack app: a mention or a direct message starts a
run, later messages in that thread start more, and MDA posts the agent's answer in the
thread."""

from managed_deepagents import channels

channel = channels.slack(
    transport="channel_service",
    app={"name": "langchain-ai-robin-mda-template"},
    trigger_mode="thread",
)
