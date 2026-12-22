from routing.services.geo import haversine_miles


NYC = (40.7128, -74.0060)
PHILLY = (39.9526, -75.1652)
CHICAGO = (41.8781, -87.6298)
LA = (34.0522, -118.2437)
TORONTO = (43.6532, -79.3832)


def straight_route(start, finish, points=40, distance_miles=None, waypoints=None):
    if waypoints:
        coords = []
        legs = [start, *waypoints, finish]
        for leg_start, leg_finish in zip(legs, legs[1:]):
            segment = straight_route(leg_start, leg_finish, points=points)
            if coords:
                segment["coordinates_latlon"] = segment["coordinates_latlon"][1:]
            coords.extend(segment["coordinates_latlon"])
        measured = 0.0
        for i in range(1, len(coords)):
            measured += haversine_miles(*coords[i - 1], *coords[i])
        return {
            "distance_miles": float(distance_miles if distance_miles is not None else measured),
            "duration_seconds": measured * 60,
            "geojson": {
                "type": "LineString",
                "coordinates": [[lon, lat] for lat, lon in coords],
            },
            "coordinates_latlon": coords,
        }
    coords = []
    for i in range(points):
        t = i / (points - 1)
        lat = start[0] + (finish[0] - start[0]) * t
        lon = start[1] + (finish[1] - start[1]) * t
        coords.append((lat, lon))
    measured = 0.0
    for i in range(1, len(coords)):
        measured += haversine_miles(*coords[i - 1], *coords[i])
    return {
        "distance_miles": float(distance_miles if distance_miles is not None else measured),
        "duration_seconds": measured * 60,
        "geojson": {
            "type": "LineString",
            "coordinates": [[lon, lat] for lat, lon in coords],
        },
        "coordinates_latlon": coords,
    }
