"""Configuration loading for WarehouseSmith."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class AgentConfig:
    """Configuration for an individual agent."""

    model: str = "claude-sonnet-4-5-20250929"
    max_tokens: int = 4096


@dataclass
class OrchestratorConfig:
    """Configuration for the orchestrator's iteration behavior."""

    max_iterations: int = 5
    score_threshold: int = 40
    single_drop_threshold: int = 3
    total_drop_threshold: int = 5
    stagnation_limit: int = 2
    all_good_enough_threshold: int = 7


@dataclass
class PlacementConfig:
    """Configuration for the placement search engine."""

    timeout_seconds: float = 30.0
    max_candidates_per_slot: int = 11
    min_shared_edge_m: float = 3.0


@dataclass
class WarehouseSmithConfig:
    """Top-level configuration."""

    designer: AgentConfig = field(default_factory=AgentConfig)
    critic: AgentConfig = field(default_factory=AgentConfig)
    orchestrator_config: OrchestratorConfig = field(default_factory=OrchestratorConfig)
    placement: PlacementConfig = field(default_factory=PlacementConfig)

    @classmethod
    def from_yaml(cls, path: str | Path) -> WarehouseSmithConfig:
        """Load config from a YAML file."""
        with open(path) as f:
            data = yaml.safe_load(f) or {}

        config = cls()
        if "designer" in data:
            config.designer = AgentConfig(**data["designer"])
        if "critic" in data:
            config.critic = AgentConfig(**data["critic"])
        if "orchestrator" in data:
            config.orchestrator_config = OrchestratorConfig(**data["orchestrator"])
        if "placement" in data:
            config.placement = PlacementConfig(**data["placement"])
        return config

    @classmethod
    def default(cls) -> WarehouseSmithConfig:
        return cls()
