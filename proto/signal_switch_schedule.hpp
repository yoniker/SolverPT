#pragma once

#include "signal_switch_game.hpp"

namespace signal_switch {
struct Strategy {
    int second_probability;
    int first_cut;
    Integer tie_numerator;
    Integer tie_denominator;
};

struct DeviationGains {
    WideInteger first;
    WideInteger second;
    WideInteger denominator;

    long double mean() const {
        if (first == 0 && second == 0) return 0;
        return static_cast<long double>(first + second) / denominator / 2;
    }
};

namespace detail {
using PayoffSums = std::array<Slopes, 2>;  // [second player's label][setup]
using Endpoints = std::array<Integer, 2>;
using WideEndpoints = std::array<WideInteger, 2>;

inline Endpoints weighted(const PayoffSums& sums, int prior) {
    return {at_prior(sums[0], prior), at_prior(sums[1], prior)};
}

inline Integer weighted_slope(const PayoffSums& sums, int prior) {
    return at_prior({sums[1][0] - sums[0][0], sums[1][1] - sums[0][1]}, prior);
}

template <typename Number>
Number interpolate(const std::array<Number, 2>& scores, int probability) {
    return (grid - probability) * scores[0] + probability * scores[1];
}

inline void validate(const Mode& mode, const Strategy& strategy) {
    require(strategy.first_cut >= 0 && strategy.first_cut <= grid
            && strategy.second_probability >= 0 && strategy.second_probability <= grid,
            "strategy probability or cutoff is outside the grid");
    require(strategy.tie_denominator > 0 && strategy.tie_numerator >= 0
            && strategy.tie_numerator <= strategy.tie_denominator, "invalid tie probability");
    require(mode.second_player_lock == free_policy
            || strategy.second_probability == mode.second_player_lock,
            "second player strategy violates a lock");
}

inline WideInteger gain_denominator(const Strategy& strategy) {
    return static_cast<WideInteger>(strategy.tie_denominator)
        * grid * grid * prior_grid * types_per_setup;
}

inline DeviationGains gains(const Mode& mode, const Strategy& strategy,
                            const Endpoints& base, const Endpoints& tie, Integer best_first) {
    const WideInteger denominator = strategy.tie_denominator;
    const WideEndpoints actual = {
        base[0] * denominator + static_cast<WideInteger>(tie[0]) * strategy.tie_numerator,
        base[1] * denominator + static_cast<WideInteger>(tie[1]) * strategy.tie_numerator
    };
    const WideInteger shown = interpolate(actual, strategy.second_probability);
    const WideInteger first = best_first * denominator - shown;
    const WideInteger second = mode.second_player_lock == free_policy
        ? shown - grid * std::min(actual[0], actual[1]) : 0;
    require(first >= 0 && second >= 0, "negative deviation gain");
    return {first, second, gain_denominator(strategy)};
}
}  // namespace detail

inline Strategy direct_strategy(const Mode& mode, int prior) {
    const Plan plan = find_plan(mode, prior);
    const auto [numerator, denominator] = tie_policy(mode, plan, prior);
    return {plan.position, plan.position, numerator, denominator};
}

class PolicySchedule {
    struct Prefix {
        detail::PayoffSums scores;
        int position;
    };
    struct Range {
        int start;
        std::uint8_t prefix;
    };

    static constexpr int prior_bucket_width = 256;
    static constexpr int prior_bucket_count = prior_grid / prior_bucket_width + 1;
    static_assert(2 * types_per_setup + 2 <= 256);
    static_assert(prior_grid % prior_bucket_width == 0);
    std::vector<Prefix> prefixes;
    std::vector<Range> ranges;
    std::array<std::uint8_t, grid + 1> prefix_lookup;
    std::array<std::uint8_t, prior_bucket_count> range_lookup;

    Integer slope(std::size_t i, std::size_t setup) const {
        const auto& scores = prefixes[i].scores;
        return scores[1][setup] - scores[0][setup];
    }

    std::size_t endpoint_minimum(std::size_t setup) const {
        const auto it = std::partition_point(prefixes.begin(), prefixes.end() - 1,
            [setup](const Prefix& p) { return p.scores[1][setup] < p.scores[0][setup]; });
        return static_cast<std::size_t>(it - prefixes.begin());
    }

