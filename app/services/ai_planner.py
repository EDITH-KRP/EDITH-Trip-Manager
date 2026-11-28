"""
Safar-Style Indian Budget Trip Planner, Cost Calculator & Receipt Scanner.

Works 100% out-of-the-box using curated Indian travel cost intelligence and supports
optional Google Gemini AI upgrades (when GEMINI_API_KEY is configured) for live
generative itineraries and OCR bill photo line-item extraction.
"""

import asyncio
from datetime import date, timedelta
import json
import re
from typing import Any
import urllib.request

from app.config import settings


INDIA_CIRCUITS: list[dict[str, Any]] = [
    {
        "name": "Manali & Spiti Valley",
        "title": "Manali & Spiti High-Altitude Circuit",
        "region": "north",
        "highlights": "Solang Valley, Atal Tunnel, Key Monastery, Chandratal / Kaza loop",
        "best_days": 8,
        "stay_per_night_room": {"budget": 1400, "balanced": 2600, "comfort": 4800},
        "food_per_person_day": {"budget": 550, "balanced": 900, "comfort": 1400},
        "local_transport_per_day_group": {"budget": 2400, "balanced": 3600, "comfort": 4800},
        "activities_per_person_day": {"budget": 250, "balanced": 500, "comfort": 900},
        "tags": ["mountains", "road trip", "snow", "adventure", "himachal", "spiti", "manali"],
        "stops": [
            {"destination": "Manali", "ratio": 0.35, "transport": "Volvo AC / SUV", "accommodation": "Old Manali Cottages", "notes": "Acclimatize, Hadimba Temple & Solang Valley"},
            {"destination": "Kaza / Spiti Valley", "ratio": 0.45, "transport": "4x4 SUV", "accommodation": "Spiti Homestay", "notes": "Key Monastery, Hikkim highest post office & Kibber"},
            {"destination": "Kasol / Kullu", "ratio": 0.20, "transport": "SUV / Cab", "accommodation": "Parvati Riverside Camp", "notes": "Chalal trail, hot springs & return transit"},
        ],
    },
    {
        "name": "Goa Coastal Escape",
        "title": "North & South Goa Beach Circuit",
        "region": "west",
        "highlights": "Vagator, Chapora Fort, Palolem cove, beach shacks & scooters",
        "best_days": 5,
        "stay_per_night_room": {"budget": 1600, "balanced": 3000, "comfort": 5500},
        "food_per_person_day": {"budget": 650, "balanced": 1100, "comfort": 1800},
        "local_transport_per_day_group": {"budget": 1200, "balanced": 1800, "comfort": 3200},
        "activities_per_person_day": {"budget": 300, "balanced": 650, "comfort": 1200},
        "tags": ["beach", "party", "chill", "road trip", "goa", "coastal"],
        "stops": [
            {"destination": "North Goa (Anjuna / Baga)", "ratio": 0.50, "transport": "Sleeper Bus / Train / Flight", "accommodation": "Anjuna Boutique Villa", "notes": "Rent scooters, Chapora Fort & sunset shacks"},
            {"destination": "South Goa (Palolem / Agonda)", "ratio": 0.50, "transport": "Cab / Scooters", "accommodation": "Palolem Beach Huts", "notes": "Kayaking, Butterfly Beach & relaxed coastal dining"},
        ],
    },
    {
        "name": "Coorg & Chikmagalur Hills",
        "title": "Karnataka Coffee Estates & Misty Peaks",
        "region": "south",
        "highlights": "Mullayanagiri Peak, Hebbe Falls, Abbey Falls, coffee plantation estates",
        "best_days": 4,
        "stay_per_night_room": {"budget": 1300, "balanced": 2400, "comfort": 4200},
        "food_per_person_day": {"budget": 500, "balanced": 800, "comfort": 1300},
        "local_transport_per_day_group": {"budget": 2000, "balanced": 2800, "comfort": 3800},
        "activities_per_person_day": {"budget": 200, "balanced": 400, "comfort": 750},
        "tags": ["coffee", "weekend", "road trip", "hills", "waterfalls", "coorg", "chikmagalur"],
        "stops": [
            {"destination": "Chikmagalur", "ratio": 0.50, "transport": "Self-Drive SUV / Tempo", "accommodation": "Estate Homestay", "notes": "Mullayanagiri sunrise trek, Baba Budangiri & Jhari Falls"},
            {"destination": "Madikeri / Coorg", "ratio": 0.50, "transport": "SUV Road Drive", "accommodation": "Plantation Bungalow", "notes": "Mandalpatti jeep ride, Abbey Falls & estate tasting"},
        ],
    },
    {
        "name": "Gokarna & Hampi Trail",
        "title": "Beaches & Ancient Ruins Heritage Trail",
        "region": "south",
        "highlights": "Kudle-Paradise beach trek, Murdeshwar, Hampi boulders & Hippie Island",
        "best_days": 5,
        "stay_per_night_room": {"budget": 1100, "balanced": 2000, "comfort": 3600},
        "food_per_person_day": {"budget": 450, "balanced": 750, "comfort": 1200},
        "local_transport_per_day_group": {"budget": 1400, "balanced": 2200, "comfort": 3200},
        "activities_per_person_day": {"budget": 200, "balanced": 450, "comfort": 800},
        "tags": ["beach", "budget", "trek", "history", "gokarna", "hampi", "backpack"],
        "stops": [
            {"destination": "Hampi", "ratio": 0.45, "transport": "Overnight Train / Bus", "accommodation": "Heritage Guesthouse", "notes": "Virupaksha Temple, Matanga Hill sunset & coracle ride"},
            {"destination": "Gokarna Coast", "ratio": 0.55, "transport": "Night Bus / Cab", "accommodation": "Kudle Sea-View Cottages", "notes": "5-beach coastal hike (Kudle to Paradise) & Honnavar stop"},
        ],
    },
    {
        "name": "Munnar & Alleppey Kerala",
        "title": "Tea Gardens, Varkala & Backwaters Loop",
        "region": "south",
        "highlights": "Eravikulam tea estates, Kolukkumalai sunrise, Alleppey houseboat, Varkala cliff",
        "best_days": 6,
        "stay_per_night_room": {"budget": 1400, "balanced": 2600, "comfort": 4800},
        "food_per_person_day": {"budget": 500, "balanced": 850, "comfort": 1400},
        "local_transport_per_day_group": {"budget": 2200, "balanced": 3000, "comfort": 4200},
        "activities_per_person_day": {"budget": 300, "balanced": 650, "comfort": 1200},
        "tags": ["kerala", "hills", "backwaters", "tea", "munnar", "alleppey", "varkala"],
        "stops": [
            {"destination": "Munnar Hills", "ratio": 0.45, "transport": "Train / Car", "accommodation": "Tea Valley Resort", "notes": "Kolukkumalai 4x4 jeep sunrise & Top Station"},
            {"destination": "Alleppey Backwaters", "ratio": 0.25, "transport": "Private Cab", "accommodation": "Backwater Shikara Stay", "notes": "Private day cruise, toddy shop seafood & village canals"},
            {"destination": "Varkala Cliff", "ratio": 0.30, "transport": "Train / Cab", "accommodation": "Cliffside Hostel / Boutique Stay", "notes": "North Cliff cafes, surfing lesson & Kappil beach"},
        ],
    },
    {
        "name": "Jaipur, Jodhpur & Udaipur",
        "title": "Royal Rajasthan Lakes & Forts Circuit",
        "region": "west",
        "highlights": "Amer Fort, Mehrangarh Blue City, Lake Pichola sunset, desert dunes",
        "best_days": 6,
        "stay_per_night_room": {"budget": 1300, "balanced": 2500, "comfort": 4600},
        "food_per_person_day": {"budget": 500, "balanced": 850, "comfort": 1400},
        "local_transport_per_day_group": {"budget": 1800, "balanced": 2600, "comfort": 3800},
        "activities_per_person_day": {"budget": 300, "balanced": 600, "comfort": 1000},
        "tags": ["forts", "palaces", "culture", "heritage", "rajasthan", "jaipur", "udaipur", "jodhpur"],
        "stops": [
            {"destination": "Jaipur", "ratio": 0.34, "transport": "Flight / Express Train", "accommodation": "Pink City Haveli", "notes": "Amer Fort, Nahargarh sunset & Bapu Bazaar"},
            {"destination": "Jodhpur", "ratio": 0.33, "transport": "Vande Bharat / Cab", "accommodation": "Old Blue City Stay", "notes": "Mehrangarh Fort zipline & Toorji Ka Jhalra"},
            {"destination": "Udaipur", "ratio": 0.33, "transport": "Scenic SUV Drive", "accommodation": "Lake Pichola Boutique Stay", "notes": "City Palace, Sajjangarh & lakeside rooftop dinner"},
        ],
    },
    {
        "name": "Leh & Ladakh Expedition",
        "title": "High-Altitude Himalayan Ladakh Expedition",
        "region": "north",
        "highlights": "Khardung La, Nubra Valley sand dunes, Pangong Tso, Magnetic Hill",
        "best_days": 8,
        "stay_per_night_room": {"budget": 1800, "balanced": 3000, "comfort": 5200},
        "food_per_person_day": {"budget": 600, "balanced": 950, "comfort": 1500},
        "local_transport_per_day_group": {"budget": 3200, "balanced": 4500, "comfort": 6000},
        "activities_per_person_day": {"budget": 400, "balanced": 750, "comfort": 1200},
        "tags": ["ladakh", "leh", "pangong", "bike", "expedition", "himalayas", "mountains"],
        "stops": [
            {"destination": "Leh Town", "ratio": 0.35, "transport": "Flight to IXL / Highway", "accommodation": "Leh Ladakhi Guesthouse", "notes": "Mandatory acclimatization day, Shanti Stupa & Hall of Fame"},
            {"destination": "Nubra Valley (Hunder / Turtuk)", "ratio": 0.35, "transport": "Himalayan Innova / Bikes", "accommodation": "Hunder Swiss Tents", "notes": "Cross Khardung La Pass & double-humped camel dunes"},
            {"destination": "Pangong Tso", "ratio": 0.30, "transport": "Shyok River Route", "accommodation": "Spangmik Lakeside Cottage", "notes": "High-altitude blue lake & Chang La return"},
        ],
    },
    {
        "name": "Rishikesh & MussoorieHills",
        "title": "Ganga Rafting & Garhwal Ridge Retreat",
        "region": "north",
        "highlights": "White-water rafting, Laxman Jhula cafes, Landour bakehouse, Kempty hills",
        "best_days": 5,
        "stay_per_night_room": {"budget": 1200, "balanced": 2300, "comfort": 4200},
        "food_per_person_day": {"budget": 450, "balanced": 800, "comfort": 1300},
        "local_transport_per_day_group": {"budget": 1800, "balanced": 2600, "comfort": 3600},
        "activities_per_person_day": {"budget": 400, "balanced": 800, "comfort": 1400},
        "tags": ["rafting", "rishikesh", "mussoorie", "adventure", "cafes", "mountains"],
        "stops": [
            {"destination": "Rishikesh", "ratio": 0.55, "transport": "Train / Volvo Bus", "accommodation": "Tapovan Riverside Camp", "notes": "16km Shivpuri river rafting, cliff jump & Ganga Aarti"},
            {"destination": "Mussoorie & Landour", "ratio": 0.45, "transport": "Taxi / Scooters", "accommodation": "Landour Pine Homestay", "notes": "Char Dukan bakehouse walk, Lal Tibba & Dalai Hills"},
        ],
    },
    {
        "name": "Darjeeling & Sikkim Hills",
        "title": "Kanchenjunga Views & Alpine Lakes Circuit",
        "region": "east",
        "highlights": "Tiger Hill sunrise, Tsomgo Lake, Nathula axis, Glenary's bakery",
        "best_days": 7,
        "stay_per_night_room": {"budget": 1400, "balanced": 2600, "comfort": 4600},
        "food_per_person_day": {"budget": 450, "balanced": 800, "comfort": 1300},
        "local_transport_per_day_group": {"budget": 2400, "balanced": 3400, "comfort": 4500},
        "activities_per_person_day": {"budget": 300, "balanced": 600, "comfort": 1000},
        "tags": ["sikkim", "darjeeling", "gangtok", "tea", "lakes", "northeast", "east"],
        "stops": [
            {"destination": "Darjeeling", "ratio": 0.40, "transport": "Train NJP / Flight IXB + Cab", "accommodation": "Mall Road Heritage Stay", "notes": "Tiger Hill sunrise, Batasia Loop & Happy Valley Tea Estate"},
            {"destination": "Gangtok & Tsomgo", "ratio": 0.60, "transport": "Shared / Private Sumo SUV", "accommodation": "MG Marg Hotel", "notes": "Tsomgo Lake, Baba Mandir & Lachung/Yumthang excursion"},
        ],
    },
]

