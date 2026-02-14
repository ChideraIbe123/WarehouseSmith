"""CLI entry point for running the WarehouseSmith Layout Agent."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

from warehousesmith.agents.critic import CriticAgent
from warehousesmith.agents.designer import DesignerAgent
from warehousesmith.agents.orchestrator import Orchestrator
from warehousesmith.integration.layout_export import LayoutExporter
from warehousesmith.utils.config import OrchestratorConfig, WarehouseSmithConfig
from warehousesmith.utils.llm_client import LLMClient


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="WarehouseSmith Layout Agent — Generate warehouse layouts"
    )
    parser.add_argument(
        "prompt",
        nargs="?",
        default=None,
        help="Warehouse description prompt",
    )
    parser.add_argument(
        "--width",
        type=float,
        default=100.0,
        help="Building width in meters (default: 100)",
    )
    parser.add_argument(
        "--depth",
        type=float,
        default=80.0,
        help="Building depth in meters (default: 80)",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Path to YAML config file",
    )
    parser.add_argument(
        "--model",
        type=str,
        default="claude-sonnet-4-5-20250929",
        help="Claude model ID for agents",
    )
    parser.add_argument(
        "--max-iterations",
        type=int,
        default=5,
        help="Max orchestrator iterations (default: 5)",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Output JSON file path",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose logging",
    )
    return parser.parse_args()


async def run(args: argparse.Namespace) -> None:
    # Load config
    if args.config:
        config = WarehouseSmithConfig.from_yaml(args.config)
    else:
        config = WarehouseSmithConfig.default()

    # Override from CLI args
    config.designer.model = args.model
    config.critic.model = args.model
    config.orchestrator_config.max_iterations = args.max_iterations

    # Get prompt
    prompt = args.prompt
    if prompt is None:
        print("Enter warehouse description (Ctrl+D to submit):")
        prompt = sys.stdin.read().strip()
    if not prompt:
        print("Error: No prompt provided", file=sys.stderr)
        sys.exit(1)

    print(f"Generating layout for: {prompt}")
    print(f"Building: {args.width}m x {args.depth}m")
    print(f"Model: {args.model}")
    print(f"Max iterations: {args.max_iterations}")
    print()

    # Create agents
    designer_llm = LLMClient(model=config.designer.model, max_tokens=config.designer.max_tokens)
    critic_llm = LLMClient(model=config.critic.model, max_tokens=config.critic.max_tokens)

    designer = DesignerAgent(designer_llm)
    critic = CriticAgent(critic_llm)
    orchestrator = Orchestrator(config.orchestrator_config, designer, critic)

    # Run
    final_state = await orchestrator.run(
        prompt=prompt,
        building_width=args.width,
        building_depth=args.depth,
    )

    # Export
    exporter = LayoutExporter()
    print("\n" + "=" * 60)
    print(exporter.to_summary(final_state))

    if args.output:
        output_path = Path(args.output)
        output_path.write_text(exporter.to_json(final_state))
        print(f"\nLayout saved to: {output_path}")


def main() -> None:
    args = parse_args()

    log_level = logging.DEBUG if args.verbose else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    asyncio.run(run(args))


if __name__ == "__main__":
    main()
