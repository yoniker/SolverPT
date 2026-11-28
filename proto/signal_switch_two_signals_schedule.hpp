#pragma once

#include "signal_switch_two_signals.hpp"

namespace signal_switch::two_signals {
namespace detail {
inline Integer direction(Affine line, Affine action_difference) {
    if (line.y == 0) return action_difference.y;
    const Integer slope = action_difference.x * line.y - action_difference.y * line.x;
    return line.y > 0 ? slope : -slope;
}

}  // namespace detail

enum class SweepCandidates { all, between_minima };

inline std::vector<Vertex> swept_vertices(const Mode& mode, SweepCandidates choice = SweepCandidates::all) {
    if (const auto q = fixed_policy(mode)) return {score_vertex(mode, *q)};
    const auto lines = lines_for(mode);
    const auto boundary = fixed_boundary(mode);
    struct Crossing {
        Point point;
        std::size_t line;
    };
    const bool prune = choice == SweepCandidates::between_minima;
    std::vector<Crossing> events;
    events.reserve(lines.size());
    std::vector<Vertex> vertices;
    vertices.reserve(boundary || prune ? lines.size() : lines.size() * (lines.size() - 1) / 2);
    const auto end = boundary ? *boundary + 1 : lines.size();
    for (std::size_t i = boundary.value_or(0); i < end; ++i) {
        const Affine line = lines[i].equality;
        events.clear();
        for (std::size_t j = 0; j < lines.size(); ++j) {
            if (i == j) continue;
            const auto q = intersection(mode, line, lines[j].equality);
            if (q) events.push_back({*q, j});
        }
        if (events.empty()) continue;
        const auto coordinate = [vertical = line.y == 0](Point q) { return vertical ? q.y : q.x; };
        std::sort(events.begin(), events.end(), [&](const Crossing& a, const Crossing& b) {
            return coordinate(a.point) * b.point.denominator < coordinate(b.point) * a.point.denominator;
        });

        // Initialize the affine sums immediately before the first crossing.
        std::array<Affine, 2> active{};
        for (std::size_t row = 0; row < mode.types.size(); ++row) {
            const Type& type = mode.types[row];
            const Affine delta = type.labels[1] - type.labels[0];
            int probability = type.lock;
            if (probability == free_policy) {
                const Integer at_start = numerator(delta, events.front().point);
                const bool second_label = at_start > 0
                    || (at_start == 0 && detail::direction(line, delta) < 0);
                probability = second_label ? lock_ticks : 0;
            }
            active[mode.setup(row)] += lock_ticks * type.labels[0] + probability * delta;
        }
        const auto score_active = [&](Point q) {
            return Vertex{q, {numerator(active[0], q), numerator(active[1], q)}};
        };
        for (auto crossing = events.begin(); crossing != events.end(); ++crossing) {
            const Crossing& event = *crossing;
            // A tied row has the same value on either side of its crossing,
            // including when several crossings have the same coordinates.
            if (!prune && (boundary || i < event.line)) {
                vertices.push_back(score_active(event.point));
            }
            const Line& crossed = lines[event.line];
            if (crossed.type >= 0) {
                const Integer change = detail::direction(line, crossed.equality) > 0
                    ? lock_ticks : -lock_ticks;
                active[mode.setup(crossed.type)] += change * crossed.equality;
            }
            if (prune) {
                const auto next = crossing + 1;
                const bool last = next == events.end();
                if (!last && coordinate(event.point) * next->point.denominator
                        == coordinate(next->point) * event.point.denominator) continue;
                // The first nonnegative right derivative is a leftmost
                // minimizer. The right endpoint is the fallback for each setup.
                const bool reached_first_min = last || detail::direction(line, active[0]) >= 0;
                const bool reached_second_min = last || detail::direction(line, active[1]) >= 0;
                if (reached_first_min || reached_second_min) {
                    vertices.push_back(score_active(event.point));
                }
                if (reached_first_min && reached_second_min) break;
            }
        }
    }
    require(!vertices.empty(), "no swept arrangement vertices");
    return vertices;
}

class PriorSchedule {
    struct Range {
        int start;
        Vertex vertex;
    };
    std::vector<Range> ranges;

    static WideInteger slope_difference(const Vertex& a, const Vertex& b) {
        return static_cast<WideInteger>(a.setup_values[1] - a.setup_values[0]) * b.point.denominator
            - static_cast<WideInteger>(b.setup_values[1] - b.setup_values[0]) * a.point.denominator;
    }

    static int first_strict_win(const Vertex& next, const Vertex& previous) {
        const WideInteger intercept = static_cast<WideInteger>(at_prior(next, 0))
            * previous.point.denominator
            - static_cast<WideInteger>(at_prior(previous, 0)) * next.point.denominator;
        const WideInteger drop = slope_difference(previous, next);
        require(drop > 0, "candidate slopes must decrease");
        if (intercept < 0) return 0;
        const WideInteger crossing = intercept / drop + 1;
        return crossing <= prior_ticks ? static_cast<int>(crossing) : prior_ticks + 1;
    }

public:
    explicit PriorSchedule(std::vector<Vertex> vertices) {
        require(!vertices.empty(), "cannot schedule an empty array of vertices");
        std::sort(vertices.begin(), vertices.end(), [](const Vertex& a, const Vertex& b) {
            const WideInteger slope = slope_difference(a, b);
            if (slope != 0) return slope > 0;
            return compare(a, b, 0) < 0;
        });
        for (std::size_t i = 0; i < vertices.size(); ++i) {
            const Vertex& candidate = vertices[i];
            if (i > 0 && slope_difference(candidate, vertices[i - 1]) == 0) continue;
            int start = 0;
            while (!ranges.empty()) {
                start = first_strict_win(candidate, ranges.back().vertex);
                if (start > ranges.back().start) break;
                ranges.pop_back();
                start = 0;
            }
            if (start <= prior_ticks) ranges.push_back({start, candidate});
        }
    }

    std::size_t size() const { return ranges.size(); }

    const Vertex& strategy(int prior) const {
        require(prior >= 0 && prior <= prior_ticks, "prior is outside the schedule");
        const auto next = std::upper_bound(ranges.begin(), ranges.end(), prior,
            [](int p, const Range& r) { return p < r.start; });
        return (next - 1)->vertex;
    }
};
}  // namespace signal_switch::two_signals