ORIGIN_REGION_HUB: dict[str, str] = {
    "delhi": "north", "new delhi": "north", "noida": "north", "gurgaon": "north", "chandigarh": "north", "jaipur": "north",
    "mumbai": "west", "pune": "west", "ahmedabad": "west", "surat": "west", "goa": "west",
    "bengaluru": "south", "bangalore": "south", "hyderabad": "south", "chennai": "south", "kochi": "south", "mysore": "south", "mysuru": "south",
    "kolkata": "east", "bhubaneswar": "east", "guwahati": "east", "patna": "east",
}

RETURN_FARE_BY_HOP = {
    # same_region, adjacent, cross_country per person INR round-trip
    "budget": {"same": 1800, "adjacent": 2800, "cross": 4200, "mode_same": "AC Bus / 3AC Train", "mode_far": "3AC Train / Budget Flight"},
    "balanced": {"same": 2800, "adjacent": 5200, "cross": 8200, "mode_same": "Innova SUV / Vande Bharat", "mode_far": "Economy Flight + Transfer"},
    "comfort": {"same": 4500, "adjacent": 8500, "cross": 12500, "mode_same": "Private SUV", "mode_far": "Direct Return Flight"},
}

SEASON_MULTIPLIER = {"offseason": 0.85, "regular": 1.0, "peak": 1.25}


