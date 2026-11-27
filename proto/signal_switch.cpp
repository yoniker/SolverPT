#include "signal_switch_game.hpp"

#include <cstdlib>
#include <iomanip>
#include <iostream>

namespace {
using namespace signal_switch;

std::pair<int, int> validity_interval(const Mode& mode, Plan plan, int p) {
    if (mode.second_player_lock != free_policy) return {0, prior_grid};
    int low = 0;
    int high = prior_grid;
    auto intersect = [&](const Slopes& slope, Integer sign) {
        // Retain exactly the grid points where intercept + rate * p >= 0.
        const Integer intercept = sign * prior_grid * slope[0];
        const Integer rate = sign * (slope[1] - slope[0]);
        require(intercept + rate * p >= 0, "anchor must satisfy the condition");
        if (rate > 0 && intercept < 0) {
            low = std::max(low, static_cast<int>((-intercept + rate - 1) / rate));
        }
        if (rate < 0 && intercept < -rate * high) {
            high = static_cast<int>(intercept / -rate);
        }
    };
    const Step& step = mode.steps[plan.step];
    if (plan.position > 0) intersect(step.left, -1);
    if (plan.position < grid) intersect(step.right, 1);
    return {low, high};
}

class EndpointIndex {
    using Entry = std::pair<int, std::size_t>;
    std::vector<Entry> heap;
    std::vector<std::size_t> positions;

    void swap_entries(std::size_t a, std::size_t b) {
        std::swap(heap[a], heap[b]);
        positions[heap[a].second] = a;
        positions[heap[b].second] = b;
    }

    void sift_down(std::size_t idx) {
        while (2 * idx + 1 < heap.size()) {
            std::size_t child = 2 * idx + 1;
            if (child + 1 < heap.size() && heap[child + 1] < heap[child]) ++child;
            if (heap[idx] <= heap[child]) return;
            swap_entries(idx, child);
            idx = child;
        }
    }

public:
    void build(const std::vector<int>& keys) {
        heap.resize(keys.size());
        positions.resize(keys.size());
        for (std::size_t i = 0; i < keys.size(); ++i) {
            heap[i] = {keys[i], i};
            positions[i] = i;
        }
        for (std::size_t i = keys.size() / 2; i > 0; --i) sift_down(i - 1);
    }

    void update(std::size_t mode, int key) {
        std::size_t idx = positions[mode];
        const int previous = heap[idx].first;
        heap[idx].first = key;
        if (key > previous) sift_down(idx);
        if (key >= previous) return;
        while (idx > 0) {
            const std::size_t parent = (idx - 1) / 2;
            if (heap[parent] <= heap[idx]) return;
            swap_entries(idx, parent);
            idx = parent;
        }
    }

    Entry minimum() const { return heap.front(); }
};

class Solver {
    const std::vector<Mode>& modes;
    const bool indexed;
    EndpointIndex lower;
    EndpointIndex upper;
    std::vector<int> lower_keys;
    std::vector<int> upper_keys;

    void rebuild() {
        for (std::size_t m = 0; m < modes.size(); ++m) {
            plans[m] = find_plan(modes[m], prior);
            if (indexed) {
                const auto [lo, hi] = validity_interval(modes[m], plans[m], prior);
                lower_keys[m] = -lo;
                upper_keys[m] = hi;
            }
        }
        if (indexed) {
            lower.build(lower_keys);
            upper.build(upper_keys);
        }
    }

    void update_mode(std::size_t m) {
        plans[m] = find_plan(modes[m], prior);
        if (indexed) {
            const auto [lo, hi] = validity_interval(modes[m], plans[m], prior);
            lower.update(m, -lo);
            upper.update(m, hi);
        }
    }

public:
    int prior;
    std::vector<Plan> plans;

    Solver(const std::vector<Mode>& game, bool use_index, int initial_prior)
        : modes(game), indexed(use_index),
          lower_keys(indexed ? modes.size() : 0),
          upper_keys(indexed ? modes.size() : 0),
          prior(initial_prior), plans(modes.size()) { rebuild(); }

    std::size_t edit_prior(int p) {
        if (p == prior) return 0;
        prior = p;
        if (!indexed) {
            rebuild();
            return modes.size();
        }
        std::size_t refreshed = 0;
        const std::size_t cap = std::max<std::size_t>(1, modes.size() / 16);
        while (true) {
            const auto [hi, upper_mode] = upper.minimum();
            const auto [minus_lo, lower_mode] = lower.minimum();
            if (p <= hi && p >= -minus_lo) return refreshed;
            if (refreshed >= cap) {
                rebuild();
                return refreshed + modes.size();
            }
            update_mode(p > hi ? upper_mode : lower_mode);
            ++refreshed;
        }
    }