    void add_range(int start, std::size_t prefix) {
        require(start >= ranges.back().start && start <= prior_grid,
                "invalid order of prior breakpoints");
        const auto i = static_cast<std::uint8_t>(prefix);
        if (start == ranges.back().start) ranges.back().prefix = i;
        else ranges.push_back({start, i});
    }

    void build_ranges() {
        const auto first = endpoint_minimum(0);
        const auto last = endpoint_minimum(1);
        ranges.clear();
        ranges.reserve((first < last ? last - first : first - last) + 1);
        ranges.push_back({0, static_cast<std::uint8_t>(first)});
        if (first < last) {
            for (auto i = first; i < last; ++i) {
                const Integer low = slope(i, 0);
                const Integer high = slope(i, 1);
                // A nonnegative slope remains eligible through equality.
                add_range(static_cast<int>(prior_grid * low / (low - high) + 1), i + 1);
            }
        } else {
            for (auto i = first; i > last; --i) {
                const Integer low = slope(i - 1, 0);
                const Integer high = slope(i - 1, 1);
                const Integer rate = high - low;
                add_range(static_cast<int>((-prior_grid * low + rate - 1) / rate), i - 1);
            }
        }
        std::size_t active = 0;
        for (int bucket = 0; bucket < prior_bucket_count; ++bucket) {
            while (active + 1 < ranges.size()
                   && ranges[active + 1].start <= bucket * prior_bucket_width) ++active;
            range_lookup[bucket] = static_cast<std::uint8_t>(active);
        }
    }

    std::size_t choose_prefix(int prior) const {
        const int bucket = prior / prior_bucket_width;
        const std::size_t lower = range_lookup[bucket];
        if (lower + 1 == ranges.size() || prior < ranges[lower + 1].start) {
            return ranges[lower].prefix;
        }
        const auto high = static_cast<std::size_t>(range_lookup[bucket + 1]);
        const auto it = std::upper_bound(ranges.begin() + lower + 1, ranges.begin() + high + 1,
            prior, [](int p, const Range& r) { return p < r.start; });
        return (it - 1)->prefix;
    }

    const detail::PayoffSums& before(std::size_t i) const {
        return prefixes[i == 0 ? 0 : i - 1].scores;
    }

public:
    explicit PolicySchedule(const Mode& mode) {
        struct Change {
            int position;
            std::size_t setup;
            detail::Endpoints delta;
        };
        std::array<Change, 2 * types_per_setup> changes;
        std::size_t change_count = 0;
        detail::PayoffSums sums{};
        for (std::size_t z = 0; z < 2; ++z) {
            for (const Type& type : mode.types[z]) {
                require(type.lock >= free_policy && type.lock <= grid, "invalid first player lock");
                const int probability = type.lock == free_policy ? 0 : type.lock;
                for (std::size_t b = 0; b < 2; ++b) {
                    require(type.points[0][b] >= -32768 && type.points[0][b] <= 32768
                            && type.points[1][b] >= -32768 && type.points[1][b] <= 32768,
                            "score exceeds the supported integer range");
                    sums[b][z] += (grid - probability) * type.points[0][b]
                        + probability * type.points[1][b];
                }
                if (type.lock == free_policy) {
                    const Integer left = type.points[1][0] - type.points[0][0];
                    const Integer right = type.points[1][1] - type.points[0][1];
                    require(type.hinge > 0 && type.hinge < grid && left < 0 && right > 0
                            && (grid - type.hinge) * left + type.hinge * right == 0,
                            "invalid free-type crossing");
                    changes[change_count++] = {type.hinge, z, {
                        grid * left, grid * right
                    }};
                }
            }
        }
        std::sort(changes.begin(), changes.begin() + change_count,
                  [](const Change& a, const Change& b) { return a.position < b.position; });
        prefixes.reserve(change_count + 2);
        prefixes.push_back({sums, 0});
        for (std::size_t j = 0; j < change_count; ++j) {
            const Change& change = changes[j];
            if (prefixes.back().position != change.position) {
                prefixes.push_back({sums, change.position});
            }
            sums[0][change.setup] += change.delta[0];
            sums[1][change.setup] += change.delta[1];
            prefixes.back().scores = sums;
        }
        prefixes.push_back({sums, grid});
        std::size_t i = 0;
        for (int position = 0; position <= grid; ++position) {
            while (prefixes[i].position < position) ++i;
            prefix_lookup[position] = static_cast<std::uint8_t>(i);
        }
        build_ranges();
    }

