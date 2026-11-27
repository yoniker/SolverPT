#include "signal_switch_schedule.hpp"

#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <limits>

namespace {
using namespace signal_switch;

class GameSolver {
    std::vector<Mode> modes;
    std::vector<PolicySchedule> schedules;
    int prior;

public:
    GameSolver(std::size_t count, bool scheduled, int initial_prior)
        : modes(make_game(count, !scheduled)), prior(initial_prior) {
        if (scheduled) {
            schedules.reserve(count);
            for (const Mode& mode : modes) schedules.emplace_back(mode);
        }
    }

    void apply(Edit edit) {
        if (edit.kind == EditKind::prior) {
            require(edit.value >= 0 && edit.value <= prior_grid, "invalid root probability");
            prior = edit.value;
            return;
        }
        require(edit.mode < modes.size(), "invalid mode number");
        require(edit.value >= free_policy && edit.value <= grid, "invalid policy lock");
        Mode& mode = modes[edit.mode];
        if (edit.kind == EditKind::second_player) {
            mode.second_player_lock = edit.value;
            return;
        }

        require(edit.type < 2 * types_per_setup, "invalid type number");
        Type& type = mode.types[edit.type / types_per_setup][edit.type % types_per_setup];
        if (type.lock == edit.value) return;
        const int previous = type.lock;
        type.lock = edit.value;
        try {
            if (schedules.empty()) mode.compile();
            else schedules[edit.mode] = PolicySchedule(mode);
        } catch (...) {
            type.lock = previous;
            throw;
        }
    }

    Strategy strategy(std::size_t m) const {
        if (schedules.empty()) return direct_strategy(modes[m], prior);
        return schedules[m].strategy(modes[m], prior);
    }

    DeviationGains exploitability(std::size_t m, const Strategy& strategy) const {
        return schedules[m].exploitability(modes[m], strategy, prior);
    }

