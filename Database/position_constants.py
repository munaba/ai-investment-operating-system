from __future__ import annotations

# Position states, used by PositionRepository and by the CHECK constraint in
# migrations_positions. An existing database keeps the constraint it was created with,
# so a new value also needs a new migration. The same holds for POSITION_DIRECTIONS.
POSITION_STATUSES: tuple[str, ...] = ("open", "closed")

# Every position is LONG. SHORT is allowed by the database, but nothing creates one.
POSITION_DIRECTIONS: tuple[str, ...] = ("LONG", "SHORT")