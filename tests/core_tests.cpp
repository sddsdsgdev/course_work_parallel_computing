#include "index.hpp"
#include <atomic>
#include <iostream>
#include <stdexcept>

void require(bool value, const char* message) {
    if (!value) throw std::runtime_error(message);
}

int main() {
    try {
        require(ps::query_terms("HELLO, hello! C++ 123 world") ==
                    std::vector<std::string>({"hello", "world"}), "normalization/deduplication");
        require(ps::query_terms(std::string(200, 'x')).empty(), "long token rejection");
        bool invalid = false;
        try { ps::ThreadPool pool(0); } catch (const std::invalid_argument&) { invalid = true; }
        require(invalid, "invalid worker count");

        std::atomic<int> count{0};
        {
            ps::ThreadPool pool(8, 7); // Exercise wraparound and bounded producer blocking.
            std::vector<std::future<void>> jobs;
            for (int i = 0; i < 10000; ++i) jobs.push_back(pool.submit([&] { ++count; }));
            for (auto& job : jobs) job.get();
            auto failure = pool.submit([]() -> int { throw std::runtime_error("expected"); });
            bool propagated = false;
            try { failure.get(); } catch (const std::runtime_error&) { propagated = true; }
            require(propagated, "task exception must reach future");
            require(pool.submit([] { return 42; }).get() == 42, "pool recovers from failed task");
            pool.wait_idle();
        }
        require(count == 10000, "each queued task executes exactly once");

        ps::InvertedIndex index;
        {
            ps::ThreadPool pool(8);
            for (int i = 0; i < 10000; ++i) {
                pool.submit([&, i] {
                    index.add("shared", {static_cast<std::uint32_t>(i), 1});
                    index.add("term" + std::to_string(i % 97), {static_cast<std::uint32_t>(i), 2});
                    index.lookup("shared", [](const auto& values) {
                        if (values.empty()) throw std::runtime_error("empty posting");
                    });
                });
            }
            pool.wait_idle();
        }
        std::size_t postings = 0;
        index.lookup("shared", [&](const auto& values) { postings = values.size(); });
        require(postings == 10000, "concurrent postings cannot be lost");
        require(index.vocabulary_size() == 98, "hash bucket collisions preserve terms");

        const auto dir = ps::fs::temp_directory_path() /
                         ("parallel-search-test-" + std::to_string(ps::Clock::now().time_since_epoch().count()));
        ps::fs::create_directories(dir);
        struct Cleanup { ps::fs::path path; ~Cleanup() { ps::fs::remove_all(path); } } cleanup{dir};
        std::ofstream(dir / "a.txt") << "Apple apple orchard fruit.";
        std::ofstream(dir / "b.txt") << "Banana tropical fruit.";
        std::ofstream(dir / "c.txt") << "Network parallel threads mutex.";
        std::ofstream(dir / "ignored.csv") << "apple";
        ps::SearchEngine engine;
        auto sequential = engine.build(dir, 1);
        require(sequential->documents.size() == 3, "only text files indexed");
        auto a = engine.search("APPLE");
        require(a.size() == 1 && a[0].doc_id == "a.txt", "keyword search correctness");
        require(engine.search("fruit").size() == 2, "multiple matching documents");
        require(engine.search("unfindable").empty(), "unknown term");
        require(engine.search("").empty(), "empty normalized query");
        auto score = a[0].score;
        engine.build(dir, 8);
        require(engine.search("apple")[0].score == score, "parallel equals sequential");
        std::atomic<bool> reading{true};
        std::atomic<int> reads{0};
        std::thread reader([&] {
            while (reading) {
                if (engine.search("apple").size() == 1) ++reads;
            }
        });
        for (int i = 0; i < 5; ++i) engine.build(dir, 4);
        reading = false;
        reader.join();
        require(reads > 0, "search remains available during rebuild");
        auto before = engine.snapshot();
        bool failed = false;
        try { engine.build(dir / "missing", 4); } catch (const std::invalid_argument&) { failed = true; }
        require(failed && engine.snapshot() == before, "failed build preserves published snapshot");
        require(sequential->index.vocabulary_size() > 0, "old snapshot remains alive");
        std::cout << "PASS: tokenizer, bounded pool, exceptions, concurrent index, BM25, "
                     "parallel equivalence, snapshot publication and rebuild rollback\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "FAIL: " << error.what() << '\n';
        return 1;
    }
}
