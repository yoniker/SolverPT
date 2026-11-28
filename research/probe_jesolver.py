"""Reproduce the river update and suit-specific lock probes for JESolver 1085."""

import argparse
import csv
import subprocess
import sys
from pathlib import Path


def hand(text):
    return frozenset((text[:2], text[2:]))


def run(engine, commands):
    process = subprocess.run(
        [engine, "-t"],
        cwd=Path(engine).parent,
        input="\n".join([*commands, "exit", ""]),
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=30,
    )
    rows = process.stdout.splitlines()
    if process.returncode:
        reported = next((line for line in rows if line.startswith("ERROR:")), process.stderr.strip())
        raise RuntimeError(reported or f"JESolver exited with status {process.returncode}")
    return rows


def table(rows, label):
    start = rows.index(label) + 1
    result = []
    for line in rows[start:]:
        if line == "END":
            break
        parts = line.split()
        if len(parts) == 1326:
            result.append(list(map(float, parts)))
    return result


def frequency_table(hands, probability):
    return " ".join(str(probability(holding)) for holding in hands)


def river(engine, hands, writer):
    value, bluff, caller = map(hand, ("AsAh", "7c6c", "KhKd"))
    slots = [hands.index(holding) for holding in (value, bluff, caller)]
    for compression in (0, 5):
        setup = [
            "set_threads 1", "set_board Qs Jh 2h 9c Ad", "set_eff_stack 1000",
            "set_pot 0 0 1000", "set_isomorphism 0 0", f"set_compression {compression}",
            "set_info_freq 1",
            "set_range OOP " + frequency_table(hands, lambda h: int(h in (value, bluff))),
            "set_range IP " + frequency_table(hands, lambda h: int(h == caller)),
            "add_line 0 0", "add_line 500 500", "build_tree", "set_accuracy 0 chips",
            "show_children r:0", "show_children r:0:b500",
        ]
        for step in range(9):
            commands = setup.copy()
            if step:
                commands += [f"go {step} steps block", "wait_for_solver"]
            rows = run(engine, commands + [
                "echo ROOT", "show_strategy r:0",
                "echo FACING", "show_strategy r:0:b500", "calc_results", "get_all_values",
            ])
            for node in ("r:0:b500", "r:0:b500:c"):
                assert any(a == "child 0:" and b == node for a, b in zip(rows, rows[1:]))
            root, response = (table(rows, marker) for marker in ("ROOT", "FACING"))
            variables = {k: v for line in rows if line.startswith("solver_")
                         for k, v in [line.split(maxsplit=1)]}
            if step:
                assert int(variables["solver_iterations"]) == step
            writer.writerow([
                compression, step, root[0][slots[0]], root[0][slots[1]], response[0][slots[2]],
                *[variables.get(key, "") for key in ("solver_ev_oop", "solver_ev_ip",
                    "solver_mes_oop", "solver_mes_ip", "solver_exploitability")],
            ])


def locks(engine, hands, writer):
    fixture = Path(__file__).parent / "fixtures" / "3bet-flop-1.upi"
    setup = fixture.read_text().split("set_accuracy", 1)[0].splitlines()
    club, diamond = map(hand, ("AcKc", "AdKd"))
    for reuse in (0, 1):
        for asymmetric_range in (False, True):
            commands = [f"set_isomorphism {reuse} {reuse}" if line.startswith("set_isomorphism ")
                        else line for line in setup]
            if asymmetric_range:
                start = next(i for i, line in enumerate(commands) if line.startswith("set_range OOP "))
                _, player, *weights = commands[start].split()
                weights[hands.index(club)] = "0.5"
                commands[start] = " ".join(["set_range", player, *weights])
            node = "r:0:c:c:9c"
            commands += [
                f"show_children {node}",
                f"set_strategy {node} 0 " + frequency_table(hands, lambda h: int(h == club)),
                f"set_strategy {node} 1 " + frequency_table(hands, lambda _: 0),
                f"set_strategy {node} 2 " + frequency_table(hands, lambda h: int(h != club)),
                f"lock_node {node}",
            ]
            for card in ("9c", "9d"):
                commands += [
                    f"echo NODE_{card}", f"show_node r:0:c:c:{card}",
                    f"echo STRATEGY_{card}", f"show_strategy r:0:c:c:{card}",
                ]
            try:
                rows = run(engine, commands)
            except RuntimeError as error:
                if reuse and asymmetric_range and "build_tree inconsistent range" in str(error):
                    writer.writerow([reuse, 1, "", "", "", "", str(error)])
                    continue
                raise
            assert any(a == "child 0:" and b == f"{node}:b9100" for a, b in zip(rows, rows[1:]))
            for card in ("9c", "9d"):
                start = rows.index(f"NODE_{card}")
                end = rows.index(f"STRATEGY_{card}")
                locked = any("LOCKED" in line for line in rows[start:end])
                probabilities = table(rows, f"STRATEGY_{card}")[0]
                writer.writerow([reuse, int(asymmetric_range), card, int(locked),
                    probabilities[hands.index(club)], probabilities[hands.index(diamond)], ""])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", type=lambda p: str(Path(p).resolve()))
    parser.add_argument("probe", choices=("river", "locks"))
    args = parser.parse_args()
    order = next(line.split() for line in run(args.engine, ["show_hand_order"])
                 if len(line.split()) == 1326)
    hands = [hand(h) for h in order]
    assert len(set(hands)) == 1326
    writer = csv.writer(sys.stdout, lineterminator="\n")
    if args.probe == "river":
        writer.writerow(["compression", "steps", "aa_bet", "seven_six_bet", "kk_call",
                         "oop_ev", "ip_ev", "oop_br", "ip_br", "exploitability_chips"])
        river(args.engine, hands, writer)
    else:
        writer.writerow(["suit_reuse", "asymmetric_range", "turn", "locked",
                         "ac_kc_jam", "ad_kd_jam", "error"])
        locks(args.engine, hands, writer)


if __name__ == "__main__":
    main()
