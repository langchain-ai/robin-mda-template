"""The calls that make an async subagent the runtime launches an Open SWE task worker.

The coordinator's run asks for a worker grant (``launch_worker``), launches the
worker with it in place of its own run token, then registers the thread it
launched (``worker_launched``). The worker's first run trades the grant for a run
token of its own (``adopt``), and the catalog planned for it; a grant may also read
its coordinator's catalog, and nothing else.
"""

from typing import Final

from pydantic import BaseModel, JsonValue

from runtime_api.catalog import Catalog
from runtime_api.endpoint import LOOP_CALL_SECONDS, Endpoint

# The tool that launches a worker: deepagents' and a sandbox deployment's, by one name.
LAUNCH_WORKER_TOOL: Final = "start_async_task"
# The other task tools of deepagents and of a sandbox deployment (poorwill). Open SWE tracks,
# messages and cancels its workers itself, so no run is offered these.
TRACKED_BY_OPEN_SWE: Final = frozenset(
    {
        "check_async_task",
        "update_async_task",
        "cancel_async_task",
        "list_async_tasks",
        "list_tasks",
        "message_task",
        "cancel_task",
        "wait_task",
        "read_task_output",
    }
)


class Launch(BaseModel):
    # The coordinator's ``start_async_task`` call, which a launch is idempotent per.
    tool_call_id: str
    instructions: str
    # The model and effort the coordinator picked for the worker; None inherits its own.
    model_id: str | None = None
    effort: str | None = None
    user_requested: bool = False
    inherits_auto: bool = False


class LaunchReply(BaseModel):
    """A grant and the assignment to launch with, or the worker a replayed launch made."""

    worker: dict[str, JsonValue] | None = None
    grant: str | None = None
    assignment: str | None = None
    # The model and effort the worker will run on.
    model_id: str | None = None
    effort: str | None = None
    inherits_auto: bool = False


class Launched(Launch):
    worker_thread_id: str
    # The worker's first run; None where the launch names none, as a sandbox deployment's,
    # which reports the run's end to the coordinator itself.
    worker_run_id: str | None = None


class Worker(BaseModel):
    """The worker registered under the coordinator's task, as its tool call answers it."""

    worker: dict[str, JsonValue]
    # The context of the task the coordinator's thread belongs to, which its run tells
    # the model from here on: its first worker made it the task's.
    task_context: str | None = None


class Adopt(BaseModel):
    thread_id: str
    run_id: str | None = None
    # The assignment the worker was launched with, its first message; empty on a
    # checkpoint resume of an already-registered worker.
    instructions: str = ""
    # The invocation the run already prepared under, when re-adopting after a drain.
    invocation_id: str | None = None


class Adopted(BaseModel):
    run_token: str
    # The worker's own catalog.
    catalog: Catalog
    # The worker run's invocation, which its usage counts its replies by.
    invocation_id: str | None = None


class WorkerEnded(BaseModel):
    """A run on a worker thread ended, as a sandbox deployment tells the coordinator: its
    ``child_run`` message, with the message's origin."""

    thread_id: str
    run_id: str
    # success, error, interrupted or timeout.
    status: str
    # Whether the run stopped to wait for a person's approval rather than ending.
    paused: bool = False
    # What the deployment's message says: how the run ended, its error and its last answer.
    text: str
    # The message's id in the coordinator's state, which the report takes in its place.
    message_id: str


class WorkerReport(BaseModel):
    """What the coordinator's model is told in place of the deployment's message."""

    # The task message to show in its place; None with ``keep`` false shows nothing, as
    # for a silenced or cancelled worker, or a run waiting for a person.
    message: dict[str, JsonValue] | None = None
    # Whether to leave the deployment's message as it is: the thread is no worker of the
    # coordinator's task.
    keep: bool = False


# Only authorizes a launch, or returns the worker it already made.
LAUNCH_WORKER = Endpoint(
    "launch_worker", Launch, LaunchReply, seconds=LOOP_CALL_SECONDS, delivery="idempotent"
)
WORKER_LAUNCHED = Endpoint("worker_launched", Launched, Worker, seconds=LOOP_CALL_SECONDS)
ADOPT = Endpoint("adopt", Adopt, Adopted, seconds=LOOP_CALL_SECONDS, delivery="idempotent")
# Reads only: what the coordinator is told of a worker's run ending, which the same
# message always gets.
WORKER_ENDED = Endpoint(
    "worker_ended", WorkerEnded, WorkerReport, seconds=LOOP_CALL_SECONDS, delivery="idempotent"
)