    DeviationGains audit(std::size_t m, const Strategy& strategy) const {
        return scan_exploitability(modes[m], strategy, prior);
    }
};

void compare_gains(const DeviationGains& a, const DeviationGains& b) {
    require(a.first == b.first && a.second == b.second && a.denominator == b.denominator,
            "payoff summary and terminal scan disagree");
}

void self_check() {
    Mode fixture{};
    for (auto& setup : fixture.types) {
        for (Type& type : setup) {
            type.points[0] = {100, 0};
            type.points[1] = {0, 100};
            type.hinge = grid / 2;
        }
    }
    const PolicySchedule simple(fixture);
    auto check_case = [&](const Strategy& policy) {
        const int p = prior_grid / 2;
        const auto result = simple.exploitability(fixture, policy, p);
        compare_gains(result, scan_exploitability(fixture, policy, p));
        return result;
    };
    const auto first = check_case({0, grid, 0, 1});
    require(first.first == 100 * first.denominator && first.second == 0,
            "incorrect first-player deviation gain");
    const auto second = check_case({0, 0, 0, 1});
    require(second.first == 0 && second.second == 100 * second.denominator,
            "incorrect second-player deviation gain");
    const auto mixed = check_case({grid / 4, grid / 2, 1, 4});
    require(2 * mixed.first == 25 * mixed.denominator
            && 2 * mixed.second == 75 * mixed.denominator,
            "incorrect mixed-strategy deviation gains");

    auto modes = make_game(6, false);
    std::swap(modes[1].types[0], modes[1].types[1]);
    modes[2] = fixture;
    for (auto& setup : modes[3].types) {
        for (Type& type : setup) type.lock = 0;
    }
    modes[4] = fixture;
    for (auto& setup : modes[4].types) {
        for (Type& type : setup) type.lock = grid / 2;
    }
    modes[5].second_player_lock = grid / 3;
    modes[5].types[1][1].lock = grid / 3;

    std::mt19937 rng(71209);
    for (Mode& mode : modes) {
        mode.compile();
        const PolicySchedule schedule(mode);
        for (int prior = 0; prior <= prior_grid; ++prior) {
            const auto candidate = schedule.strategy(mode, prior);
            const auto direct = direct_strategy(mode, prior);
            require(candidate.second_probability == direct.second_probability
                    && candidate.first_cut == direct.first_cut
                    && candidate.tie_numerator == direct.tie_numerator
                    && candidate.tie_denominator == direct.tie_denominator,
                    "schedule and direct solve disagree");
        }
        for (int i = 0; i < 200; ++i) {
            const auto probability = [&]() { return static_cast<int>(rng() % (grid + 1)); };
            const int q = mode.second_player_lock == free_policy ? probability()
                : mode.second_player_lock;
            const int prior = static_cast<int>(rng() % (prior_grid + 1));
            const Strategy candidate{q, probability(), probability(), grid};
            compare_gains(schedule.exploitability(mode, candidate, prior),
                          scan_exploitability(mode, candidate, prior));
        }
        const Integer large_denominator = std::numeric_limits<Integer>::max();
        const int q = mode.second_player_lock == free_policy ? grid / 2 : mode.second_player_lock;
        const Strategy wide{q, grid / 2, large_denominator / 2, large_denominator};
        compare_gains(schedule.exploitability(mode, wide, prior_grid),
                      scan_exploitability(mode, wide, prior_grid));
    }
    std::cout << "Matched direct solves at every root probability in six modes.\n"
              << "Matched exact gains on 1,209 candidate strategies, including the known "
                 "50-point and 25-point cases.\n";
}

std::vector<Edit> workload(const std::string& scenario, std::size_t modes, std::size_t count) {
    if (scenario != "mixed") return make_edits(scenario, modes, count);
    const auto local = make_edits("local", modes, count);
    std::mt19937 rng(324);
    std::vector<Edit> edits;
    edits.reserve(5 * count);
    for (std::size_t i = 0; i < local.size(); i += 4) {
        edits.push_back(local[i]);
        edits.push_back(local[i + 1]);
        edits.push_back({EditKind::prior, 0, 0, static_cast<int>(rng() % (prior_grid + 1))});
        edits.push_back(local[i + 2]);
        edits.push_back(local[i + 3]);
    }
    return edits;
}

void emit_quantiles(const std::vector<double>& timing) {
    if (timing.empty()) std::cout << ",,";
    else std::cout << ',' << quantile(timing, 50) << ',' << quantile(timing, 95);
}

void benchmark(const std::string& scenario, bool scheduled, std::size_t count, std::size_t queries) {
    const auto edits = workload(scenario, count, queries);
    const std::size_t sample = std::min<std::size_t>(32, count);
    const auto started = Clock::now();
    GameSolver solver(count, scheduled, prior_grid / 2);
    const auto built = Clock::now();
    std::vector<Strategy> policies(count);
    std::vector<DeviationGains> fast(scheduled ? count : 0);
    std::vector<DeviationGains> scanned(count);
    std::vector<double> open_sample, open_all, prefix_check, terminal_check, verified;

    for (const Edit& edit : edits) {
        const auto before = Clock::now();
        solver.apply(edit);
        for (std::size_t m = 0; m < sample; ++m) policies[m] = solver.strategy(m);
        const auto some_opened = Clock::now();
        for (std::size_t m = sample; m < count; ++m) policies[m] = solver.strategy(m);
        const auto all_opened = Clock::now();
        if (scheduled) {
            for (std::size_t m = 0; m < count; ++m) fast[m] = solver.exploitability(m, policies[m]);
        }
        const auto prefix_done = Clock::now();
        for (std::size_t m = 0; m < count; ++m) scanned[m] = solver.audit(m, policies[m]);
        const auto scan_done = Clock::now();

        for (std::size_t m = 0; m < count; ++m) {
            require(scanned[m].first == 0 && scanned[m].second == 0,
                    "the produced strategy is exploitable");
            if (scheduled) compare_gains(fast[m], scanned[m]);
        }
        open_sample.push_back(milliseconds(some_opened - before));
        open_all.push_back(milliseconds(all_opened - before));
        if (scheduled) prefix_check.push_back(milliseconds(prefix_done - all_opened));
        terminal_check.push_back(milliseconds(scan_done - prefix_done));
        verified.push_back(milliseconds(scheduled ? prefix_done - before : scan_done - before));
    }
    std::cout << scenario << ',' << (scheduled ? "schedule" : "direct")
              << ',' << count << ',' << edits.size() << ',' << milliseconds(built - started);
    emit_quantiles(open_sample);
    emit_quantiles(open_all);
    emit_quantiles(prefix_check);
    emit_quantiles(terminal_check);
    emit_quantiles(verified);
    std::cout << ',' << quantile(verified, 100) << '\n';
}

int integer(const char* text, int low, int high) {
    std::size_t parsed = 0;
    const int number = std::stoi(text, &parsed);
    require(text[parsed] == '\0' && number >= low && number <= high, "integer out of range");
    return number;
}

void solve(int argc, char** argv) {
    const int mode_count = argc > 2 ? integer(argv[2], 1, 65536) : 4096;
    const int prior = argc > 3 ? integer(argv[3], 0, prior_grid) : prior_grid / 2;
    const int shown = argc > 4 ? integer(argv[4], 0, mode_count - 1) : 0;
    GameSolver solver(mode_count, true, prior);
    for (int i = 5; i < argc;) {
        const std::string flag = argv[i++];
        const bool first = flag == "--lock-first";
        require(first || flag == "--lock-second", "unknown lock flag");
        require(argc - i >= (first ? 3 : 2), "incomplete lock parameters");
        const auto m = static_cast<std::size_t>(integer(argv[i++], 0, mode_count - 1));
        const auto type = first ? static_cast<std::size_t>(
            integer(argv[i++], 0, 2 * types_per_setup - 1)) : 0;
        const int probability = integer(argv[i++], free_policy, grid);
        solver.apply({first ? EditKind::first_player : EditKind::second_player, m, type, probability});
    }
    long double exploitability = 0;
    for (int m = 0; m < mode_count; ++m) {
        exploitability += solver.exploitability(m, solver.strategy(m)).mean();
    }
    const Strategy strategy = solver.strategy(shown);
    std::cout << "Mean exploitability " << exploitability / mode_count << " points across "
              << mode_count << " modes\n"
              << "Mode " << shown << " second label probability "
              << strategy.second_probability << '/' << grid << '\n'
              << "First player uses label 1 for free types below crossing "
              << strategy.first_cut << '/' << grid << ", label 0 above it, and probability "
              << strategy.tie_numerator << '/' << strategy.tie_denominator << " at a tie.\n";
}

void usage() {
    std::cout << "signal_switch_schedule solve [modes] [root_ticks] [show_mode] [locks...]\n"
              << "  --lock-first MODE TYPE TICKS   --lock-second MODE TICKS\n"
              << "  Root ticks use 65536. Lock ticks use 1024. Use -1 to unlock.\n"
              << "signal_switch_schedule check\n"
              << "signal_switch_schedule bench [modes] [edits] [schedule-first]\n";
}
}  // namespace

