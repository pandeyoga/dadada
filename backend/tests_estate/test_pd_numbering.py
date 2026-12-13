"""Penomoran dokumen tanpa celah."""

import asyncio

import pytest
from platform_data import errors, numbering, tx


async def num(date="2027-03-05", scope="KWS1", doc="bill_ipl", org="o"):
    return await tx.run_in_transaction(
        lambda s: numbering.next_number(s, org_id=org, scope=scope, doc_type=doc, business_date=date)
    )


async def test_numbering_format_and_year_reset(schema):
    assert await num() == "TGH-IPL/KWS1/2027/000001"
    assert await num() == "TGH-IPL/KWS1/2027/000002"
    assert await num(date="2028-01-01") == "TGH-IPL/KWS1/2028/000001"
    assert (await num(doc="receipt_ipl")).startswith("KWT-IPL/KWS1/2027/")
    for bad in (dict(doc="x"), dict(scope="kecil"), dict(date="2027-3-5"), dict(date="2027-02-30")):
        with pytest.raises(ValueError):
            await num(**bad)


async def test_numbering_gapless_on_abort(schema):
    async def fn(s):
        await numbering.next_number(s, org_id="o", scope="GAP", doc_type="refund", business_date="2027-01-01")
        raise ValueError

    with pytest.raises(ValueError):
        await tx.run_in_transaction(fn)
    assert await num(scope="GAP", doc="refund", date="2027-01-01") == "RF/GAP/2027/000001"


async def test_concurrent_numbers_unique_no_gaps(schema):
    res = await asyncio.gather(*[num(scope="CONC") for _ in range(10)])
    assert sorted(int(r.rsplit("/", 1)[1]) for r in res) == list(range(1, 11))


async def test_requires_transaction(schema):
    with pytest.raises(errors.TxRequired):
        await numbering.next_number(
            None, org_id="o", scope="KWS1", doc_type="bill_ipl", business_date="2027-03-05"
        )
