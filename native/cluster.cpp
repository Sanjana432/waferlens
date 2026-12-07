#include <algorithm>
#include <cstdint>
#include <iostream>
#include <queue>
#include <utility>
#include <vector>

namespace {
constexpr int min_axis = 3;
constexpr int max_axis = 81;
enum class Site : unsigned char { missing, pass, fail, visited };

struct Counts {
    int tested = 0;
    int failed = 0;
};

struct Cluster {
    std::vector<int> sites;
    int xmin;
    int xmax;
    int ymin;
    int ymax;
    int edge_sites = 0;
};

bool in_edge_band(int x, int y, int width, int height) {
    const std::int64_t dx = (2 * x - width + 1) * (height - 1);
    const std::int64_t dy = (2 * y - height + 1) * (width - 1);
    const std::int64_t scale = (width - 1) * (height - 1);
    // A normalized radius of at least 0.8, compared without rounding.
    return 25 * (dx * dx + dy * dy) >= 16 * scale * scale;
}

std::vector<Cluster> find_clusters(std::vector<Site> sites, int width, int height, int neighbors) {
    std::vector<Cluster> clusters;
    for (int index = 0; index < width * height; ++index) {
        if (sites[index] != Site::fail) continue;
        const int x0 = index % width;
        const int y0 = index / width;
        Cluster cluster{{}, x0, x0, y0, y0};
        std::queue<int> work;
        work.push(index);
        sites[index] = Site::visited;
        while (!work.empty()) {
            const int current = work.front();
            work.pop();
            const int x = current % width;
            const int y = current / width;
            cluster.sites.push_back(current);
            cluster.xmin = std::min(cluster.xmin, x);
            cluster.xmax = std::max(cluster.xmax, x);
            cluster.ymin = std::min(cluster.ymin, y);
            cluster.ymax = std::max(cluster.ymax, y);
            if (in_edge_band(x, y, width, height)) ++cluster.edge_sites;
            for (int dy = -1; dy <= 1; ++dy) {
                for (int dx = -1; dx <= 1; ++dx) {
                    if ((dx == 0 && dy == 0) || (neighbors == 4 && dx != 0 && dy != 0)) continue;
                    const int xx = x + dx;
                    const int yy = y + dy;
                    if (xx < 0 || yy < 0 || xx >= width || yy >= height) continue;
                    const int next = yy * width + xx;
                    if (sites[next] != Site::fail) continue;
                    sites[next] = Site::visited;
                    work.push(next);
                }
            }
        }
        std::sort(cluster.sites.begin(), cluster.sites.end());
        clusters.push_back(std::move(cluster));
    }
    std::sort(clusters.begin(), clusters.end(), [](const Cluster& a, const Cluster& b) {
        if (a.sites.size() != b.sites.size()) return a.sites.size() > b.sites.size();
        return a.sites.front() < b.sites.front();
    });
    return clusters;
}

void print_counts(const Counts& counts) {
    std::cout << "{\"tested\":" << counts.tested << ",\"failed\":" << counts.failed << '}';
}

int reject(const char* reason) {
    std::cerr << reason << '\n';
    return 2;
}
} // namespace

int main() {
    int width, height, neighbors, count;
    if (!(std::cin >> width >> height >> neighbors >> count)
        || width < min_axis || width > max_axis || height < min_axis || height > max_axis
        || (neighbors != 4 && neighbors != 8) || count < 1 || count > width * height) {
        return reject("Invalid scan header.");
    }

    std::vector<Site> sites(width * height, Site::missing);
    Counts center;
    Counts edge;
    for (int i = 0; i < count; ++i) {
        int x, y, lit;
        if (!(std::cin >> x >> y >> lit) || x < 0 || y < 0 || x >= width || y >= height
            || (lit != 0 && lit != 1) || sites[y * width + x] != Site::missing) {
            return reject("Invalid or duplicate die.");
        }
        sites[y * width + x] = lit ? Site::fail : Site::pass;
        Counts& region = in_edge_band(x, y, width, height) ? edge : center;
        ++region.tested;
        region.failed += lit;
    }
    char trailing;
    if (std::cin >> trailing) return reject("Unexpected data after the final die.");

    const auto clusters = find_clusters(sites, width, height, neighbors);
    const auto failures = edge.failed + center.failed;
    std::cout << "{\"tested\":" << count << ",\"failed\":" << failures
              << ",\"passed\":" << count - failures << ",\"edge\":";
    print_counts(edge);
    std::cout << ",\"center\":";
    print_counts(center);
    std::cout << ",\"clusters\":[";
    for (std::size_t i = 0; i < clusters.size(); ++i) {
        const auto& c = clusters[i];
        if (i) std::cout << ',';
        std::cout << "{\"id\":" << i + 1 << ",\"size\":" << c.sites.size()
                  << ",\"bounds\":[" << c.xmin << ',' << c.ymin << ',' << c.xmax
                  << ',' << c.ymax << "],\"edge_sites\":" << c.edge_sites << ",\"sites\":[";
        for (std::size_t j = 0; j < c.sites.size(); ++j) {
            if (j) std::cout << ',';
            std::cout << c.sites[j];
        }
        std::cout << "]}";
    }
    std::cout << "]}\n";
}
