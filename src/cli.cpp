#include "http_client.hpp"
#include <cstdlib>
#include <iomanip>
#include <iostream>

int main(int argc, char** argv) {
    try {
        std::string url = std::getenv("SEARCH_URL") ? std::getenv("SEARCH_URL") : "http://127.0.0.1:8080";
        std::string query;
        bool json_output = false;
        for (int i = 1; i < argc; ++i) {
            const std::string arg = argv[i];
            if (arg == "--json") json_output = true;
            else if (arg == "--url" && i + 1 < argc) url = argv[++i];
            else if (arg == "--help") {
                std::cout << "search [--url http://host:8080] [--json] \"English search query\"\n";
                return 0;
            } else {
                if (!query.empty()) query += ' ';
                query += arg;
            }
        }
        if (query.empty()) throw std::invalid_argument("Usage: search [--json] \"English query\"");
        const auto result = ps::request_json(ps::parse_address(url), "POST", "/api/search",
                                             {{"query", query}, {"mode", "keyword"}});
        if (json_output) std::cout << result.dump(2) << '\n';
        else {
            std::cout << "Found " << result.at("results").size() << " results in "
                      << result.at("time_ms") << " ms\n";
            for (const auto& item : result.at("results")) {
                std::cout << "\n" << item.at("doc_id").get<std::string>() << " | score "
                          << std::fixed << std::setprecision(4) << item.at("score").get<double>()
                          << "\n" << item.at("snippet").get<std::string>() << '\n';
            }
        }
        return 0;
    } catch (const std::exception& error) {
        std::cerr << "Search failed: " << error.what() << '\n';
        return 1;
    }
}
