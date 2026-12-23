"""Generate a public preview from a new in-memory world. Never read a tenant."""
import json
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1] / "product"
sys.path.insert(0,str(root/"ai-company-os-backend"))
from app.core.orchestrator.multi_agent_system import MultiFloorWorldService


def sample():
    world = MultiFloorWorldService()
    public = frozenset({"PUBLIC"})
    overview = world.get_world_overview(allowed_scopes=public)
    floors = {f["floor_id"]:world.get_floor_snapshot(floor_id=f["floor_id"],allowed_scopes=public)
              for f in overview["floors"]}
    route = world.compute_route(from_floor_id="floor-0", from_node_id="node-room-orchestrator",
        to_floor_id="floor-2",to_node_id="node-room-exec-brief",expected_layout_revision=None,
        allowed_scopes=public)
    assert route["routable"] and len(floors)>1
    return dict(overview=overview, floors=floors, route=route)


if __name__ == "__main__":
    data = sample()
    dest = root/"ai-company-os-frontend/public/atelier-preview.json"
    with dest.open("x",encoding="utf8") as f:
        json.dump(data,f,ensure_ascii=False,separators=(",",":"))
    print(len(data["floors"]))
