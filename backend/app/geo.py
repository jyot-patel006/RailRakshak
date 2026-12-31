import math


def haversine_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest_station(stations, lat, lon):
    """Returns (station, distance_m) or (None, None)."""
    if lat is None or lon is None or not stations:
        return None, None
    best = min(stations, key=lambda s: haversine_m(lat, lon, s.lat, s.lon))
    return best, round(haversine_m(lat, lon, best.lat, best.lon), 1)


def point_on_route(stops, km):
    """Linear interpolation of a position `km` along a route made of RouteStop rows.

    Returns (lat, lon, last_stop, next_stop). Route geometry is a straight-line
    approximation between stations (synthetic demo data, not surveyed track).
    """
    if not stops:
        return None, None, None, None
    if km <= stops[0].km:
        s = stops[0]
        return s.station.lat, s.station.lon, s, stops[1] if len(stops) > 1 else None
    for a, b in zip(stops, stops[1:]):
        if a.km <= km <= b.km:
            f = 0 if b.km == a.km else (km - a.km) / (b.km - a.km)
            return (a.station.lat + f * (b.station.lat - a.station.lat),
                    a.station.lon + f * (b.station.lon - a.station.lon), a, b)
    s = stops[-1]
    return s.station.lat, s.station.lon, s, None