    std::size_t edit_mode(std::size_t m) {
        update_mode(m);
        return 1;
    }
};

// Independent full-tree check. Read terminal points directly and compare all
// feasible pure deviations with exact integer arithmetic. The only compiled
// data read here is part of the returned policy's tie-mix representation.
void verify(const std::vector<Mode>& game, const Solver& solver) {
    for (std::size_t m = 0; m < game.size(); ++m) {
        const Mode& mode = game[m];
        const Plan plan = solver.plans[m];
        const auto [mix_numerator, mix_denominator] = tie_policy(mode, plan, solver.prior);
        require(plan.position >= 0 && plan.position <= grid, "invalid second policy");
        require(mix_denominator > 0 && mix_numerator >= 0 && mix_numerator <= mix_denominator,
                "invalid tie policy");
        Integer fixed_slope = 0;
        Integer tie_slope = 0;
        for (std::size_t z = 0; z < 2; ++z) {
            const Integer weight = z == 0 ? prior_grid - solver.prior : solver.prior;
            for (const Type& type : mode.types[z]) {
                const auto& a = type.points[0];
                const auto& b = type.points[1];
                const int a_value = (grid - plan.position) * a[0] + plan.position * a[1];
                const int b_value = (grid - plan.position) * b[0] + plan.position * b[1];
                const Integer a_slope = a[1] - a[0];
                const Integer b_slope = b[1] - b[0];
                if (type.lock != free_policy) {
                    fixed_slope += weight * ((grid - type.lock) * a_slope + type.lock * b_slope);
                    continue;
                }
                // Decode the returned policy with its hinge comparison, but
                // determine whether a deviation gains points from raw values.
                const bool play_a = plan.position <= type.hinge;
                const bool play_b = plan.position >= type.hinge;
                if (weight > 0) {
                    const bool a_used = play_a && (!play_b || mix_numerator < mix_denominator);
                    const bool b_used = play_b && (!play_a || mix_numerator > 0);
                    require(!a_used || a_value >= b_value, "profitable first-player deviation");
                    require(!b_used || b_value >= a_value, "profitable first-player deviation");
                }
                fixed_slope += weight * grid * (play_a ? a_slope : b_slope);
                if (play_a && play_b) tie_slope += weight * grid * (b_slope - a_slope);
            }
        }
        if (mode.second_player_lock != free_policy) {
            require(plan.position == mode.second_player_lock, "violated second-player lock");
            continue;
        }
        const WideInteger slope = static_cast<WideInteger>(fixed_slope) * mix_denominator
            + static_cast<WideInteger>(tie_slope) * mix_numerator;
        require(plan.position == 0 || slope <= 0, "profitable deviation to second action 0");
        require(plan.position == grid || slope >= 0, "profitable deviation to second action 1");
    }
}

void print_times(const std::vector<double>& values) {
    std::cout << ',' << quantile(values, 50) << ',' << quantile(values, 95)
              << ',' << quantile(values, 100);
}

void benchmark(const std::string& scenario, bool indexed, std::size_t mode_count,
               std::size_t edits_count) {
    const auto edits = make_edits(scenario, mode_count, edits_count);
    const auto start = Clock::now();
    auto game = make_game(mode_count);
    const auto compiled = Clock::now();
    Solver solver(game, indexed, prior_grid / 2);
    const auto solved = Clock::now();
    verify(game, solver);
    const auto checked = Clock::now();
    std::vector<double> edit_times;
    std::vector<double> total_times;
    edit_times.reserve(edits.size());
    total_times.reserve(edits.size());
    std::size_t mode_solves = 0;
    for (const Edit& edit : edits) {
        const auto before = Clock::now();
        if (edit.kind == EditKind::prior) {
            mode_solves += solver.edit_prior(edit.value);
        } else {
            Mode& mode = game[edit.mode];
            if (edit.kind == EditKind::first_player) {
                mode.types[edit.type / types_per_setup][edit.type % types_per_setup].lock = edit.value;
                mode.compile();
            } else {
                mode.second_player_lock = edit.value;
            }
            mode_solves += solver.edit_mode(edit.mode);
        }
        const auto updated = Clock::now();
        verify(game, solver);
        const auto verified = Clock::now();
        edit_times.push_back(milliseconds(updated - before));
        total_times.push_back(milliseconds(verified - before));
    }
    std::cout << scenario << ',' << (indexed ? "index" : "direct")
              << ',' << edits.size() << ',' << mode_solves
              << ',' << milliseconds(compiled - start) << ',' << milliseconds(solved - compiled)
              << ',' << milliseconds(checked - start);
    print_times(edit_times);
    print_times(total_times);
    std::cout << '\n';
}
}  // namespace

int main(int argc, char** argv) {
    try {
        const auto modes = argc > 1 ? std::stoull(argv[1]) : 4096;
        const auto edits = argc > 2 ? std::stoull(argv[2]) : 64;
        require(modes >= 1 && modes <= 65536 && edits >= 1 && edits <= 10000,
                "usage: signal_switch [modes 1..65536] [edits 1..10000]");
        const bool index_first = argc > 3 && std::string(argv[3]) == "index-first";
        std::cout << std::fixed << std::setprecision(6);
        std::cout << "scenario,method,edits,mode_solves,compile_ms,cold_solve_ms,"
                     "cold_verified_ms,edit_p50_ms,edit_p95_ms,edit_max_ms,"
                     "verified_p50_ms,verified_p95_ms,verified_max_ms\n";
        for (const std::string scenario : {"small", "near", "wide", "local"}) {
            benchmark(scenario, index_first, modes, edits);
            benchmark(scenario, !index_first, modes, edits);
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return EXIT_FAILURE;
    }
}
