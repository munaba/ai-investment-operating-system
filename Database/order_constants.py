from __future__ import annotations

# All order states, used by OrderRepository and by the CHECK constraint in
# migrations_orders. An existing database keeps the constraint it was created with, so
# a new state also needs a new migration. PARTIALLY_FILLED is allowed but nothing sets
# it: every fill is complete.
ORDER_STATUSES: tuple[str, ...] = (
    "NEW",
    "VALIDATED",
    "PENDING",
    "PARTIALLY_FILLED",
    "FILLED",
    "REJECTED",
    "CANCELLED",
    "EXPIRED",
)