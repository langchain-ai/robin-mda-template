# Robin in Slack

Robin's coding agent as one Managed Deep Agent.
Mention it in Slack, it works in a sandbox, and it answers in the thread.

## Set it up

1. Add `LANGSMITH_ENDPOINT` and `LANGSMITH_WORKSPACE_ID` to `.env` in this folder.
   Outside US prod, also add `LANGSMITH_GATEWAY_BASE_URL`, for example `https://dev.gateway.smith.langchain.com`.
1. Add `ANTHROPIC_API_KEY` to your workspace's secrets in LangSmith.
1. Run `uv run mda deploy`.
1. When it asks, create the Slack app and install it in your workspace.
1. When it asks, create the GitHub App and install it on the repositories Robin may use.
   Install it on one account only: Robin's commands fail until it is installed, and when it is installed on several.
1. Invite Robin to a Slack channel and mention it.

## Inputs

The template reads these variables when it builds and when it runs.

| Variable | What it sets | Without it |
| --- | --- | --- |
| `AGENT_NAME` | The name the agent calls itself, and the Slack app's name, cut to Slack's 35 characters. | `langchain-ai-robin-` and 4 characters that differ for each deployment, such as `langchain-ai-robin-3f9a` |
| `TOOL_KIT_ID` | The tool kit Robin uses. | Each person's own tools |
| `LANGSMITH_GATEWAY_BASE_URL` | The model gateway. | The US prod gateway |
| `MODEL_ID` | The model every run calls through the gateway, as `provider:model`, for example `openai:gpt-6.2-sol`. The provider is `anthropic`, `openai`, `fireworks` or `xai`, and its key must be in your workspace's secrets. | `anthropic:claude-opus-5-5` |

`template.json` tells LangSmith's agent setup what to set:

- `deploy_variables`: the variable that takes each value the setup knows (`agent_name`, `tool_kit_id`, `gateway_base_url`, `model`).
- `tool_kit.servers`: the servers the setup puts in the tool kit it makes for `TOOL_KIT_ID`.
- `build_variables`: the deployment variables this code reads while LangSmith builds it.
  The Slack app's name is set at build, so `AGENT_NAME` is listed.

The 4 characters in the default name come from a one-way hash of the deployment's LangSmith API key, so they stay the same on every build and do not reveal the key.

## Tools

- **GitHub:** Robin clones, pushes and opens pull requests as its GitHub App, on the repositories the App is installed on, private ones included.
  Anyone in your Slack workspace can have Robin push there, so pick those repositories with care and protect their main branches.
- **Tool kit:** each person connects their own tools in LangSmith, such as Notion or Linear.
  Set `TOOL_KIT_ID` in `.env` to a tool kit's ID to use that kit instead of each person's own.
  Robin uses them as that person, and asks them to connect a tool that is missing.
- **Schedules:** ask Robin to follow up later or to repeat a task.
  These are the MDA SDK's schedule tools: each schedule belongs to the person who asked, so someone who hasn't linked their Slack account to LangSmith can't make one.

## Replies when the model can't be reached

When a model call fails, Robin tells the person why in the thread.
To change what it says, add your own reply by cause to `standalone/model_failure_replies.py`; causes you leave out keep the default reply.

| Cause | When |
| --- | --- |
| `provider_key_invalid` | The model provider rejected the workspace's API key. Use `{provider}` to name it. |
| `provider_key_missing` | The workspace has no key for the model's provider. Use `{key_name}` to name it. |
| `agent_credential_rejected` | The model gateway rejected the agent's LangSmith credential. |
| `credential_rejected` | A credential was rejected, and the gateway did not say which one. |
| `model_access_denied` | A gateway policy does not allow this model. |
| `spend_limit_reached` | A gateway spending limit was reached. |
| `billing_policy_blocked` | A gateway billing or usage policy blocked the call. |

## Test

```bash
make -C ../.. robin-slack-test
```

## Where the code comes from

This repository is built from `open-swe/templates/robin-slack` in langchainplus.
`vendor/` holds Robin's runtime from the same commit, named in `vendor/MONOREPO_COMMIT`.
