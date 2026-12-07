import subprocess
from pathlib import Path


class CameraDetector:

    CAMERA_VENDOR_ID = "a16f"
    CAMERA_PRODUCT_ID = "0304"

    @classmethod
    def is_connected(cls):

        try:

            result = subprocess.run(
                [
                    "lsusb",
                    "-d",
                    f"{cls.CAMERA_VENDOR_ID}:{cls.CAMERA_PRODUCT_ID}",
                ],
                capture_output=True,
                text=True,
                timeout=1,
            )

            return (
                result.returncode == 0
                and bool(result.stdout.strip())
            )

        except (
            subprocess.SubprocessError,
            OSError,
        ):

            return False

    @classmethod
    def find_video_device(cls):

        """
        Find the /dev/videoX node belonging to the known USB camera.

        Returns:
            str | None:
                The camera video device path, for example
                '/dev/video1', or None if the camera cannot
                be found.
        """

        if not cls.is_connected():
            return None

        video_devices = sorted(
            Path("/dev").glob("video*"),
            key=lambda path: (
                int(path.name[5:])
                if path.name[5:].isdigit()
                else float("inf")
            ),
        )

        for device in video_devices:

            try:

                result = subprocess.run(
                    [
                        "udevadm",
                        "info",
                        "--query=property",
                        "--name",
                        str(device),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=1,
                )

                if result.returncode != 0:
                    continue

                properties = {}

                for line in result.stdout.splitlines():

                    if "=" not in line:
                        continue

                    key, value = line.split(
                        "=",
                        1,
                    )

                    properties[key] = value

                vendor_id = properties.get(
                    "ID_VENDOR_ID"
                )

                product_id = properties.get(
                    "ID_MODEL_ID"
                )

                if (
                    vendor_id == cls.CAMERA_VENDOR_ID
                    and product_id == cls.CAMERA_PRODUCT_ID
                ):

                    return str(device)

            except (
                subprocess.SubprocessError,
                OSError,
            ):

                continue

        return None