def _calc_circuit_estimate(
    circuit: dict[str, Any],
    origin_city: str,
    days: int,
    travelers: int,
    style: str,
    season: str,
) -> dict[str, Any]:
    origin_region = ORIGIN_REGION_HUB.get(origin_city.strip().lower(), "south")
    dest_region = circuit.get("region", "north")
    if origin_region == dest_region:
        hop = "same"
    elif {origin_region, dest_region} in ({"south", "west"}, {"north", "west"}, {"north", "east"}):
        hop = "adjacent"
    else:
        hop = "cross"

    fare_cfg = RETURN_FARE_BY_HOP[style]
    mult = SEASON_MULTIPLIER.get(season, 1.0)

    # Return intercity transit
    base_return_per_person = fare_cfg[hop]
    return_transit_total = int(round(base_return_per_person * travelers * mult))
    transit_mode = fare_cfg["mode_same"] if hop == "same" else fare_cfg["mode_far"]

    # Local transport & sightseeing cabs for the group
    local_cab_total = int(round(circuit["local_transport_per_day_group"][style] * days * mult))

    # Accommodation (twin sharing rooms: ceil(travelers / 2))
    rooms = max(1, (travelers + 1) // 2)
    nights = max(1, days - 1)
    stay_total = int(round(circuit["stay_per_night_room"][style] * rooms * nights * mult))

    # Daily food & cafes
    food_total = int(round(circuit["food_per_person_day"][style] * travelers * days))

    # Activities, entry tickets, permits
    activities_total = int(round(circuit["activities_per_person_day"][style] * travelers * days))

    subtotal = return_transit_total + local_cab_total + stay_total + food_total + activities_total
    buffer_total = int(round(subtotal * 0.08))
    estimated_total = subtotal + buffer_total
    per_person = int(round(estimated_total / max(1, travelers)))

    return {
        "destination": circuit["name"],
        "trip_title": circuit["title"],
        "recommended_mode": transit_mode,
        "highlights": circuit["highlights"],
        "estimated_total": estimated_total,
        "per_person_cost": per_person,
        "breakdown": {
            "return_travel": return_transit_total,
            "local_transit": local_cab_total,
            "accommodation": stay_total,
            "food_and_dining": food_total,
            "activities_and_permits": activities_total,
            "emergency_buffer": buffer_total,
        },
        "rooms_assumed": rooms,
        "nights": nights,
    }


def _build_stops(
    circuit_stops: list[dict[str, Any]],
    days: int,
    start_dt: date | None,
) -> list[dict[str, Any]]:
    base_date = start_dt or (date.today() + timedelta(days=30))
    allocated: list[int] = []
    remaining = max(1, days)
    for idx, st in enumerate(circuit_stops):
        if idx == len(circuit_stops) - 1:
            span = max(1, remaining)
        else:
            span = max(1, min(remaining - (len(circuit_stops) - idx - 1), round(days * st["ratio"])))
            remaining -= span
        allocated.append(span)

    stops_out = []
    cur = base_date
    for idx, (st, span) in enumerate(zip(circuit_stops, allocated)):
        arr = cur
        dep = cur + timedelta(days=span)
        stops_out.append({
            "destination": st["destination"],
            "arrival_date": arr.isoformat(),
            "departure_date": dep.isoformat(),
            "nights": span,
            "transport": st["transport"],
            "accommodation": st["accommodation"],
            "notes": f"{span} night(s) · {st['notes']}",
        })
        cur = dep
    return stops_out


def _fallback_safar_plan(
    origin_city: str,
    destination: str,
    days: int,
    travelers: int,
    total_budget: int,
    start_date: date | None,
    style: str,
    season: str,
    preferences: str,
) -> dict[str, Any]:
    dest_q = destination.strip().lower()
    pref_q = f"{dest_q} {preferences.strip().lower()}".strip()

    # Score every Indian circuit both on budget fit and keyword affinity
    scored: list[tuple[float, dict[str, Any], dict[str, Any]]] = []
    matched_explicit = None

    for circuit in INDIA_CIRCUITS:
        est = _calc_circuit_estimate(circuit, origin_city, days, travelers, style, season)
        if dest_q and (dest_q in circuit["name"].lower() or any(t in dest_q for t in circuit["tags"])):
            matched_explicit = (circuit, est)

        # Affordability score for reverse budgeting
        budget_diff = abs(est["estimated_total"] - total_budget)
        within_bonus = 20000 if est["estimated_total"] <= total_budget else -budget_diff * 0.5
        tag_hits = sum(1 for t in circuit["tags"] if t in pref_q)
        score = within_bonus + (tag_hits * 15000) - (budget_diff * 0.3)
        scored.append((score, circuit, est))

    scored.sort(key=lambda x: x[0], reverse=True)

    if matched_explicit:
        chosen_circuit, chosen_est = matched_explicit
    elif dest_q:
        # Custom destination outside predefined circuits -> craft tailored India template
        custom_circuit = {
            "name": destination.strip().title(),
            "title": f"EDITH {destination.strip().title()} Custom Expedition",
            "region": "cross",
            "highlights": f"Scenic road/rail route from {origin_city} to {destination.strip().title()} & local sightseeing",
            "stay_per_night_room": {"budget": 1400, "balanced": 2600, "comfort": 4800},
            "food_per_person_day": {"budget": 500, "balanced": 850, "comfort": 1400},
            "local_transport_per_day_group": {"budget": 2000, "balanced": 3000, "comfort": 4200},
            "activities_per_person_day": {"budget": 300, "balanced": 600, "comfort": 1000},
            "tags": [],
            "stops": [
                {"destination": f"{destination.strip().title()} Arrival & Hub", "ratio": 0.45, "transport": "Train / Flight / Highway", "accommodation": "Central Stay", "notes": "Arrival check-in, local orientation & evening market"},
                {"destination": f"{destination.strip().title()} Sightseeing Loop", "ratio": 0.55, "transport": "Local Cab / Two-Wheelers", "accommodation": "Scenic Stay", "notes": f"Full excursion{f' ({preferences})' if preferences else ''}, photography & farewell dinner"},
            ],
        }
        chosen_circuit = custom_circuit
        chosen_est = _calc_circuit_estimate(custom_circuit, origin_city, days, travelers, style, season)
    else:
        _, chosen_circuit, chosen_est = scored[0]

    start_dt = start_date or (date.today() + timedelta(days=30))
    end_dt = start_dt + timedelta(days=days)
    stops = _build_stops(chosen_circuit["stops"], days, start_dt)

    # Reverse budget alternatives ("Where can we go for ₹total_budget?")
    recommendations = []
    for _, circ, est in scored:
        fit = "Within Budget" if est["estimated_total"] <= total_budget else (
            "Near Budget" if est["estimated_total"] <= total_budget * 1.15 else "Stretch Budget"
        )
        recommendations.append({
            "destination": circ["name"],
            "estimated_total": est["estimated_total"],
            "per_person_cost": est["per_person_cost"],
            "recommended_mode": est["recommended_mode"],
            "fit_label": fit,
            "highlights": circ["highlights"],
        })

    delta = total_budget - chosen_est["estimated_total"]
    if delta >= 0:
        verdict = f"Within target budget by ₹{delta:,} (₹{chosen_est['per_person_cost']:,}/person)."
    else:
        verdict = f"Exceeds budget by ₹{abs(delta):,} — switch to Budget style or Off-Season to save ~₹{int(chosen_est['estimated_total'] * 0.2):,}."

    return {
        "engine": "safar-india-planner",
        "origin_city": origin_city,
        "destination": chosen_est["destination"],
        "trip_title": chosen_est["trip_title"],
        "trip_start_date": start_dt.isoformat(),
        "trip_end_date": end_dt.isoformat(),
        "days": days,
        "travelers": travelers,
        "target_budget": total_budget,
        "estimated_total": chosen_est["estimated_total"],
        "per_person_cost": chosen_est["per_person_cost"],
        "budget_delta": delta,
        "within_budget": delta >= 0,
        "verdict": verdict,
        "recommended_mode": chosen_est["recommended_mode"],
        "season": season,
        "style": style,
        "breakdown": chosen_est["breakdown"],
        "stops": stops,
        "notes": (
            f"Safar AI Budget Plan from {origin_city} ({travelers} travelers, {days} days, {style}/{season}). "
            f"Est. ₹{chosen_est['estimated_total']:,} total (₹{chosen_est['per_person_cost']:,}/person). "
            f"{chosen_circuit['highlights']}."
        ),
        "recommendations": recommendations[:4],
    }


def _call_gemini_json(parts: list[dict[str, Any]]) -> dict[str, Any] | None:
    api_key = (settings.gemini_api_key or "").strip().strip('"').strip("'")
    if not api_key:
        return None
    raw_model = (settings.gemini_model or "gemini-2.5-flash").strip()
    if not re.match(r"^[A-Za-z0-9._-]{2,80}$", raw_model):
        raise ValueError("Invalid Gemini model identifier")
    body = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.4},
    }
    encoded_body = json.dumps(body).encode("utf-8")

    # Pass key strictly in header (never in URL query strings) across AI Studio and Vertex Express
    endpoints = [
        f"https://generativelanguage.googleapis.com/v1beta/models/{raw_model}:generateContent",
        f"https://aiplatform.googleapis.com/v1/publishers/google/models/{raw_model}:generateContent",
    ]
    last_exc: Exception | None = None
    for url in endpoints:
        if not url.startswith("https://"):
            continue
        req = urllib.request.Request(
            url,
            data=encoded_body,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
                "User-Agent": "EDITH-Trip-Manager/2.0",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=18) as resp:  # nosec B310
                raw = json.loads(resp.read().decode("utf-8"))
            text_out = raw["candidates"][0]["content"]["parts"][0]["text"].strip()
            if text_out.startswith("```"):
                text_out = re.sub(r"^```(?:json)?\s*|\s*```$", "", text_out, flags=re.IGNORECASE | re.DOTALL).strip()
            return json.loads(text_out)
        except Exception as exc:
            sanitized_msg = str(exc).replace(api_key, "***")
            last_exc = RuntimeError(sanitized_msg)
            continue
    if last_exc:
        raise last_exc
    return None


