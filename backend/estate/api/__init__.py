"""Router estate yang dipasang `public_api.register`."""

from estate.api import ready_v1

ROUTERS = [ready_v1.router]
