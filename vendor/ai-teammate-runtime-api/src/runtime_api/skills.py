"""The skill repositories a run mounts, which the backend names in the run's catalog."""

from typing import Annotated

from pydantic import BaseModel, Field

HubRepo = Annotated[str, Field(pattern=r"^-/[a-z][a-z0-9-]{0,127}$")]


class RunSkills(BaseModel):
    # Mounted at /organization-skills/; None mounts nothing there.
    organization_repo: HubRepo | None = None
    # Mounted at /my-skills/: the skills of the person the run is for; None mounts nothing there.
    personal_repo: HubRepo | None = None