async def generate_safar_trip_plan(
    origin_city: str,
    destination: str,
    days: int,
    travelers: int,
    total_budget: int,
    start_date: date | None,
    style: str,
    season: str,
    preferences: str,
) -> dict[str, Any]:
    """
    Generates a Safar-style Indian budget trip plan & cost breakdown.
    Uses live Gemini AI if GEMINI_API_KEY is configured, seamlessly backed by
    the deterministic Safar-India engine for speed and offline reliability.
    """
    baseline = _fallback_safar_plan(
        origin_city=origin_city,
        destination=destination,
        days=days,
        travelers=travelers,
        total_budget=total_budget,
        start_date=start_date,
        style=style,
        season=season,
        preferences=preferences,
    )

    if settings.gemini_api_key:
        start_str = (start_date or (date.today() + timedelta(days=30))).isoformat()
        prompt = (
            f"You are an expert Indian group trip & budget planner (like Safar Trip Planner). "
            f"Plan an India trip starting from {origin_city} for {travelers} travelers for {days} days "
            f"starting {start_str}. Target group budget: INR {total_budget}. Style: {style}. Season: {season}. "
            f"Requested destination: '{destination or 'Recommend best affordable Indian destination fitting budget'}'. "
            f"Preferences: '{preferences or 'balanced sightseeing, good stays, road trip'}'. "
            f"Return STRICT JSON with keys: destination (str), trip_title (str), recommended_mode (str), "
            f"breakdown (dict with ints: return_travel, local_transit, accommodation, food_and_dining, activities_and_permits, emergency_buffer), "
            f"notes (str summarizing tips & seasonal advice), stops (list of 2-5 dicts with: destination, nights (int), transport, accommodation, notes)."
        )
        try:
            ai_data = await asyncio.to_thread(_call_gemini_json, [{"text": prompt}])
            if ai_data and isinstance(ai_data.get("stops"), list) and ai_data["stops"]:
                bd = ai_data.get("breakdown") or {}
                safe_bd = {
                    k: max(0, int(bd.get(k, baseline["breakdown"][k])))
                    for k in baseline["breakdown"]
                }
                est_total = sum(safe_bd.values())
                per_person = int(round(est_total / max(1, travelers)))
                delta = total_budget - est_total

                cur = date.fromisoformat(start_str)
                ai_stops = []
                for idx, s in enumerate(ai_data["stops"][:8]):
                    nights = max(1, int(s.get("nights", 1)))
                    dep = cur + timedelta(days=nights)
                    ai_stops.append({
                        "destination": str(s.get("destination", f"Stop {idx+1}"))[:150],
                        "arrival_date": cur.isoformat(),
                        "departure_date": dep.isoformat(),
                        "nights": nights,
                        "transport": str(s.get("transport", "Cab / Train"))[:120],
                        "accommodation": str(s.get("accommodation", "Guesthouse"))[:120],
                        "notes": str(s.get("notes", ""))[:800],
                    })
                    cur = dep

                baseline.update({
                    "engine": "gemini-ai + safar-calculator",
                    "destination": str(ai_data.get("destination", baseline["destination"])),
                    "trip_title": str(ai_data.get("trip_title", baseline["trip_title"]))[:120],
                    "recommended_mode": str(ai_data.get("recommended_mode", baseline["recommended_mode"])),
                    "trip_end_date": cur.isoformat(),
                    "breakdown": safe_bd,
                    "estimated_total": est_total,
                    "per_person_cost": per_person,
                    "budget_delta": delta,
                    "within_budget": delta >= 0,
                    "verdict": (
                        f"AI Estimate: ₹{est_total:,} total (₹{per_person:,}/person). "
                        + (f"Saves ₹{delta:,} vs budget." if delta >= 0 else f"Over budget by ₹{abs(delta):,}.")
                    ),
                    "stops": ai_stops,
                    "notes": str(ai_data.get("notes", baseline["notes"]))[:2000],
                })
        except Exception:
            pass

    return baseline


