#pragma once

#include <condition_variable>
#include <functional>
#include <future>
#include <mutex>
#include <stdexcept>
#include <thread>
#include <vector>

namespace ps {

// Bounded FIFO ring over a vector, not std::queue or a library executor.
class ThreadPool {
public:
    explicit ThreadPool(std::size_t workers, std::size_t capacity = 256)
        : queue_(capacity) {
        if (workers == 0 || capacity == 0) {
            throw std::invalid_argument("Pool size and queue capacity must be positive");
        }
        try {
            for (std::size_t i = 0; i < workers; ++i) {
                workers_.emplace_back([this] { work(); });
            }
        } catch (...) {
            stop();
            throw;
        }
    }

    ThreadPool(const ThreadPool&) = delete;
    ThreadPool& operator=(const ThreadPool&) = delete;
    ~ThreadPool() { stop(); }

    template <class F>
    auto submit(F task) -> std::future<decltype(task())> {
        using Result = decltype(task());
        auto packaged = std::make_shared<std::packaged_task<Result()>>(std::move(task));
        auto result = packaged->get_future();
        {
            std::unique_lock<std::mutex> lock(mutex_);
            space_.wait(lock, [this] { return count_ < queue_.size() || stopping_; });
            if (stopping_) {
                throw std::runtime_error("Thread pool is stopping");
            }
            queue_[(head_ + count_) % queue_.size()] = [packaged] { (*packaged)(); };
            ++count_;
        }
        ready_.notify_one();
        return result;
    }

    void wait_idle() {
        std::unique_lock<std::mutex> lock(mutex_);
        idle_.wait(lock, [this] { return count_ == 0 && active_ == 0; });
    }

private:
    void stop() noexcept {
        {
            std::lock_guard<std::mutex> lock(mutex_);
            stopping_ = true;
        }
        ready_.notify_all();
        space_.notify_all();
        for (auto& worker : workers_) {
            if (worker.joinable()) worker.join();
        }
    }

    void work() {
        for (;;) {
            std::function<void()> task;
            {
                std::unique_lock<std::mutex> lock(mutex_);
                ready_.wait(lock, [this] { return count_ != 0 || stopping_; });
                if (stopping_ && count_ == 0) return;
                task = std::move(queue_[head_]);
                queue_[head_] = {};
                head_ = (head_ + 1) % queue_.size();
                --count_;
                ++active_;
            }
            space_.notify_one();
            task(); // packaged_task captures exceptions into its future.
            {
                std::lock_guard<std::mutex> lock(mutex_);
                --active_;
                if (count_ == 0 && active_ == 0) idle_.notify_all();
            }
        }
    }

    std::vector<std::thread> workers_;
    std::vector<std::function<void()>> queue_;
    std::mutex mutex_;
    std::condition_variable ready_, space_, idle_;
    std::size_t head_ = 0, count_ = 0, active_ = 0;
    bool stopping_ = false;
};

} // namespace ps
