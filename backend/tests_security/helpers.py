import secrets

ROUTE = "/api/portal/auth"


def rand6():
    return str(secrets.randbelow(900000) + 100000)


async def req(client, ident):
    return await client.post(f"{ROUTE}/request-otp", json={"identifier": ident})


async def ver(client, ident, code):
    return await client.post(f"{ROUTE}/verify-otp", json={"identifier": ident, "code": code})
