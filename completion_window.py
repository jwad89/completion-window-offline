"""Choose a completion window using an offline application policy."""
import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys

BUFFER_MINUTES = 15
DISCOUNTED_WINDOWS = (("8h", 480), ("2h", 120))
# Model token discount below Standard, from OpenAI's background guide (checked 2026-12-15).
DISCOUNT_PERCENT = {"8h": 40, "2h": 30}
CHOICES = frozenset(("soonest", "rejected", *(name for name, _ in DISCOUNTED_WINDOWS)))


def choose(minutes, stream):
    if type(minutes) is not int or minutes <= 0:
        return "rejected", None, "Deadline must be a positive integer in minutes."
    if stream:
        return "soonest", None, "Streaming requested. Discounted windows require no streaming."
    for name, window_minutes in DISCOUNTED_WINDOWS:
        if minutes >= window_minutes + BUFFER_MINUTES:
            reason = f"{window_minutes} window minutes plus {BUFFER_MINUTES} buffer minutes fit."
            return name, window_minutes, reason
    return "soonest", None, "No discounted window fits with the local buffer."


def request_fields(choice):
    """Fields to merge into a Responses API create request, or None to send it unchanged."""
    if choice not in DISCOUNT_PERCENT:
        return None
    return {
        "background": True,
        "stream": False,
        "service_tier": "default",
        "background_options": {"completion_window": choice},
    }


def warning(choice):
    if choice in DISCOUNT_PERCENT:
        return "The API targets completion within the window; it does not promise it."
    if choice == "soonest":
        return "soonest has no documented completion target; check the deadline yourself."
    return None


def _parse_iso(value):
    """Parse an ISO 8601 timestamp, normalizing trailing Z for Python 3.9/3.10."""
    if isinstance(value, str) and value.endswith(("Z", "z")):
        value = value[:-1] + "+00:00"
    return datetime.fromisoformat(value)


def minutes_until(by, now=None):
    """Whole minutes from now until an ISO 8601 time that includes a UTC offset."""
    deadline = _parse_iso(by)
    if deadline.tzinfo is None:
        raise ValueError("--by needs a UTC offset, for example 2026-12-10T09:00-05:00.")
    now = datetime.now(timezone.utc) if now is None else _parse_iso(now)
    if now.tzinfo is None:
        raise ValueError("--now needs a UTC offset.")
    return int((deadline - now).total_seconds() // 60)


def trace(minutes, stream):
    choice, window_minutes, reason = choose(minutes, stream)
    return {
        "minutes": minutes,
        "stream": stream,
        "choice": choice,
        "window_minutes": window_minutes,
        "buffer_minutes": BUFFER_MINUTES,
        "discount_percent": DISCOUNT_PERCENT.get(choice, 0),
        "request": request_fields(choice),
        "warning": warning(choice),
        "reason": reason,
    }


def read_fixtures(path):
    def reject_constant(value):
        raise ValueError(f"Non-JSON constant: {value}")

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("Fixture number exceeds the supported finite range.")
        return number

    def unique_keys(pairs):
        keys = [key for key, _ in pairs]
        if len(keys) != len(set(keys)):
            raise ValueError("Fixture object has a duplicate key.")
        return dict(pairs)

    try:
        rows = json.loads(
            path.read_text(encoding="utf-8-sig"),
            parse_constant=reject_constant,
            parse_float=finite_float,
            object_pairs_hook=unique_keys,
        )
    except RecursionError:
        raise ValueError("Fixture file is nested too deeply.") from None
    if not isinstance(rows, list) or not rows:
        raise ValueError("Fixture file must contain a nonempty JSON array.")
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or set(row) != {"minutes", "stream", "expected"}:
            raise ValueError(f"Fixture {index} must have minutes, stream, and expected fields.")
        if type(row["minutes"]) is not int:
            raise ValueError(f"Fixture {index} minutes must be a JSON integer.")
        if type(row["stream"]) is not bool:
            raise ValueError(f"Fixture {index} stream must be a JSON boolean.")
        expected = row["expected"]
        if not isinstance(expected, str) or expected not in CHOICES:
            raise ValueError(f"Fixture {index} expected choice is invalid.")
    return rows


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    single = commands.add_parser("choose", help="Choose an option for one deadline.")
    single.add_argument("minutes", nargs="?", help="Positive integer minutes until your deadline.")
    single.add_argument("--by", help="Deadline as ISO 8601 with a UTC offset, instead of minutes.")
    single.add_argument("--now", help=argparse.SUPPRESS)
    single.add_argument("--stream", action="store_true", help="Require streaming.")
    suite = commands.add_parser("fixtures", help="Trace a JSON fixture suite and check expectations.")
    suite.add_argument("path", type=Path, help="Path to a local fixture file.")
    args = parser.parse_args(argv)
    if args.command == "choose":
        minutes = None
        if (args.minutes is None) == (args.by is None):
            parser.error("Give either MINUTES or --by, not both.")
        if args.by is not None:
            try:
                minutes = minutes_until(args.by, args.now)
            except ValueError as error:
                parser.error(str(error))
            if minutes <= 0:
                parser.error("--by must be in the future (at least 1 whole minute ahead).")
        elif args.minutes.isascii() and args.minutes.isdecimal():
            try:
                minutes = int(args.minutes)
            except ValueError:
                parser.error("Deadline must be a positive integer in minutes.")
        result = trace(minutes, args.stream)
        if result["choice"] == "rejected":
            parser.error(result["reason"])
        print(json.dumps(result))
        return 0

    try:
        rows = read_fixtures(args.path)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    status = 0
    for row in rows:
        result = trace(row["minutes"], row["stream"])
        result["expected"] = row["expected"]
        result["matches"] = result["choice"] == row["expected"]
        if not result["matches"]:
            status = 1
        print(json.dumps(result, allow_nan=False))
    return status


if __name__ == "__main__":
    sys.exit(main())
