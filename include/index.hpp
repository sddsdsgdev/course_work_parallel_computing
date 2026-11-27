#pragma once

#include "thread_pool.hpp"

#include <algorithm>
#include <array>
#include <atomic>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <limits>
#include <memory>
#include <shared_mutex>
#include <sstream>
#include <string>
#include <string_view>
#include <vector>

namespace ps {
namespace fs = std::filesystem;
using Clock = std::chrono::steady_clock;

inline double elapsed_ms(Clock::time_point start) {
    return std::chrono::duration<double, std::milli>(Clock::now() - start).count();
}

inline std::uint64_t hash_term(std::string_view term) {
    std::uint64_t hash = 14695981039346656037ULL;
    for (unsigned char c : term) {
        hash ^= c;
        hash *= 1099511628211ULL;
    }
    return hash;
}

inline bool is_letter(char c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
}

// Dataset is English. Identical ASCII normalization for documents and queries.
template <class Visitor>
void tokenize(std::string_view text, Visitor visit) {
    std::string word;
    auto flush = [&] {
        if (word.size() >= 2 && word.size() <= 64) visit(word);
        word.clear();
    };
    for (char c : text) {
        if (is_letter(c)) {
            // Keep 65 chars for rejecting a too-long token, never index its tail.
            if (word.size() < 65) word += (c >= 'A' && c <= 'Z') ? char(c + 32) : c;
        } else {
            flush();
        }
    }
    flush();
}

inline std::vector<std::string> query_terms(std::string_view query) {
    std::vector<std::string> result;
    tokenize(query, [&](const std::string& term) { result.push_back(term); });
    std::sort(result.begin(), result.end());
    result.erase(std::unique(result.begin(), result.end()), result.end());
    return result;
}

// Own separate-chaining counter over arrays/vectors; no map/unordered_map.
class TermCounter {
public:
    struct Term { std::string word; std::uint32_t frequency; };
    void add(const std::string& word) {
        auto& bucket = buckets_[hash_term(word) % buckets_.size()];
        for (auto& term : bucket) {
            if (term.word == word) { ++term.frequency; return; }
        }
        bucket.push_back({word, 1});
    }
    template <class Visitor>
    void each(Visitor visitor) const {
        for (const auto& bucket : buckets_)
            for (const auto& term : bucket) visitor(term);
    }
private:
    std::array<std::vector<Term>, 1024> buckets_;
};

class InvertedIndex {
public:
    struct Posting { std::uint32_t document; std::uint32_t frequency; };
    struct Entry { std::string term; std::vector<Posting> postings; };

    void add(const std::string& term, Posting posting) {
        const auto hash = hash_term(term);
        auto& shard = shards_[hash % shards_.size()];
        std::unique_lock<std::shared_mutex> lock(shard.mutex);
        auto& bucket = shard.buckets[(hash / shards_.size()) % shard.buckets.size()];
        for (auto& entry : bucket) {
            if (entry.term == term) { entry.postings.push_back(posting); return; }
        }
        bucket.push_back({term, {posting}});
    }

    template <class Visitor>
    void lookup(const std::string& term, Visitor visitor) const {
        const auto hash = hash_term(term);
        const auto& shard = shards_[hash % shards_.size()];
        std::shared_lock<std::shared_mutex> lock(shard.mutex);
        const auto& bucket = shard.buckets[(hash / shards_.size()) % shard.buckets.size()];
        for (const auto& entry : bucket) {
            if (entry.term == term) { visitor(entry.postings); return; }
        }
    }

    std::size_t vocabulary_size() const {
        std::size_t size = 0;
        for (const auto& shard : shards_) {
            std::shared_lock<std::shared_mutex> lock(shard.mutex);
            for (const auto& bucket : shard.buckets) size += bucket.size();
        }
        return size;
    }

private:
    struct Shard {
        mutable std::shared_mutex mutex;
        std::array<std::vector<Entry>, 256> buckets;
    };
    std::array<Shard, 64> shards_;
};

struct Document {
    std::string id;
    fs::path path;
    std::uint32_t length = 0;
};

struct SearchResult {
    std::string doc_id;
    double score;
    std::string snippet;
};

struct Snapshot {
    InvertedIndex index;
    std::vector<Document> documents;
    double build_time_ms = 0, average_length = 0;
    std::size_t threads = 0;
    std::uintmax_t bytes = 0;
};

inline std::string read_document(const fs::path& path) {
    constexpr std::uintmax_t max_size = 64ULL * 1024 * 1024;
    const auto size = fs::file_size(path);
    if (size > max_size) throw std::runtime_error("Document exceeds 64 MiB: " + path.string());
    std::ifstream input(path, std::ios::binary);
    if (!input) throw std::runtime_error("Cannot read: " + path.string());
    std::string text(static_cast<std::size_t>(size), '\0');
    input.read(text.data(), static_cast<std::streamsize>(text.size()));
    if (static_cast<std::size_t>(input.gcount()) != text.size())
        throw std::runtime_error("Document changed or read failed: " + path.string());
    return text;
}

inline std::string snippet(const fs::path& path, const std::vector<std::string>& terms) {
    std::ifstream input(path, std::ios::binary);
    if (!input) return "[document is no longer available]";
    std::string text(8192, '\0');
    input.read(text.data(), static_cast<std::streamsize>(text.size()));
    text.resize(static_cast<std::size_t>(input.gcount()));
    std::string lower = text;
    for (auto& c : lower) if (c >= 'A' && c <= 'Z') c += 32;
    std::size_t match = std::string::npos;
    for (const auto& term : terms) match = std::min(match, lower.find(term));
    const std::size_t begin = match == std::string::npos ? 0 : (match > 60 ? match - 60 : 0);
    auto value = text.substr(begin, 240);
    // Corpus is English; replace control/non-ASCII bytes to keep valid JSON/HTML.
    for (auto& c : value) if (static_cast<unsigned char>(c) < 32 || static_cast<unsigned char>(c) > 126) c = ' ';
    return (begin ? "..." : "") + value + (begin + value.size() < text.size() ? "..." : "");
}

class SearchEngine {
public:
    std::shared_ptr<const Snapshot> snapshot() const { return std::atomic_load(&current_); }

