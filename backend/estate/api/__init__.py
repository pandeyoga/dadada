"""Router estate yang dipasang `public_api.register`."""

from estate.api import (
    manager_households_v1,
    manager_setup_v1,
    manager_v1,
    ready_v1,
    resident_auth_v1,
    resident_v1,
)

ROUTERS = [
    ready_v1.router,
    manager_v1.router,
    manager_setup_v1.router,
    manager_households_v1.router,
    resident_auth_v1.router,
    resident_v1.router,
]
