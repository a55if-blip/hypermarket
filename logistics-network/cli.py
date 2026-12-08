#!/usr/bin/env python3
"""CLI for the Maldives logistics network.

    python3 cli.py summary
    python3 cli.py plan MALE MAAFUSHI --day 1 --time 08:00
    python3 cli.py reach MALE --hours 6 --day 1 --time 08:00
    python3 cli.py eta MALE FERIDHOO --day 1 --time 07:30
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import network as net_mod  # noqa: E402

DATA = Path(__file__).parent / "data"
DAY_NAMES = net_mod.DAY_NAMES


def parse_time(s: str) -> int:
    h, m = s.split(":")
    return int(h) * 60 + int(m)


def parse_day(s: str) -> int:
    s = s.strip()
    if s.isdigit():
        return int(s) % 7
    for i, n in enumerate(DAY_NAMES):
        if n.lower() == s.lower()[:3]:
            return i
    raise SystemExit(f"unknown day: {s}")


def fmt_abs(abs_min: int) -> str:
    d, t = divmod(abs_min, net_mod.MINUTES_PER_DAY)
    return f"{DAY_NAMES[d % 7]} {t // 60:02d}:{t % 60:02d}"


def main() -> int:
    ap = argparse.ArgumentParser(description="Maldives logistics network")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("summary", help="network overview")

    p = sub.add_parser("plan", help="earliest-arrival journey")
    p.add_argument("src")
    p.add_argument("dst")
    p.add_argument("--day", default="1")
    p.add_argument("--time", default="08:00")
    p.add_argument("--mode", default="reliable", choices=["reliable", "optimistic"])

    r = sub.add_parser("reach", help="islands reachable within N hours")
    r.add_argument("src")
    r.add_argument("--hours", type=float, default=6)
    r.add_argument("--day", default="1")
    r.add_argument("--time", default="08:00")
    r.add_argument("--json", action="store_true")

    e = sub.add_parser("eta", help="delivery ETA as JSON")
    e.add_argument("src")
    e.add_argument("dst")
    e.add_argument("--day", default="1")
    e.add_argument("--time", default="08:00")

    args = ap.parse_args()
    net = net_mod.load(DATA)

    if args.cmd == "summary":
        print(json.dumps(net_mod.summary(net), indent=2))

    elif args.cmd == "plan":
        day, minute = parse_day(args.day), parse_time(args.time)
        j = net_mod.plan(net, args.src, args.dst, day, minute, mode=args.mode)
        if j is None:
            print(f"No journey {args.src} -> {args.dst} "
                  f"({DAY_NAMES[day]} {args.time}, {args.mode})")
            return 1
        print(f"{j.hops[0].leg.from_stop} -> {j.hops[-1].leg.to_stop}")
        print(f"depart {fmt_abs(j.depart_abs)}   arrive {fmt_abs(j.arrive_abs)}")
        print(f"duration {j.duration_min} min   transfers {j.transfers}")
        print(j.describe())

    elif args.cmd == "reach":
        day, minute = parse_day(args.day), parse_time(args.time)
        res = net_mod.reachable(net, args.src, day, minute, args.hours)
        if args.json:
            print(json.dumps({k: fmt_abs(v) for k, v in res.items()}, indent=2))
        else:
            print(f"Reachable from {args.src.upper()} within {args.hours}h "
                  f"from {DAY_NAMES[day]} {args.time}: {len(res)} islands")
            for sid, arr in sorted(res.items(), key=lambda kv: kv[1]):
                st = net.stops[sid]
                pop = f"{st.population:,}" if st.population else "?"
                print(f"  {fmt_abs(arr)}  {st.name:<22} {st.atoll:<4} pop {pop}")

    elif args.cmd == "eta":
        day, minute = parse_day(args.day), parse_time(args.time)
        print(json.dumps(net_mod.eta(net, args.src, args.dst, day, minute), indent=2))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
