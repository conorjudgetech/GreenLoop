import argparse
import glob
import json
import os
import sys
import time
import urllib.error
import urllib.request

DYMO_VENDOR = "00000922"
SYS_HIDRAW = "/sys/class/hidraw"
REPORT_LENGTH = 6
CHANGE_GRAMS = 50
SETTLE_REPORTS = 3
SETTLE_GRAMS = 10
RETRY_SECONDS = (1, 2, 4, 8, 15, 30)
ANSWER_SECONDS = 60
ITEM = "Spent coffee grounds"

# Source: https://new.antradar.com/blog-dymo-usb-scale-interface-specs
WEIGHT_REPORT = 0x03
GRAMS = 0x02
OUNCES = 0x0B
# Source: https://www.nist.gov/document/2026-nist-handbook-44-appendix-c
GRAMS_PER_OUNCE = 28.349523125
# Source: https://github.com/erjiang/usbscale/blob/master/usbscale.c
STABLE_AT_ZERO = 0x02
STABLE = 0x04


def read_grams(report):
    if len(report) != REPORT_LENGTH or report[0] != WEIGHT_REPORT:
        return None
    status, unit = report[1], report[2]
    if status == STABLE_AT_ZERO:
        return 0.0
    if status != STABLE or unit not in (GRAMS, OUNCES):
        return None
    exponent = report[3] - 256 if report[3] > 127 else report[3]
    weight = (report[4] | report[5] << 8) * 10**exponent
    return round(weight * GRAMS_PER_OUNCE if unit == OUNCES else weight, 1)


def find_scale():
    for uevent in sorted(glob.glob(f"{SYS_HIDRAW}/hidraw*/device/uevent")):
        with open(uevent) as file:
            for line in file:
                if line.startswith("HID_ID=") and line.split(":")[1] == DYMO_VENDOR:
                    return "/dev/" + uevent.split("/")[-3]
    return None


def settings():
    missing = [name for name in ("GREENLOOP_API", "DEVICE_KEY") if not os.environ.get(name)]
    if not (os.environ.get("BUSINESS_EMAIL") or os.environ.get("BUSINESS_ID")):
        missing.append("BUSINESS_EMAIL")
    if missing:
        sys.exit(f"Set {', '.join(missing)} in the environment.")
    if os.environ.get("BUSINESS_EMAIL"):
        business = {"business_email": os.environ["BUSINESS_EMAIL"]}
    else:
        business = {"business_id": os.environ["BUSINESS_ID"]}
    return {"api": os.environ["GREENLOOP_API"].rstrip("/"), "key": os.environ["DEVICE_KEY"],
            "business": business, "item": os.environ.get("ITEM", ITEM)}


def post(config, kg):
    body = {**config["business"], "weight_kg": kg, "item": config["item"]}
    request = urllib.request.Request(
        f"{config['api']}/api/devices/readings", data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json", "X-Device-Key": config["key"]},
    )
    with urllib.request.urlopen(request, timeout=ANSWER_SECONDS) as response:
        return response.status


def send(config, grams):
    kg = round(grams / 1000, 3)
    for wait in (*RETRY_SECONDS, None):
        try:
            status = post(config, kg)
        except urllib.error.HTTPError as error:
            print(f"Refused {kg} kg: {error.code}", flush=True)
            return False
        except OSError:
            if wait is None:
                print(f"Not sent {kg} kg: no network", flush=True)
                return False
            time.sleep(wait)
            continue
        print(f"Sent {kg} kg: {status}", flush=True)
        return True


def reports(device):
    with open(device, "rb", buffering=0) as scale:
        while report := scale.read(64):
            yield report


def settled(recent):
    return (len(recent) == SETTLE_REPORTS and None not in recent
            and max(recent) - min(recent) <= SETTLE_GRAMS)


def watch(found, config, show):
    last, recent = None, []
    for report in found:
        grams = read_grams(report)
        recent = [*recent, grams][-SETTLE_REPORTS:]
        if show:
            print(report.hex(" "), "unreadable" if grams is None else f"{grams} g", flush=True)
        elif settled(recent) and (last is None or abs(grams - last) > CHANGE_GRAMS):
            if send(config, grams):
                last = grams


def main(argv=None):
    parser = argparse.ArgumentParser(description="Send the bin scale's weight to GreenLoop.")
    parser.add_argument("--device", help="hidraw path, such as /dev/hidraw0")
    parser.add_argument("--weight", type=float, help="send one reading in kg and stop")
    parser.add_argument("--print", action="store_true", help="show raw reports and weights")
    args = parser.parse_args(argv)
    if args.weight is not None:
        return 0 if send(settings(), args.weight * 1000) else 1
    config = None if args.print else settings()
    device = args.device or find_scale()
    if not device:
        sys.exit("No DYMO scale found. Plug it in or pass --device.")
    watch(reports(device), config, args.print)
    return 0


if __name__ == "__main__":
    sys.exit(main())
