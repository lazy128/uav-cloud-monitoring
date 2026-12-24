"""Pure timestamp parsing and in-memory trajectory downsampling."""
from __future__ import annotations

from datetime import datetime, timezone


def parse_query_timestamp(raw: str | None) -> float | None:
    """Parse an epoch float string or ISO-8601 timestamp into UTC epoch seconds."""
    if raw is None or not str(raw).strip():
        return None
    text = str(raw).strip()
    try:
        return float(text)
    except ValueError:
        pass
    normalized = text[:-1] + "+00:00" if text.endswith("Z") else text
    dt = datetime.fromisoformat(normalized)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def downsample_points_memory(points: list[dict], max_points: int) -> list[dict]:
    """Uniformly downsample a list of trajectory points while preserving endpoints."""
    if max_points <= 0 or len(points) <= max_points:
        return points
    if max_points == 1:
        return [points[-1]]
    step = (len(points) - 1) / (max_points - 1)
    indices = sorted({round(i * step) for i in range(max_points)})
    return [points[i] for i in indices]
