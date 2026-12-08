"""Plugin registries for collectors and exporters."""

from __future__ import annotations

from collections.abc import Callable

from redwatch.core.interfaces import BaseCollector, BaseExporter
from redwatch.utils.errors import ConfigurationError


class PluginRegistry[T]:
    """Generic named plugin registry supporting factory registration."""

    def __init__(self, kind: str) -> None:
        self._kind = kind
        self._factories: dict[str, Callable[..., T]] = {}

    def register(
        self,
        name: str,
        factory: Callable[..., T],
        *,
        overwrite: bool = False,
    ) -> None:
        """Register a factory under ``name``."""
        key = name.strip().lower()
        if not key:
            raise ConfigurationError(f"{self._kind} name cannot be empty")
        if key in self._factories and not overwrite:
            raise ConfigurationError(f"{self._kind} '{key}' is already registered")
        self._factories[key] = factory

    def get(self, name: str, **kwargs: object) -> T:
        """Instantiate a registered plugin by name."""
        key = name.strip().lower()
        if key not in self._factories:
            available = ", ".join(sorted(self._factories)) or "none"
            raise ConfigurationError(
                f"Unknown {self._kind} '{name}'. Available: {available}"
            )
        return self._factories[key](**kwargs)

    def list_names(self) -> list[str]:
        """Return sorted list of registered plugin names."""
        return sorted(self._factories.keys())

    def __contains__(self, name: str) -> bool:
        return name.strip().lower() in self._factories


class CollectorRegistry(PluginRegistry[BaseCollector]):
    """Registry for collector plugins."""

    def __init__(self) -> None:
        super().__init__("collector")


class ExporterRegistry(PluginRegistry[BaseExporter]):
    """Registry for exporter plugins."""

    def __init__(self) -> None:
        super().__init__("exporter")