def parse_receipt_text(raw_text: str) -> dict[str, Any]:
    """Parses plain bill text / WhatsApp bill copy into structured line items + tax."""
    items: list[dict[str, Any]] = []
    tax_amount = 0
    lines = [ln.strip() for ln in (raw_text or "").splitlines() if ln.strip()]

    skip_words = ("total", "subtotal", "sub total", "grand total", "balance", "cash", "upi", "thank")
    tax_words = ("gst", "cgst", "sgst", "tax", "service charge", "packaging", "delivery")

    for line in lines:
        low = line.lower()
        # Match trailing price like "... 420", "... Rs 420.00", "... ₹ 1,250"
        m = re.search(r"(?:rs\.?|inr|₹)?\s*(\d[\d,]*(?:\.\d{1,2})?)\s*$", line, flags=re.IGNORECASE)
        if not m:
            continue
        amt = int(round(float(m.group(1).replace(",", ""))))
        if amt <= 0:
            continue
        label = re.sub(r"[-:|₹RsINR\s]+$", "", line[: m.start()], flags=re.IGNORECASE).strip()
        if not label:
            label = "Bill Item"

        if any(tw in low for tw in tax_words):
            tax_amount += amt
        elif any(sw in low for sw in skip_words):
            continue
        else:
            items.append({"name": label[:120], "amount": amt})

    return {
        "title": "Group Bill",
        "category": "Food & Dining",
        "tax_amount": tax_amount,
        "items": items,
        "source": "text-parser",
    }


