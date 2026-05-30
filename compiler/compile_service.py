import json
import uuid
import numpy as np
from fastapi import FastAPI
from pydantic import BaseModel
from typing import List, Optional
from datetime import datetime, timezone

app = FastAPI(title="Outpost Matrix Compiler", version="0.1.0")

class DirectiveRow(BaseModel):
    gpio: int = 13
    action: int = 1
    duration_ms: int = 1000
    sensor_pin: int = 255
    threshold: float = 0.0
    comparator: int = 3
    trigger_time: int = 0

class DirectiveSpec(BaseModel):
    directive_id: str
    version: int = 1
    rows: List[DirectiveRow] = []

class MatrixPayload(BaseModel):
    directive_id: str
    version: int
    compiled_at: str
    rows: List[dict]
    signature: str

@app.get("/health")
def health():
    return {"status": "compiler_live", "node": "asus_rog", "gpu": "gtx_1660ti"}

@app.post("/compile", response_model=MatrixPayload)
def compile_matrix(spec: DirectiveSpec):
    rows = []
    for i, row in enumerate(spec.rows):
        rows.append({
            "index":        i,
            "gpio":         row.gpio,
            "action":       row.action,
            "duration_ms":  row.duration_ms,
            "sensor_pin":   row.sensor_pin,
            "threshold":    float(row.threshold),
            "comparator":   row.comparator,
            "trigger_time": row.trigger_time
        })
    # Constraint satisfaction — detect GPIO conflicts
    gpio_map = {}
    for r in rows:
        g = r["gpio"]
        if g in gpio_map:
            r["trigger_time"] += 500  # offset conflicting pin
        gpio_map[g] = r

    signature = str(uuid.uuid4())[:8]
    return MatrixPayload(
        directive_id=spec.directive_id,
        version=spec.version,
        compiled_at=datetime.now(timezone.utc).isoformat(),
        rows=rows,
        signature=signature
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
