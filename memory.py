"""The agent's memory layers, declared here for the mda CLI; ``agent.py`` decides per run whether
to mount them."""

from managed_deepagents import MemoryLayer, define_memory

memory = define_memory(agent=MemoryLayer(), user=MemoryLayer())