async def parse_bill_photo_or_text(
    receipt_image: str | None = None,
    raw_text: str = "",
) -> dict[str, Any]:
    """
    Extracts itemized bill lines and tax from an uploaded receipt photo (via Gemini Vision
    when GEMINI_API_KEY is present) or pasted receipt text.
    """
    if receipt_image and settings.gemini_api_key:
        try:
            mime_type = "image/jpeg"
            b64_data = receipt_image
            if receipt_image.startswith("data:") and "," in receipt_image:
                header, b64_data = receipt_image.split(",", 1)
                if ";" in header and ":" in header:
                    mime_type = header.split(":", 1)[1].split(";", 1)[0]

            prompt = (
                "Extract all purchased line items and total tax/GST/service charge from this Indian receipt photo. "
                "Return STRICT JSON: {\"title\": string merchant/purpose, \"category\": one of "
                "[\"Food & Dining\", \"Accommodation\", \"Fuel\", \"Transport / Cab\", \"Activities\", \"Shopping\", \"Other\"], "
                "\"tax_amount\": integer INR rounded (sum of GST/CGST/SGST/delivery/service fees, 0 if none), "
                "\"items\": [{\"name\": string item with qty if shown, \"amount\": integer INR rounded}]}. "
                "Do NOT include Grand Total / Sub Total inside items."
            )
            parts = [
                {"text": prompt},
                {"inlineData": {"mimeType": mime_type, "data": b64_data}},
            ]
            ai_bill = await asyncio.to_thread(_call_gemini_json, parts)
            if ai_bill and isinstance(ai_bill.get("items"), list):
                clean_items = []
                for it in ai_bill["items"]:
                    amt = int(round(float(it.get("amount", 0))))
                    if amt > 0:
                        clean_items.append({"name": str(it.get("name", "Item"))[:120], "amount": amt})
                if clean_items:
                    return {
                        "title": str(ai_bill.get("title", "Scanned Bill"))[:120],
                        "category": str(ai_bill.get("category", "Food & Dining")),
                        "tax_amount": max(0, int(round(float(ai_bill.get("tax_amount", 0))))),
                        "items": clean_items,
                        "source": "gemini-vision",
                    }
        except Exception:
            pass

    if raw_text and raw_text.strip():
        return parse_receipt_text(raw_text)

    return {
        "title": "Uploaded Bill",
        "category": "Food & Dining",
        "tax_amount": 0,
        "items": [],
        "source": "manual-ready",
        "note": "Bill image attached. Add dishes/items below and tap who shared each one (set GEMINI_API_KEY in Render to enable automatic photo OCR).",
    }


