#pragma once

#include "signal_switch_game.hpp"

#include <optional>

namespace signal_switch::two_signals {
inline constexpr int prior_ticks = 4096;
inline constexpr int lock_ticks = 64;
inline constexpr std::size_t max_types = 128;
inline constexpr int max_point_denominator = 8192;

struct Affine {
    Integer constant = 0;
    Integer x = 0;
    Integer y = 0;

    Affine& operator+=(Affine other) {
        constant += other.constant;
        x += other.x;
        y += other.y;
        return *this;
    }
};

inline Affine operator+(Affine a, Affine b) { return a += b; }
inline Affine operator-(Affine a, Affine b) {
    return {a.constant - b.constant, a.x - b.x, a.y - b.y};
}
inline Affine operator*(Integer scale, Affine a) {
    return {scale * a.constant, scale * a.x, scale * a.y};
}

struct Type {
    std::array<Affine, 2> labels;
    int lock = free_policy;
};

struct Mode {
    // The first half of the types belong to setup 0 and the rest to setup 1.
    std::vector<Type> types;
    std::array<int, 2> second_locks{free_policy, free_policy};

    std::size_t per_setup() const { return types.size() / 2; }
    std::size_t setup(std::size_t row) const { return row >= per_setup(); }
};

inline void validate(const Mode& mode) {
    require(mode.per_setup() > 0 && mode.per_setup() <= max_types
            && mode.types.size() == 2 * mode.per_setup(), "invalid number of types");
    for (const int lock : mode.second_locks) {
        require(lock >= free_policy && lock <= lock_ticks, "invalid second-player lock");
    }
    for (const Type& type : mode.types) {
        require(type.lock >= free_policy && type.lock <= lock_ticks, "invalid first-player lock");
        for (const Affine label : type.labels) {
            const auto in_bounds = [](Integer n) { return n >= -32 && n <= 32; };
            require(in_bounds(label.constant) && in_bounds(label.x) && in_bounds(label.y),
                    "payoff coefficient outside supported range");
        }
    }
}

inline Mode make_mode(std::size_t per_setup, std::mt19937& rng) {
    Mode mode;
    mode.types.reserve(2 * per_setup);
    const auto draw = [&rng](int radius) { return static_cast<int>(rng() % (2 * radius + 1)) - radius; };
    for (int setup = 0; setup < 2; ++setup) {
        for (std::size_t type = 0; type < per_setup; ++type) {
            const int dx = draw(20);
            const int dy = draw(20);
            const int dc = -(dx * (setup == 0 ? 4 : 12) + dy * (setup == 0 ? 5 : 11) + draw(28)) / 16;
            const Affine middle{draw(2), draw(2), draw(2)};
            const Affine difference{dc, dx, dy};
            mode.types.push_back({{middle - difference, middle + difference}});
        }
    }
    validate(mode);
    return mode;
}

struct Point {
    Integer x;
    Integer y;
    Integer denominator;
};

inline Integer numerator(Affine a, Point q) {
    return a.constant * q.denominator + a.x * q.x + a.y * q.y;
}

inline bool feasible(const Mode& mode, Point q) {
    return q.denominator > 0 && q.denominator <= max_point_denominator
        && q.x >= 0 && q.x <= q.denominator
        && q.y >= 0 && q.y <= q.denominator
        && (mode.second_locks[0] == free_policy
            || lock_ticks * q.x == mode.second_locks[0] * q.denominator)
        && (mode.second_locks[1] == free_policy
            || lock_ticks * q.y == mode.second_locks[1] * q.denominator);
}

struct Line {
    Affine equality;
    int type = -1;
};

inline std::vector<Line> lines_for(const Mode& mode) {
    std::vector<Line> lines;
    lines.reserve(mode.types.size() + 4);
    for (std::size_t coordinate = 0; coordinate < 2; ++coordinate) {
        const int lock = mode.second_locks[coordinate];
        const Integer scale = lock == free_policy ? 1 : lock_ticks;
        const Integer dx = coordinate == 0 ? scale : 0;
        const Integer dy = coordinate == 1 ? scale : 0;
        if (lock == free_policy) {
            lines.push_back({{0, dx, dy}});
            lines.push_back({{-1, dx, dy}});
        } else {
            lines.push_back({{-lock, dx, dy}});
        }
    }
    for (std::size_t i = 0; i < mode.types.size(); ++i) {
        const Type& type = mode.types[i];
        const Affine difference = type.labels[1] - type.labels[0];
        if (type.lock == free_policy && (difference.x != 0 || difference.y != 0)) {
            lines.push_back({difference, static_cast<int>(i)});
        }
    }
    return lines;
}

inline std::optional<Point> intersection(const Mode& mode, Affine a, Affine b) {
    Point q{a.y * b.constant - a.constant * b.y, a.constant * b.x - a.x * b.constant,
            a.x * b.y - a.y * b.x};
    if (q.denominator < 0) q = {-q.x, -q.y, -q.denominator};
    if (!feasible(mode, q)) return std::nullopt;
    return q;
}

struct Vertex {
    Point point;
    std::array<Integer, 2> setup_values;
};

inline Vertex score_vertex(const Mode& mode, Point point) {
    Vertex vertex{point, {}};
    for (std::size_t row = 0; row < mode.types.size(); ++row) {
        const Type& type = mode.types[row];
        const Integer a = numerator(type.labels[0], point);
        const Integer b = numerator(type.labels[1], point);
        vertex.setup_values[mode.setup(row)] += type.lock == free_policy
            ? lock_ticks * std::max(a, b) : (lock_ticks - type.lock) * a + type.lock * b;
    }
    return vertex;
}

inline std::optional<Point> fixed_policy(const Mode& mode) {
    if (mode.second_locks[0] == free_policy || mode.second_locks[1] == free_policy) return std::nullopt;
    return Point{mode.second_locks[0], mode.second_locks[1], lock_ticks};
}

inline std::optional<std::size_t> fixed_boundary(const Mode& mode) {
    if (mode.second_locks[0] != free_policy) return 0;
    if (mode.second_locks[1] != free_policy) return 2;
    return std::nullopt;
}

inline std::vector<Vertex> reference_vertices(const Mode& mode) {
    if (const auto q = fixed_policy(mode)) return {score_vertex(mode, *q)};
    const auto lines = lines_for(mode);
    const auto boundary = fixed_boundary(mode);
    std::vector<Vertex> vertices;
    vertices.reserve(boundary ? lines.size() : lines.size() * (lines.size() - 1) / 2);
    const std::size_t end = boundary ? *boundary + 1 : lines.size();
    for (std::size_t i = boundary.value_or(0); i < end; ++i) {
        for (std::size_t j = boundary ? 0 : i + 1; j < lines.size(); ++j) {
            if (i == j) continue;
            const auto q = intersection(mode, lines[i].equality, lines[j].equality);
            if (q) vertices.push_back(score_vertex(mode, *q));
        }
    }
    require(!vertices.empty(), "no feasible arrangement vertices");
    return vertices;
}

inline Integer at_prior(const Vertex& vertex, int prior) {
    return (prior_ticks - prior) * vertex.setup_values[0] + prior * vertex.setup_values[1];
}

inline int compare(const Vertex& a, const Vertex& b, int prior) {
    const WideInteger x = static_cast<WideInteger>(at_prior(a, prior)) * b.point.denominator;
    const WideInteger y = static_cast<WideInteger>(at_prior(b, prior)) * a.point.denominator;
    return (x > y) - (x < y);
}

inline const Vertex& reference_optimum(const std::vector<Vertex>& vertices, int prior) {
    return *std::min_element(vertices.begin(), vertices.end(), [prior](const Vertex& a, const Vertex& b) {
        return compare(a, b, prior) < 0;
    });
}

struct Profile {
    Point second;
    std::vector<WideInteger> first_numerators;
    WideInteger first_denominator;
};

namespace detail {
struct Tie {
    std::size_t row;
    Integer dx;
    Integer dy;
    bool flipped;
};

enum class Constraint { free, nonnegative, nonpositive, zero };

inline Constraint gradient_constraint(Integer probability, Integer denominator, int lock) {
    if (lock != free_policy) return Constraint::free;
    if (probability == 0) return Constraint::nonnegative;
    if (probability == denominator) return Constraint::nonpositive;
    return Constraint::zero;
}

struct Extreme {
    std::vector<Integer> numerators;
    Integer denominator;
    WideInteger y_numerator;
};

inline Extreme extreme(const std::vector<Tie>& ties, const std::vector<std::size_t>& ordered,
                       Integer low, Integer high, Integer base_y, bool maximize) {
    const auto improves_y = [maximize](const Tie& tie) { return maximize ? tie.dy > 0 : tie.dy < 0; };
    Integer mass = 0;
    for (const Tie& tie : ties) {
        if (improves_y(tie)) mass += tie.dx;
    }
    Integer remaining = std::clamp(mass, low, high);
    std::vector<Integer> used(ties.size());
    Integer denominator = 1;
    for (std::size_t i = 0; i < ordered.size() && remaining > 0; ++i) {
        const auto j = ordered[maximize ? ordered.size() - 1 - i : i];
        used[j] = std::min(remaining, ties[j].dx);
        remaining -= used[j];
        if (used[j] < ties[j].dx) denominator = ties[j].dx;
    }
    require(remaining == 0, "unfilled feasible x mass");
    WideInteger y = static_cast<WideInteger>(base_y) * denominator;
    for (std::size_t j = 0; j < ties.size(); ++j) {
        const Tie& tie = ties[j];
        if (tie.dx == 0) used[j] = improves_y(tie) ? denominator : 0;
        else if (used[j] == tie.dx) used[j] = denominator;
        y += static_cast<WideInteger>(tie.dy) * used[j];
    }
    return {std::move(used), denominator, y};
}
}  // namespace detail

// At the minimizing point, choose first-player tie probabilities that make
// the second player's displayed policy a best response.
inline Profile recover(const Mode& mode, Point q, int prior) {
    using detail::Constraint;
    require(prior >= 0 && prior <= prior_ticks && feasible(mode, q), "infeasible solve input");
    const std::array<Integer, 2> weights{prior_ticks - prior, prior};
    std::vector<int> fixed(mode.types.size());
    std::vector<detail::Tie> ties;
    Affine base;
    for (std::size_t row = 0; row < mode.types.size(); ++row) {
        const Type& type = mode.types[row];
        const Affine delta = type.labels[1] - type.labels[0];
        const Integer weight = weights[mode.setup(row)];
        const Integer difference = numerator(delta, q);
        int chosen = type.lock == free_policy ? (difference > 0 ? lock_ticks : 0) : type.lock;
        if (type.lock == free_policy && difference == 0 && weight > 0 && (delta.x || delta.y)) {
            const bool flip = delta.x < 0;
            const Integer scale = (flip ? -1 : 1) * weight * lock_ticks;
            ties.push_back({row, scale * delta.x, scale * delta.y, flip});
            chosen = flip ? lock_ticks : 0;
        }
        fixed[row] = chosen;
        base += weight * (lock_ticks * type.labels[0] + chosen * delta);
    }

    const auto x_constraint = detail::gradient_constraint(q.x, q.denominator, mode.second_locks[0]);
    const auto y_constraint = detail::gradient_constraint(q.y, q.denominator, mode.second_locks[1]);
    Integer high = 0;
    std::vector<std::size_t> ordered;
    for (std::size_t i = 0; i < ties.size(); ++i) {
        high += ties[i].dx;
        if (ties[i].dx > 0) ordered.push_back(i);
    }
    std::sort(ordered.begin(), ordered.end(), [&](std::size_t i, std::size_t j) {
        return static_cast<WideInteger>(ties[i].dy) * ties[j].dx
            < static_cast<WideInteger>(ties[j].dy) * ties[i].dx;
    });
    Integer low = 0;
    if (x_constraint == Constraint::zero || x_constraint == Constraint::nonnegative) {
        low = std::max(low, -base.x);
    }
    if (x_constraint == Constraint::zero || x_constraint == Constraint::nonpositive) {
        high = std::min(high, -base.x);
    }
    require(low <= high, "no feasible x gradient");

    const auto a = detail::extreme(ties, ordered, low, high, base.y,
                                   y_constraint == Constraint::nonnegative);
    std::optional<detail::Extreme> b;
    if (y_constraint == Constraint::zero && a.y_numerator != 0) {
        b = detail::extreme(ties, ordered, low, high, base.y, true);
        require(a.y_numerator < 0 && b->y_numerator >= 0, "no feasible zero y gradient");
    }
    if (y_constraint == Constraint::nonnegative) require(a.y_numerator >= 0, "negative y gradient");
    if (y_constraint == Constraint::nonpositive) require(a.y_numerator <= 0, "positive y gradient");

    const WideInteger denominator = b
        ? b->y_numerator * a.denominator - a.y_numerator * b->denominator : a.denominator;
    Profile profile{q, std::vector<WideInteger>(fixed.size()), lock_ticks * denominator};
    for (std::size_t i = 0; i < fixed.size(); ++i) {
        profile.first_numerators[i] = fixed[i] * denominator;
    }
    for (std::size_t i = 0; i < ties.size(); ++i) {
        const WideInteger num = b
            ? b->y_numerator * a.numerators[i] - a.y_numerator * b->numerators[i] : a.numerators[i];
        profile.first_numerators[ties[i].row] = lock_ticks * (ties[i].flipped ? denominator - num : num);
    }
    return profile;
}

struct Gains {
    WideInteger first;
    WideInteger second;
    WideInteger denominator;
};

// Independent best responses from the shown probabilities and original payoff
// forms. The second player can choose either pure label at each unlocked bit.
inline Gains full_check(const Mode& mode, const Profile& profile, int prior) {
    const Point q = profile.second;
    const WideInteger den = profile.first_denominator;
    require(prior >= 0 && prior <= prior_ticks && feasible(mode, q)
            && den > 0 && den <= (static_cast<WideInteger>(1) << 85)
            && profile.first_numerators.size() == mode.types.size(),
            "infeasible displayed profile");
    const std::array<Integer, 2> weights{prior_ticks - prior, prior};
    WideInteger shown = 0;
    WideInteger best_first = 0;
    std::array<WideInteger, 4> corners{};
    for (std::size_t row = 0; row < mode.types.size(); ++row) {
        const Type& type = mode.types[row];
        const WideInteger p = profile.first_numerators[row];
        require(p >= 0 && p <= den, "infeasible first-player probability");
        if (type.lock != free_policy) require(p * lock_ticks == den * type.lock, "violated first-player lock");
        const Integer weight = weights[mode.setup(row)];
        const WideInteger mix0 = (den - p) * weight;
        const WideInteger mix1 = p * weight;
        const Integer a = numerator(type.labels[0], q);
        const Integer b = numerator(type.labels[1], q);
        const WideInteger actual = mix0 * a + mix1 * b;
        shown += actual;
        best_first += type.lock == free_policy ? (mix0 + mix1) * std::max(a, b) : actual;
        for (unsigned corner = 0; corner < corners.size(); ++corner) {
            const Point test{
                mode.second_locks[0] == free_policy ? (corner & 1 ? q.denominator : 0) : q.x,
                mode.second_locks[1] == free_policy ? (corner & 2 ? q.denominator : 0) : q.y,
                q.denominator
            };
            corners[corner] += mix0 * numerator(type.labels[0], test)
                + mix1 * numerator(type.labels[1], test);
        }
    }
    return {best_first - shown, shown - *std::min_element(corners.begin(), corners.end()),
            den * q.denominator * prior_ticks * mode.per_setup()};
}
}  // namespace signal_switch::two_signals
