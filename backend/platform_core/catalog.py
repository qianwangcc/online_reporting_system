from __future__ import annotations

from plugins.registry import REGISTRY


def accepting_jobs(service) -> bool:
    if not service.enabled or not service.active_in_config:
        return False
    plugin = REGISTRY.get(service.code)
    if plugin is None:
        return False
    if service.executor == "pipeline" and not plugin.pipeline_ready:
        return False
    return True
