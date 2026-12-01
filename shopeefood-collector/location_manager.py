
import math
import subprocess


class LocationManager:

    def __init__(self, serial="emulator-5554"):
        self.serial = serial

    def set_location(self, latitude, longitude):

        if type(latitude) not in (int,float) or type(longitude) not in (int,float) or not math.isfinite(latitude) or not math.isfinite(longitude):
            raise ValueError("Invalid coordinates")

        if not -90 <= latitude <= 90:
            raise ValueError("Invalid latitude")

        if not -180 <= longitude <= 180:
            raise ValueError("Invalid longitude")

        command = [
            "adb",
            "-s", self.serial,
            "emu",
            "geo",
            "fix",
            f"{longitude:.6f}",
            f"{latitude:.6f}"
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=15,
            check=True
        )

        if result.stdout.strip() != "OK":
            raise RuntimeError(
                f"Cannot set location: {result.stdout}"
            )

        print(
            f"[GPS_SET] "
            f"latitude={latitude}, "
            f"longitude={longitude}",
            flush=True
        )

    def get_location_dump(self):

        result = subprocess.run(
            [
                "adb",
                "-s", self.serial,
                "shell",
                "dumpsys", "location"
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=True
        )

        return result.stdout


if __name__ == "__main__":

    manager = LocationManager()

    manager.set_location(
        latitude=10.790141,
        longitude=106.690460
    )

    print(manager.get_location_dump())
