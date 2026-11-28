#include "signal_switch_two_signals.hpp"

#include <cstdlib>
#include <iomanip>
#include <iostream>

namespace {
using namespace signal_switch::two_signals;
using signal_switch::free_policy;
using signal_switch::require;
using signal_switch::WideInteger;

void check_zero(const Mode& mode, const Vertex& best, int prior) {
    const auto gains = full_check(mode, recover(mode, best.point, prior), prior);
    require(gains.first == 0 && gains.second == 0, "exact best-response check failed");
}

std::size_t reference_check() {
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
        for (const int prior : {0, 1, 441, 917, 2048, 2411, 4095, 4096}) {
            check_zero(mode, reference_optimum(scores, prior), prior);
            ++checked;
        }
    }
    return checked;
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
    const auto scores = reference_vertices(mode);
    const auto& optimum = reference_optimum(scores, prior);
    check_zero(mode, optimum, prior);
    const auto q = optimum.point;
    const long double value = static_cast<long double>(at_prior(optimum, prior))
        / (static_cast<WideInteger>(q.denominator) * lock_ticks * prior_ticks * types);
    std::cout << "Second-player label probabilities " << q.x << '/' << q.denominator
              << " and " << q.y << '/' << q.denominator << '\n'
              << "Value to the first player " << value << " fictional points\n"
              << "Exact mean exploitability 0 points\n";
}
}  // namespace

int main(int argc, char** argv) {
    try {
        const std::string command = argc > 1 ? argv[1] : "solve";
        std::cout << std::fixed << std::setprecision(6);
        if (command == "check") {
            std::cout << "Verified " << reference_check()
                      << " exact equilibria and two known nonzero gains.\n";
        } else if (command == "solve") {
            solve_example(argc, argv);
        } else {
            std::cerr << "Use check or solve [types] [prior] [lock-x] [lock-y].\n";
            return EXIT_FAILURE;
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return EXIT_FAILURE;
    }
    return EXIT_SUCCESS;
}
