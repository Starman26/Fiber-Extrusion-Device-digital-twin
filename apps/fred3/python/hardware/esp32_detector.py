import subprocess


class ESP32Detector:

    ESP32_VENDOR_ID = "10c4"
    ESP32_PRODUCT_ID = "ea60"

    @classmethod
    def is_connected(cls):

        try:

            result = subprocess.run(
                [
                    "lsusb",
                    "-d",
                    f"{cls.ESP32_VENDOR_ID}:{cls.ESP32_PRODUCT_ID}",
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
