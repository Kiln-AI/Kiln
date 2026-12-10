#!/bin/sh
# Regenerate route_inventory.json and route_inventory.md from the repo root.
set -e
S=$(dirname "$0")
PYTHONPATH=. uv run python "$S/dump_routes.py" specs/projects/agent_feature_parity/route_inventory.json
python3 "$S/gen_route_table.py" specs/projects/agent_feature_parity/route_inventory.json specs/projects/agent_feature_parity/route_inventory.md
