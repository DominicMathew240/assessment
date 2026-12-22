from rest_framework import serializers


class LocationField(serializers.Field):
    default_error_messages = {
        "invalid": "Must be a US place name, [lat, lon], or an object with lat and lon.",
    }

    def to_internal_value(self, data):
        if isinstance(data, str):
            value = data.strip()
            if not value:
                self.fail("invalid")
            return value
        if isinstance(data, (list, tuple)):
            if len(data) != 2:
                raise serializers.ValidationError("Coordinate arrays must be [lat, lon].")
            try:
                return [float(data[0]), float(data[1])]
            except (TypeError, ValueError) as exc:
                raise serializers.ValidationError("Latitude and longitude must be numbers.") from exc
        if isinstance(data, dict):
            if not any(key in data for key in ("lat", "latitude")) or not any(
                key in data for key in ("lon", "lng", "longitude")
            ):
                raise serializers.ValidationError("Coordinate objects must include lat and lon.")
            return data
        self.fail("invalid")

    def to_representation(self, value):
        return value


class RouteRequestSerializer(serializers.Serializer):
    start = LocationField()
    finish = LocationField()

    def validate(self, attrs):
        if attrs.get("start") in (None, "") or attrs.get("finish") in (None, ""):
            raise serializers.ValidationError("Both start and finish are required.")
        return attrs
