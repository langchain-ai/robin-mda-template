"""The memory layers Robin has, declared here for the mda CLI, which finds this file by name.
Which of them a run mounts is ``rt.memory_policy``'s, chosen in ``agent.py``."""

from managed_deepagents import MemoryLayer, define_memory

memory = define_memory(agent=MemoryLayer(), user=MemoryLayer())