int main(int argc, char** argv) {
    try {
        const std::string command = argc > 1 ? argv[1] : "solve";
        std::cout << std::fixed << std::setprecision(6);
        if (command == "solve") solve(argc, argv);
        else if (command == "check") self_check();
        else if (command == "bench") {
            const int modes = argc > 2 ? integer(argv[2], 1, 65536) : 4096;
            const int edits = argc > 3 ? integer(argv[3], 1, 10000) : 64;
            const bool schedule_first = argc > 4 && std::string(argv[4]) == "schedule-first";
            require(argc <= 5 && (argc < 5 || schedule_first), "unknown benchmark argument");
            std::cout << "scenario,method,modes,edits,build_ms,open32_p50_ms,open32_p95_ms,"
                         "openall_p50_ms,openall_p95_ms,prefix_p50_ms,prefix_p95_ms,"
                         "scan_p50_ms,scan_p95_ms,verified_p50_ms,verified_p95_ms,verified_max_ms\n";
            for (const std::string scenario : {"near", "wide", "local", "mixed"}) {
                benchmark(scenario, schedule_first, modes, edits);
                benchmark(scenario, !schedule_first, modes, edits);
            }
        } else {
            usage();
            return command == "--help" ? EXIT_SUCCESS : EXIT_FAILURE;
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}
