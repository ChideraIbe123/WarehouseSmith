# WarehouseSmith — Layout Agent

Agentic generation of simulation-ready warehouse layouts, adapted from the [SceneSmith](https://arxiv.org/abs/2501.17433) paper's methodology for indoor scene generation.

Instead of generating domestic homes, WarehouseSmith generates industrial warehouse floor plans optimized for material flow, safety compliance, and space efficiency.

## How It Works

The system uses an **Agentic Trio** — three AI agents that collaborate in a loop to produce an optimized layout:

```
User Prompt
    |
    v
[Designer Agent] --calls tools--> generate_zone_specs, add_dock_door, resize_zone, etc.
    |
    v
[Critic Agent] --scores layout--> Spatial Flow, Space Efficiency, Safety, Logic, Fidelity (0-10 each)
    |
    v
[Orchestrator] --decides-->  Score good enough?  --> Done
                             Score degraded?     --> Rollback to checkpoint, retry
                             Score improving?    --> Send feedback to Designer, loop again
```

### 1. Designer Agent

Receives the user's prompt and calls structured Python tools to build a layout. It never outputs coordinates as free text — it must call functions like `generate_zone_specs()`, `resize_zone()`, `add_dock_door()`.

The Designer understands warehouse operations:
- Loading docks must be on exterior walls
- Material flows linearly: Receiving → Storage → Picking → Shipping
- Bulk storage needs 10-14m ceilings for high-bay racking
- Main aisles need 3.5m+ width for forklifts

### 2. Placement Engine

When the Designer calls `generate_zone_specs()`, the system doesn't ask the LLM to position zones. Instead, a **Best-First Backtracking Search** algorithm places them:

1. **Order zones** — Anchors first (docks on exterior walls), then connectors (storage, aisles)
2. **Generate candidates** — Snap new zones to edges of already-placed zones
3. **Score each candidate** — Rewards: adjacency satisfied (+50), exterior compliance (+40), grid alignment (+15). Penalties: overlap (-infinity), prohibited adjacency (-10000)
4. **Try best-first, backtrack on failure** — If a placement leads to a dead end, undo and try the next candidate

This is the same algorithm SceneSmith uses (Appendix C.2), adapted for warehouse zones instead of rooms.

### 3. Critic Agent

Evaluates the layout on 5 dimensions (0-10 each, max 50):

| Dimension | What it measures |
|-----------|-----------------|
| **Spatial Flow** | Does material move linearly from receiving to shipping? |
| **Space Efficiency** | What % of floor area is used? (target >90%) |
| **Safety Compliance** | Aisle widths, hazmat separation, fire egress |
| **Operational Logic** | Does the process sequence make sense? |
| **Prompt Fidelity** | Did the layout include everything the user asked for? |

### 4. Orchestrator

Manages the loop with **dual-checkpoint rollback**:

- If the Critic's score improves → keep going, target the weakest category
- If a single category drops >3 points → rollback to the previous checkpoint, force the Designer to try a different approach
- If total score drops >5 points → rollback
- Terminates when: score >= 40/50, all categories >= 7/10, max iterations reached, or stagnation (2 loops without improvement)

## Zone Types

| Type | Role | Constraints |
|------|------|-------------|
| `loading_dock` | Truck bay doors | Must be on exterior wall |
| `receiving_staging` | Inbound inspection | Adjacent to loading dock |
| `bulk_storage` | High-bay racking | Highest ceiling (10-14m) |
| `pick_pack` | Order fulfillment | Adjacent to storage and shipping |
| `shipping_outbound` | Outbound staging | Should be on exterior wall |
| `main_aisle` | Forklift circulation | Min 3.5m wide |
| `office_admin` | Administrative space | Separated from operations |
| `cold_storage` | Temperature-controlled | Isolated, special HVAC |
| `hazmat_storage` | Hazardous materials | 10m+ from occupied zones |
| `cross_docking` | Direct dock-to-dock | Bridges inbound and outbound |

## Validation Checks

After placement, three validators run:

- **Reachability** — BFS from loading docks ensures every zone is connected via shared edges (>=3m)
- **Safety Compliance** — Hazmat separation (10m from offices), aisle widths (3.5m for forklifts), docks on perimeter
- **Column Grid Alignment** — Checks that zone boundaries align with the structural column grid (typically 12m x 12m)

## Usage

```bash
# Set your API key
export ANTHROPIC_API_KEY="sk-ant-..."

# Generate a layout
warehousesmith "A 100m x 80m fulfillment center with receiving dock, bulk storage, pick/pack, and shipping" \
  --output layout.json

# Visualize it
python scripts/visualize_layout.py layout.json
open layout.png
```

### CLI Options

```
warehousesmith [prompt] [options]

Options:
  --width FLOAT          Building width in meters (default: 100)
  --depth FLOAT          Building depth in meters (default: 80)
  --model MODEL          Claude model ID (default: claude-sonnet-4-5-20250929)
  --max-iterations INT   Max Designer-Critic loops (default: 5)
  --output FILE          Save layout JSON to file
  --config PATH          YAML config file for agent parameters
  -v, --verbose          Show agent reasoning and tool calls
```

## Output

The JSON output contains everything needed by downstream agents:

- **zone_specs** — What was requested (dimensions, types, adjacencies)
- **placed_zones** — Where each zone ended up (bounding boxes, exterior edges, grid alignment)
- **adjacency_constraints** — Required and preferred spatial relationships
- **flow_connections** — Material flow paths with throughput weights
- **dock_doors** — Truck bay door positions on exterior walls
- **column_grid** — Structural grid spacing

## Project Structure

```
warehousesmith/
  agents/           Designer, Critic, Orchestrator + system prompts
  models/           Pydantic data models (geometry, zones, scoring, checkpoints)
  placement/        Best-first backtracking search algorithm
  tools/            Tool implementations + ASCII renderer
  validation/       Reachability, safety, structural checks
  integration/      JSON export + downstream prompt generation
  utils/            Claude API client + YAML config
scripts/
  run_layout_agent.py     CLI entry point
  visualize_layout.py     Matplotlib layout renderer
```

## Architecture Diagram

```
warehousesmith "prompt" --output layout.json
         |
         v
   +--------------+
   | Orchestrator  |<-------- checkpoints (dual N-1/N)
   +--------------+
     |          ^
     v          |
+---------+  +--------+
| Designer |  | Critic  |
+---------+  +--------+
     |           |
     v           v
+----------+  +------------+
| Tools     |  | Validation  |
| (mutate   |  | (BFS, safety|
|  state)   |  |  structural)|
+----------+  +------------+
     |
     v
+------------------+
| Placement Engine  |
| (backtracking     |
|  search)          |
+------------------+
```