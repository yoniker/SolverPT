#pragma once

#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <random>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace signal_switch {
constexpr int grid = 1024;
constexpr int prior_grid = 65536;
constexpr int free_policy = -1;
constexpr std::size_t types_per_setup = 64;
using Integer = std::int64_t;
using WideInteger = __int128_t;
using Slopes = std::array<Integer, 2>;
using Clock = std::chrono::steady_clock;

inline void require(bool valid, const char* reason) {
    if (!valid) throw std::logic_error(reason);
}

struct Type {
    std::array<std::array<int, 2>, 2> points;
    int hinge;
    int lock = free_policy;
};

struct Step {
    int position;
    Slopes left;
    Slopes right;
};

struct Mode {
    std::array<std::array<Type, types_per_setup>, 2> types;
    std::vector<Step> steps;
    int second_player_lock = free_policy;

    void compile() {
        std::array<std::pair<int, Slopes>, 2 * types_per_setup> jumps;
        std::size_t jump_count = 0;
        Slopes slopes{};
        for (std::size_t setup = 0; setup < 2; ++setup) {
            for (const Type& type : types[setup]) {
                const Integer first = type.points[0][1] - type.points[0][0];
                const Integer second = type.points[1][1] - type.points[1][0];
                if (type.lock != free_policy) {
                    slopes[setup] += (grid - type.lock) * first + type.lock * second;
                    continue;
                }
                slopes[setup] += grid * first;
                Slopes jump{};
                jump[setup] = grid * (second - first);
                jumps[jump_count++] = {type.hinge, jump};
            }
        }
        std::sort(jumps.begin(), jumps.begin() + jump_count,
                  [](const auto& a, const auto& b) { return a.first < b.first; });
        steps.reserve(jump_count + 2);
        steps.clear();
        steps.push_back({0, slopes, slopes});
        for (std::size_t idx = 0; idx < jump_count; ++idx) {
            const auto& [position, jump] = jumps[idx];
            if (steps.back().position != position) {
                steps.push_back({position, slopes, slopes});
            }
            slopes[0] += jump[0];
            slopes[1] += jump[1];
            steps.back().right = slopes;
        }
        steps.push_back({grid, slopes, slopes});
    }
};

inline std::vector<Mode> make_game(std::size_t count, bool prepare_slopes = true) {
    std::mt19937 rng(398321);
    std::vector<Mode> modes(count);
    for (Mode& mode : modes) {
        for (std::size_t setup = 0; setup < 2; ++setup) {
            for (Type& type : mode.types[setup]) {
                const int hinge = grid / 8 + static_cast<int>(setup) * grid / 4
                    + static_cast<int>(rng() % (grid / 2));
                const int offset = static_cast<int>(rng() % (2 * grid + 1)) - grid;
                const int down = 1 + static_cast<int>(rng() % 7);
                const int up = 1 + static_cast<int>(rng() % 7);
                const int intercept = offset - (up + down) * hinge;
                type.points[0] = {offset, offset - down * grid};
                type.points[1] = {intercept, intercept + up * grid};
                type.hinge = hinge;
            }
        }
        if (prepare_slopes) mode.compile();
    }
    return modes;
}

inline Integer at_prior(const Slopes& values, int p) {
    return (prior_grid - p) * values[0] + p * values[1];
}

struct Plan {
    int position;
    std::size_t step;
};

inline Plan find_plan(const Mode& mode, int p) {
    if (mode.second_player_lock != free_policy) return {mode.second_player_lock, 0};
    auto step = std::partition_point(mode.steps.begin(), mode.steps.end() - 1,
        [p](const Step& s) { return at_prior(s.right, p) < 0; });
    return {step->position, static_cast<std::size_t>(step - mode.steps.begin())};
}

inline std::pair<Integer, Integer> tie_policy(const Mode& mode, Plan plan, int p) {
    if (mode.second_player_lock != free_policy || plan.position == 0
        || plan.position == grid) return {0, 1};
    const Step& step = mode.steps[plan.step];
    const Integer left = at_prior(step.left, p);
    const Integer right = at_prior(step.right, p);
    if (left == right) return {0, 1};
    return {-left, right - left};
}

enum class EditKind { prior, first_player, second_player };
struct Edit {
    EditKind kind;
    std::size_t mode;
    std::size_t type;
    int value;
};

inline std::vector<Edit> make_edits(const std::string& scenario, std::size_t mode_count,
                             std::size_t count) {
    std::mt19937 rng(2184);
    std::vector<Edit> edits;
    for (std::size_t i = 0; i < count; ++i) {
        if (scenario == "small" || scenario == "near") {
            const int radius = scenario == "small" ? 8 : 128;
            const int movement = static_cast<int>(rng() % (2 * radius + 1)) - radius;
            edits.push_back({EditKind::prior, 0, 0, prior_grid / 2 + movement});
        } else if (scenario == "wide") {
            const int p = i % 2 == 0 ? 0 : prior_grid;
            edits.push_back({EditKind::prior, 0, 0, p});
        } else {
            const std::size_t m = rng() % mode_count;
            const std::size_t type = rng() % (2 * types_per_setup);
            const int mix = static_cast<int>(rng() % (grid + 1));
            edits.push_back({EditKind::first_player, m, type, mix});
            edits.push_back({EditKind::second_player, m, 0, mix});
            edits.push_back({EditKind::first_player, m, type, free_policy});
            edits.push_back({EditKind::second_player, m, 0, free_policy});
        }
    }
    return edits;
}

inline double milliseconds(Clock::duration duration) {
    return std::chrono::duration<double, std::milli>(duration).count();
}

inline double quantile(std::vector<double> values, int fraction) {
    std::sort(values.begin(), values.end());
    const std::size_t rank = (values.size() * fraction + 99) / 100;
    return values[rank - 1];
}

}  // namespace signal_switch