    std::shared_ptr<const Snapshot> build(const fs::path& directory, std::size_t threads) {
        if (threads < 1 || threads > 64) throw std::invalid_argument("threads must be 1..64");
        std::unique_lock<std::mutex> build_lock(build_mutex_, std::try_to_lock);
        if (!build_lock.owns_lock()) throw std::logic_error("Index build already in progress");
        const auto start = Clock::now();
        auto next = std::make_shared<Snapshot>();
        if (!fs::is_directory(directory)) throw std::invalid_argument("Data directory does not exist");
        std::vector<fs::path> paths;
        for (const auto& item : fs::recursive_directory_iterator(directory)) {
            if (!item.is_symlink() && item.is_regular_file() && item.path().extension() == ".txt")
                paths.push_back(item.path());
        }
        std::sort(paths.begin(), paths.end());
        if (paths.empty()) throw std::invalid_argument("Data directory contains no .txt documents");
        if (paths.size() > std::numeric_limits<std::uint32_t>::max())
            throw std::invalid_argument("Too many documents");
        next->documents.reserve(paths.size());
        for (const auto& path : paths) {
            next->documents.push_back({fs::relative(path, directory).generic_string(), path, 0});
            next->bytes += fs::file_size(path);
        }
        // The pool and futures are destroyed before a failed build frees next.
        {
            ThreadPool pool(threads);
            std::vector<std::future<void>> jobs;
            jobs.reserve(paths.size());
            for (std::size_t id = 0; id < paths.size(); ++id) {
                jobs.push_back(pool.submit([next, id] {
                    const auto text = read_document(next->documents[id].path);
                    TermCounter counts;
                    std::uint32_t length = 0;
                    tokenize(text, [&](const std::string& term) { counts.add(term); ++length; });
                    next->documents[id].length = length; // Each task owns one slot.
                    counts.each([&](const TermCounter::Term& term) {
                        next->index.add(term.word, {static_cast<std::uint32_t>(id), term.frequency});
                    });
                }));
            }
            for (auto& job : jobs) job.get();
        }
        double total = 0;
        for (const auto& document : next->documents) total += document.length;
        next->average_length = total / next->documents.size();
        next->threads = threads;
        next->build_time_ms = elapsed_ms(start);
        std::shared_ptr<const Snapshot> published = next;
        std::atomic_store(&current_, published);
        return published;
    }

    std::vector<SearchResult> search(const std::string& query, std::size_t limit = 10) const {
        auto state = snapshot();
        if (!state) throw std::logic_error("Index is not built yet");
        auto terms = query_terms(query);
        if (terms.empty()) return {};
        const auto count = state->documents.size();
        std::vector<double> scores(count, 0);
        // BM25, OR semantics; ties resolved by doc_id for reproducibility.
        for (const auto& term : terms) {
            state->index.lookup(term, [&](const std::vector<InvertedIndex::Posting>& postings) {
                const double idf = std::log(1.0 + (count - postings.size() + 0.5) / (postings.size() + 0.5));
                for (const auto& posting : postings) {
                    const auto length = state->documents[posting.document].length;
                    const double norm = state->average_length > 0 ? length / state->average_length : 0;
                    const double tf = posting.frequency;
                    scores[posting.document] += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * norm));
                }
            });
        }
        std::vector<std::uint32_t> matches;
        for (std::size_t id = 0; id < count; ++id) if (scores[id] > 0) matches.push_back(static_cast<std::uint32_t>(id));
        limit = std::min(limit, matches.size());
        std::partial_sort(matches.begin(), matches.begin() + limit, matches.end(), [&](auto a, auto b) {
            if (scores[a] != scores[b]) return scores[a] > scores[b];
            return state->documents[a].id < state->documents[b].id;
        });
        std::vector<SearchResult> results;
        for (std::size_t i = 0; i < limit; ++i) {
            const auto id = matches[i];
            results.push_back({state->documents[id].id, scores[id], snippet(state->documents[id].path, terms)});
        }
        return results;
    }
private:
    std::shared_ptr<const Snapshot> current_;
    std::mutex build_mutex_;
};

} // namespace ps
