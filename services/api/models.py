from typing import Literal
from pydantic import BaseModel, Field


class Temperature(BaseModel):
    actual: float | None
    target: float | None


class Temperatures(BaseModel):
    extruder: Temperature
    bed: Temperature


class Slot(BaseModel):
    slot: int = Field(ge=1, le=4)
    lane_id: str | None
    material: str | None
    color: str | None
    present: bool | None
    active: bool | None


class Capabilities(BaseModel):
    monitoring: bool
    controls: bool
    filament_actions: bool
    slicing: bool
    printer_upload: bool
    camera: bool
    reason: str


class Filaments(BaseModel):
    mode: Literal['mock', 'live']
    connected: bool
    revision: str
    slots: list[Slot]


class PrinterStatus(Filaments):
    state: str
    temperatures: Temperatures
    progress: float | None
    current_layer: int | None
    filename: str | None
    capabilities: Capabilities


class Project(BaseModel):
    id: str
    filename: str
    kind: Literal['stl', 'gcode', 'project3mf', 'sliced3mf']
    size: int
    plates: list[str]
