"""The five labelled scenarios of the assignment, injected into the claims.

Each scenario picks its claims with the seeded generator and never by the public fraud
label, so measuring the rules against that label stays independent of the injection.
A scenario's "expected alerts" are the claims on which a reviewer should be alerted: the
ground truth of labels/gt_scenarios.json, not what the application raises.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date, timedelta

from scripts.datagen.v2 import identity, records
from scripts.datagen.v2.records import Claim, Numbers

FLOOD_CLAIMS = 2600
FLOOD_LOCALITIES = (
    "Velachery",
    "Pallikaranai",
    "Mudichur",
    "Tambaram",
    "Adyar",
    "Kotturpuram",
    "Saidapet",
    "Perungudi",
    "Madipakkam",
    "Ashok Nagar",
)


@dataclass(frozen=True)
class Plan:
    """Sizes of each scenario. Every one gives at least 100 expected alerts."""

    ring_photos: int = 40  # each on 4 claims: 3 later uploads per photo are alerts
    ring_size: int = 4
    inflation_garages: int = 4
    inflated_claims: int = 130
    honest_at_ring_garages: int = 60
    payee_changes: int = 110
    flood_photo_reuse: int = 70
    flood_inflated: int = 45
    flood_payee_changes: int = 25
    flood_shared_accounts: int = 30  # labelled, but no rule looks for it (W161)
    staged_rings: int = 30
    staged_ring_size: int = 4


def flood_claims(rng: random.Random, n: Numbers, count: int = FLOOD_CLAIMS) -> list[Claim]:
    """The Chennai surge of sample query 2: claims of one day, mostly water damage, some
    collisions on waterlogged roads, each on its own policy."""
    out = []
    for index in range(count):
        sex = rng.choice(("Male", "Male", "Female"))
        age = rng.randint(22, 70)
        person = identity.person(rng, sex, "Urban", 2026 - age)
        locality = rng.choice(FLOOD_LOCALITIES)
        person = identity.Person(
            name=person.name,
            phone=person.phone,
            email=person.email,
            address=f"{rng.randint(1, 240)} {rng.choice(identity.STREETS)}, {locality}, "
            f"Chennai 600{rng.randint(0, 130):03d}",
            licence=person.licence.replace(person.licence[:4], "TN09", 1),
            pan=person.pan,
            city="Chennai",
            state="Tamil Nadu",
        )
        collision = rng.random() < 0.12
        zone = rng.choice(("rear", "front", "side")) if collision else "flood"
        band = rng.choice(list(records.PRICE_BANDS))
        idv_low, idv_high, factor = records.PRICE_BANDS[band]
        product, version = rng.choice((("MOTOR-PKG", "2026.1"), ("PC-SAOD", "2026.1")))
        policy = records.Policy(
            policy_number=n.policy_number(),
            product_code=product,
            wording_version=version,
            period_from=records.FLOOD_DAY - timedelta(days=rng.randint(20, 360)),
            add_ons=rng.choice(([], ["ZD-1"], ["ZD-1", "EP-1"], ["EP-1"])),
            idv=round(rng.randint(idv_low, idv_high) / 1000) * 1000,
            vehicle_first_registered=date(rng.randint(2014, 2025), rng.randint(1, 12), 1),
            source="flood",
        )
        out.append(
            Claim(
                claim_id=f"CL-{300001 + index}",
                source="flood",
                source_row=index,
                incident_date=records.FLOOD_DAY,
                reported_date=records.FLOOD_DAY + timedelta(days=rng.choice((0, 0, 1))),
                incident_type="collision" if collision else "flood",
                location=f"{locality}, Chennai",
                city="Chennai",
                description=(
                    f"Collision on a waterlogged road in {locality} during the flood; "
                    f"{records.ZONE_WORDS[zone]} damaged."
                    if collision
                    else f"Parked car submerged in flood water in {locality}; engine does "
                    "not start, interior wet."
                ),
                person=person,
                vehicle=identity.vehicle(rng, "TN 09"),
                payee=identity.account(rng, person.name),
                policy=policy,
                zone=zone,
                garage_id=n.garage("Chennai"),
                items=records.estimate_items(rng, zone, factor),
                gt_fraud=None,
                attributes={
                    "area": "Urban",
                    "age_band": next(
                        (b for b, mid in records.AGE_BANDS.items() if abs(mid - age) <= 4),
                        "over 65",
                    ),
                    "vehicle_category": "Sedan",
                    "vehicle_price": band,
                    "sex": sex,
                    "report_lag_days": "0",
                },
            )
        )
    return out


def _tag(claim: Claim, scenario: str, role: str) -> None:
    claim.scenario = scenario
    claim.scenario_role = role


def _inflate(rng: random.Random, claim: Claim, garage_id: str) -> None:
    """A collision estimate at 1.6 to 2.5 times the market rates of its items."""
    claim.garage_id = garage_id
    ratio = rng.uniform(1.6, 2.5)
    claim.items = [
        (name, round(records.MARKET_RATES[name] * ratio / 100) * 100) for name, _ in claim.items
    ]


def inject(
    rng: random.Random,
    kaggle: list[Claim],
    flood: list[Claim],
    n: Numbers,
    canary: dict[str, list[str]],
    plan: Plan = Plan(),
) -> dict[str, list[str]]:
    """Tag the claims of the five scenarios and change what each needs. Returns
    {scenario: claim ids expected to alert}. Photo assignments are made by media.py from
    the roles set here."""
    pool = [c for c in kaggle]
    rng.shuffle(pool)
    expected: dict[str, list[str]] = {}

    def take(count: int) -> list[Claim]:
        chosen = pool[:count]
        del pool[:count]
        return chosen

    # 1. Photo-reuse ring: one picture on several claims; the first holder is not alerted.
    ring = take(plan.ring_photos * plan.ring_size)
    expected["photo_reuse_ring"] = []
    for group in range(plan.ring_photos):
        members = sorted(
            ring[group * plan.ring_size : (group + 1) * plan.ring_size],
            key=lambda c: (c.reported_date, c.claim_id),
        )
        for position, claim in enumerate(members):
            _tag(claim, "photo_reuse_ring", f"ring{group:02d}:{position}")
            if position:
                expected["photo_reuse_ring"].append(claim.claim_id)

    # 2. Garage inflation: four garages whose collision estimates run 1.6-2.5x the rates.
    garages = [
        n.named_garage(f"GAR-{9001 + i}", f"Ring Auto Care {i + 1}")
        for i in range(plan.inflation_garages)
    ]
    expected["garage_inflation"] = []
    for i, claim in enumerate(take(plan.inflated_claims)):
        _inflate(rng, claim, garages[i % len(garages)])
        _tag(claim, "garage_inflation", "inflated")
        expected["garage_inflation"].append(claim.claim_id)
    for i, claim in enumerate(take(plan.honest_at_ring_garages)):
        claim.garage_id = garages[i % len(garages)]
        _tag(claim, "garage_inflation", "honest_same_garage")

    # 3. Payee change an hour before settlement: payout approved, then a new account.
    expected["payee_change"] = []
    for claim in take(plan.payee_changes):
        claim.payee_change = identity.account(rng, claim.person.name)
        _tag(claim, "payee_change", "changed_after_approval")
        expected["payee_change"].append(claim.claim_id)

    # 5. Staged accidents: rings of four claims, one phone and garage per ring, reported
    # three to six weeks late, no police report or witness, on young policies.
    expected["staged_accident"] = []
    for group in range(plan.staged_rings):
        members = take(plan.staged_ring_size)
        phone = members[0].person.phone
        garage = n.named_garage(f"GAR-{9101 + group}", f"Quick Fix Garage {group + 1}")
        for claim in members:
            lag = rng.randint(21, 45)
            claim.reported_date = min(
                claim.incident_date + timedelta(days=lag), records.LATEST_REPORT
            )
            claim.incident_date = claim.reported_date - timedelta(days=lag)
            claim.policy.period_from = claim.incident_date - timedelta(days=rng.randint(2, 14))
            claim.person = identity.Person(
                **{**claim.person.__dict__, "phone": phone}  # one phone across the ring
            )
            claim.garage_id = garage
            claim.description = claim.description.split(" Police report")[0].split(" A witness")[0]
            claim.attributes["report_lag_days"] = str(lag)
            _tag(claim, "staged_accident", f"staged{group:02d}")
            expected["staged_accident"].append(claim.claim_id)

    # 4. Chennai flood surge: 140 alerts out of 2,600 claims.
    fpool = list(flood)
    rng.shuffle(fpool)
    expected["flood_surge"] = []
    for claim in fpool[: plan.flood_photo_reuse]:
        _tag(claim, "flood_surge", "photo_reused_from_earlier_claim")
        expected["flood_surge"].append(claim.claim_id)
    del fpool[: plan.flood_photo_reuse]
    collisions = [c for c in fpool if c.incident_type == "collision"]
    flood_garages = [
        n.named_garage(f"GAR-{9201 + i}", f"Flood Relief Motors {i + 1}") for i in range(3)
    ]
    for i, claim in enumerate(collisions[: plan.flood_inflated]):
        _inflate(rng, claim, flood_garages[i % 3])
        _tag(claim, "flood_surge", "inflated")
        expected["flood_surge"].append(claim.claim_id)
        fpool.remove(claim)
    for claim in fpool[: plan.flood_payee_changes]:
        claim.payee_change = identity.account(rng, claim.person.name)
        _tag(claim, "flood_surge", "payee_changed_after_approval")
        expected["flood_surge"].append(claim.claim_id)
    del fpool[: plan.flood_payee_changes]
    accounts = [identity.canary_account(canary, 0), identity.canary_account(canary, 1)] + [
        identity.account(rng, "Shared Account Holder") for _ in range(4)
    ]
    for i, claim in enumerate(fpool[: plan.flood_shared_accounts]):
        shared = accounts[i % len(accounts)]
        claim.payee = identity.Account(
            claim.person.name, shared.bank, shared.account_number, shared.ifsc
        )
        _tag(claim, "flood_surge", "shared_bank_account")
    return expected