    Strategy strategy(const Mode& mode, int prior) const {
        if (mode.second_player_lock != free_policy) {
            return {mode.second_player_lock, mode.second_player_lock, 0, 1};
        }
        const auto i = choose_prefix(prior);
        const int position = prefixes[i].position;
        if (position == 0 || position == grid) return {position, position, 0, 1};
        const Integer left = detail::weighted_slope(before(i), prior);
        const Integer right = detail::weighted_slope(prefixes[i].scores, prior);
        if (left == right) return {position, position, 0, 1};
        return {position, position, -left, right - left};
    }

    DeviationGains exploitability(const Mode& mode, const Strategy& strategy, int prior) const {
        detail::validate(mode, strategy);
        const auto cut = prefix_lookup[strategy.first_cut];
        if (strategy.second_probability == strategy.first_cut) {
            // The cutoff already makes every free type a best response. The
            // second player's exact gain is determined by the frozen slope.
            const WideInteger denominator = detail::gain_denominator(strategy);
            if (mode.second_player_lock != free_policy) return {0, 0, denominator};
            const Integer left = detail::weighted_slope(before(cut), prior);
            WideInteger slope = static_cast<WideInteger>(left) * strategy.tie_denominator;
            if (strategy.tie_numerator != 0 && prefixes[cut].position == strategy.first_cut) {
                const Integer right = detail::weighted_slope(prefixes[cut].scores, prior);
                slope += static_cast<WideInteger>(right - left) * strategy.tie_numerator;
            }
            const WideInteger second = slope > 0 ? strategy.second_probability * slope
                : -(grid - strategy.second_probability) * slope;
            return {0, second, denominator};
        }
        const auto base = detail::weighted(before(cut), prior);
        detail::Endpoints tie{};
        if (strategy.tie_numerator != 0 && prefixes[cut].position == strategy.first_cut) {
            const auto after = detail::weighted(prefixes[cut].scores, prior);
            tie = {after[0] - base[0], after[1] - base[1]};
        }
        const auto best = detail::weighted(before(prefix_lookup[strategy.second_probability]), prior);
        return detail::gains(mode, strategy, base, tie,
                             detail::interpolate(best, strategy.second_probability));
    }
};

// Calculate both best responses from the terminal scores and the displayed
// policy. This path does not use a schedule, prefix totals, or prior intervals.
inline DeviationGains scan_exploitability(const Mode& mode, const Strategy& strategy, int prior) {
    detail::validate(mode, strategy);
    detail::PayoffSums base{};
    detail::PayoffSums tie{};
    Slopes best{};
    for (std::size_t z = 0; z < 2; ++z) {
        for (const Type& type : mode.types[z]) {
            const auto& a = type.points[0];
            const auto& b = type.points[1];
            if (type.lock != free_policy) {
                const detail::Endpoints endpoints = {
                    (grid - type.lock) * a[0] + type.lock * b[0],
                    (grid - type.lock) * a[1] + type.lock * b[1]
                };
                base[0][z] += endpoints[0];
                base[1][z] += endpoints[1];
                best[z] += detail::interpolate(endpoints, strategy.second_probability);
                continue;
            }
            const auto& used = type.hinge < strategy.first_cut ? b : a;
            base[0][z] += grid * used[0];
            base[1][z] += grid * used[1];
            if (type.hinge == strategy.first_cut && strategy.tie_numerator != 0) {
                tie[0][z] += grid * (b[0] - a[0]);
                tie[1][z] += grid * (b[1] - a[1]);
            }
            best[z] += static_cast<Integer>(grid)
                * std::max(detail::interpolate(a, strategy.second_probability),
                           detail::interpolate(b, strategy.second_probability));
        }
    }
    return detail::gains(mode, strategy, detail::weighted(base, prior),
                         detail::weighted(tie, prior), at_prior(best, prior));
}
}  // namespace signal_switch
