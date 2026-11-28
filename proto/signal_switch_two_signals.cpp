#include "signal_switch_two_signals_schedule.hpp"

#include <cstdlib>
#include <iomanip>
#include <iostream>
#include <tuple>

namespace {
using namespace signal_switch::two_signals;
using signal_switch::free_policy;
using signal_switch::require;
using signal_switch::WideInteger;
using signal_switch::Clock;
using signal_switch::milliseconds;

void check_zero(const Mode& mode, const Vertex& best, int prior) {
    const auto gains = full_check(mode, recover(mode, best.point, prior), prior);
    require(gains.first == 0 && gains.second == 0, "exact best-response check failed");
}

void compare_vertices(std::vector<Vertex> a, std::vector<Vertex> b) {
    const auto key = [](const Vertex& v) {
        return std::tie(v.point.x, v.point.y, v.point.denominator, v.setup_values);
    };
    const auto less = [&](const Vertex& left, const Vertex& right) { return key(left) < key(right); };
    std::sort(a.begin(), a.end(), less);
    std::sort(b.begin(), b.end(), less);
    require(a.size() == b.size(), "arrangement vertex counts differ");
    require(std::equal(a.begin(), a.end(), b.begin(),
                      [&](const Vertex& left, const Vertex& right) { return key(left) == key(right); }),
            "sweep and reference disagree on a vertex");
}

void self_check() {
    const Type x{{{{0, 10, 0}, {10, -10, 0}}}};
    const Type y{{{{0, 0, 10}, {10, 0, -10}}}};
    const Mode fixture{{x, y, x, y}};
    validate(fixture);
    const auto vertices = reference_vertices(fixture);
    const auto& best = reference_optimum(vertices, prior_ticks / 2);
    require(2 * best.point.x == best.point.denominator && 2 * best.point.y == best.point.denominator,
            "expected both signals to mix evenly");
    check_zero(fixture, best, prior_ticks / 2);

    const auto low = full_check(fixture, {{0, 0, 1}, {0, 0, 0, 0}, 1}, prior_ticks / 2);
    const auto high = full_check(fixture, {{0, 0, 1}, {1, 1, 1, 1}, 1}, prior_ticks / 2);
    require(low.first == 10 * low.denominator && low.second == 0
            && high.first == 0 && high.second == 10 * high.denominator,
            "known nonzero deviation gain failed");

    std::mt19937 rng(2619);
    const auto lock = [&rng]() { return static_cast<int>(rng() % (lock_ticks + 1)); };
    std::size_t checked = 1;
    std::size_t checked_ticks = 0;
    for (int trial = 0; trial < 72; ++trial) {
        Mode mode = make_mode(2 + trial % 12, rng);
        if (trial % 6 == 0) mode = fixture;
        if (trial % 6 == 1) mode = Mode{{x, x, y, y, x, x, y, y}};
        if (trial % 6 == 2) mode = Mode{{Type{}, Type{}}};
        if (trial % 3 == 1) mode.second_locks[0] = lock();
        if (trial % 3 == 2) mode.second_locks = {lock(), lock()};
        for (std::size_t i = 0; i < mode.types.size(); ++i) {
            if ((i + trial) % 5 == 0) mode.types[i].lock = lock();
        }
        validate(mode);
        const auto scores = reference_vertices(mode);
        auto swept = swept_vertices(mode);
        compare_vertices(scores, swept);
        const PriorSchedule schedule(std::move(swept));
        const PriorSchedule pruned(swept_vertices(mode, SweepCandidates::between_minima));
        for (int prior = 0; prior <= prior_ticks; ++prior) {
            const auto& expected = reference_optimum(scores, prior);
            require(compare(schedule.strategy(prior), expected, prior) == 0,
                    "full schedule differs from exact reference");
            require(compare(pruned.strategy(prior), expected, prior) == 0,
                    "pruned schedule differs from exact reference");
            ++checked_ticks;
        }
        for (const int prior : {0, 1, 441, 917, 2048, 2411, 4095, 4096}) {
            check_zero(mode, reference_optimum(scores, prior), prior);
            check_zero(mode, schedule.strategy(prior), prior);
            check_zero(mode, pruned.strategy(prior), prior);
            checked += 3;
        }
    }
    std::cout << "Matched reference values at " << checked_ticks << " prior ticks.\n"
              << "Verified " << checked << " exact equilibria and two known nonzero gains.\n";
}

int parse(const char* input, int low, int high) {
    std::size_t consumed = 0;
    const int n = std::stoi(input, &consumed);
    require(input[consumed] == '\0' && n >= low && n <= high, "argument out of range");
    return n;
}

void solve_example(int argc, char** argv) {
    require(argc <= 6, "usage: signal_switch_two_signals solve [types] [prior] [lock-x] [lock-y]");
    const int types = argc > 2 ? parse(argv[2], 1, max_types) : 32;
    const int prior = argc > 3 ? parse(argv[3], 0, prior_ticks) : prior_ticks / 2;
    std::mt19937 rng(9516);
    Mode mode = make_mode(types, rng);
    if (argc > 4) mode.second_locks[0] = parse(argv[4], free_policy, lock_ticks);
    if (argc > 5) mode.second_locks[1] = parse(argv[5], free_policy, lock_ticks);
    const PriorSchedule schedule(swept_vertices(mode, SweepCandidates::between_minima));
    const auto& optimum = schedule.strategy(prior);
    check_zero(mode, optimum, prior);
    const auto q = optimum.point;
    const long double value = static_cast<long double>(at_prior(optimum, prior))
        / (static_cast<WideInteger>(q.denominator) * lock_ticks * prior_ticks * types);
    std::cout << "Prepared " << schedule.size() << " strategy intervals\n"
              << "Second-player label probabilities " << q.x << '/' << q.denominator
              << " and " << q.y << '/' << q.denominator << '\n'
              << "Value to the first player " << value << " fictional points\n"
              << "Exact mean exploitability 0 points\n";
}

double microseconds(Clock::duration duration) { return 1000 * milliseconds(duration); }

struct TimedSchedule {
    PriorSchedule schedule;
    std::size_t candidates;
    double sweep_time;
    double envelope_time;
};

TimedSchedule prepare(const Mode& mode, SweepCandidates selection) {
    const auto start = Clock::now();
    auto vertices = swept_vertices(mode, selection);
    const auto swept = Clock::now();
    const auto candidates = vertices.size();
    PriorSchedule schedule(std::move(vertices));
    return {std::move(schedule), candidates, microseconds(swept - start),
            microseconds(Clock::now() - swept)};
}

void benchmark(int trials, int queries, bool schedule_first) {
    std::cout << "scenario,types_per_setup,trial,candidates,intervals,reference_build_us,sweep_us,"
                 "envelope_us,reference_lookup_us,schedule_lookup_us,recover_and_audit_us,"
                 "pruned_candidates,pruned_intervals,pruned_sweep_us,pruned_envelope_us,"
                 "pruned_lookup_us,pruned_recover_and_audit_us\n";
    for (const std::string scenario : {"free", "one-lock"}) {
        for (const int types : {8, 16, 32, 64, 128}) {
            std::mt19937 rng(71 + types);
            for (int trial = 0; trial < trials; ++trial) {
                Mode mode = make_mode(types, rng);
                if (scenario == "one-lock") {
                    mode.second_locks[trial % 2] = 1 + rng() % (lock_ticks - 1);
                    for (std::size_t row = 0; row < mode.types.size(); ++row) {
                        if ((row + trial) % 7 == 0) mode.types[row].lock = rng() % (lock_ticks + 1);
                    }
                }

                std::vector<Vertex> reference;
                std::optional<TimedSchedule> full;
                std::optional<TimedSchedule> pruned;
                double reference_time = 0;
                const auto prepare_reference = [&]() {
                    const auto start = Clock::now();
                    reference = reference_vertices(mode);
                    reference_time = microseconds(Clock::now() - start);
                };
                if (schedule_first) {
                    pruned = prepare(mode, SweepCandidates::between_minima);
                    full = prepare(mode, SweepCandidates::all);
                    prepare_reference();
                } else {
                    prepare_reference();
                    full = prepare(mode, SweepCandidates::all);
                    pruned = prepare(mode, SweepCandidates::between_minima);
                }
                require(full->candidates == reference.size(), "benchmark vertex counts disagree");

                std::vector<int> priors(queries);
                for (int& prior : priors) prior = rng() % (prior_ticks + 1);
                priors.front() = 0;
                priors.back() = prior_ticks;
                std::vector<const Vertex*> scanned(queries);
                std::vector<const Vertex*> selected(queries);
                std::vector<const Vertex*> selected_pruned(queries);
                const auto begin = Clock::now();
                for (int i = 0; i < queries; ++i) scanned[i] = &reference_optimum(reference, priors[i]);
                const auto scan_done = Clock::now();
                for (int i = 0; i < queries; ++i) selected[i] = &full->schedule.strategy(priors[i]);
                const auto lookup_done = Clock::now();
                for (int i = 0; i < queries; ++i) check_zero(mode, *selected[i], priors[i]);
                const auto audit_done = Clock::now();
                for (int i = 0; i < queries; ++i) selected_pruned[i] = &pruned->schedule.strategy(priors[i]);
                const auto pruned_lookup_done = Clock::now();
                for (int i = 0; i < queries; ++i) check_zero(mode, *selected_pruned[i], priors[i]);
                const auto pruned_audit_done = Clock::now();
                for (int i = 0; i < queries; ++i) {
                    require(compare(*selected[i], *scanned[i], priors[i]) == 0,
                            "full schedule benchmark values disagree");
                    require(compare(*selected_pruned[i], *scanned[i], priors[i]) == 0,
                            "pruned schedule benchmark values disagree");
                }
                std::cout << scenario << ',' << types << ',' << trial << ',' << full->candidates << ','
                          << full->schedule.size() << ',' << reference_time << ',' << full->sweep_time << ','
                          << full->envelope_time << ',' << microseconds(scan_done - begin) / queries << ','
                          << microseconds(lookup_done - scan_done) / queries << ','
                          << microseconds(audit_done - lookup_done) / queries << ','
                          << pruned->candidates << ',' << pruned->schedule.size() << ',' << pruned->sweep_time << ','
                          << pruned->envelope_time << ',' << microseconds(pruned_lookup_done - audit_done) / queries << ','
                          << microseconds(pruned_audit_done - pruned_lookup_done) / queries << '\n';
            }
        }
    }
}
}  // namespace

int main(int argc, char** argv) {
    try {
        const std::string command = argc > 1 ? argv[1] : "solve";
        std::cout << std::fixed << std::setprecision(6);
        if (command == "check") {
            self_check();
        } else if (command == "solve") {
            solve_example(argc, argv);
        } else if (command == "bench") {
            const int trials = argc > 2 ? parse(argv[2], 1, 100) : 12;
            const int queries = argc > 3 ? parse(argv[3], 2, 4097) : 128;
            const bool schedule_first = argc > 4 && std::string(argv[4]) == "schedule-first";
            require(argc <= 5 && (argc < 5 || schedule_first), "unknown benchmark argument");
            benchmark(trials, queries, schedule_first);
        } else {
            std::cerr << "Use check, solve [types] [prior] [lock-x] [lock-y], "
                         "or bench [trials] [queries] [schedule-first].\n";
            return EXIT_FAILURE;
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}