def compute_itemized_splits(
    items: list[dict[str, Any]],
    tax_amount: int,
    participants: list[str],
    paid_by_user_id: str,
) -> tuple[int, list[dict[str, int]]]:
    """
    Divides each item equally across its selected consumers (exact integer rupees,
    remainder assigned cleanly), adds proportional GST/tax across subtotals, and
    returns (total_bill_amount, splits_list).
    """
    per_user: dict[str, int] = {uid: 0 for uid in participants}
    items_total = 0

    for item in items:
        amt = int(item["amount"])
        consumers = [uid for uid in item["shared_by"] if uid in per_user]
        if not consumers:
            consumers = list(participants)
        items_total += amt
        base, rem = divmod(amt, len(consumers))
        for idx, uid in enumerate(consumers):
            per_user[uid] += base + (1 if idx < rem else 0)

    total_amount = items_total + max(0, int(tax_amount))
    if tax_amount > 0 and items_total > 0:
        tax_alloc = []
        for uid in participants:
            exact = tax_amount * (per_user[uid] / items_total)
            floored = int(exact // 1)
            tax_alloc.append([uid, floored, exact - floored])
        rem_tax = tax_amount - sum(x[1] for x in tax_alloc)
        for x in sorted(tax_alloc, key=lambda row: row[2], reverse=True)[:rem_tax]:
            x[1] += 1
        for uid, tax_share, _ in tax_alloc:
            per_user[uid] += tax_share
    elif tax_amount > 0:
        base_t, rem_t = divmod(tax_amount, len(participants))
        for idx, uid in enumerate(participants):
            per_user[uid] += base_t + (1 if idx < rem_t else 0)

    splits = [{"user_id": uid, "share_amount": per_user[uid]} for uid in participants]
    return total_amount, splits
