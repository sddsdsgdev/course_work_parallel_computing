#include "ollama.hpp"
#include <crow.h>
#include <cstdlib>
#include <iostream>

namespace {
std::string env(const char* name, const std::string& fallback) {
    const char* value = std::getenv(name);
    return value && *value ? value : fallback;
}

int number(const char* name, int fallback, int minimum, int maximum) {
    const auto value = env(name, std::to_string(fallback));
    if (value.find_first_not_of("0123456789") != std::string::npos)
        throw std::invalid_argument(std::string(name) + " must be an integer");
    const auto parsed = std::stoll(value);
    if (parsed < minimum || parsed > maximum) throw std::invalid_argument(std::string(name) + " out of range");
    return static_cast<int>(parsed);
}

crow::response response(int status, const ps::Json& value) {
    crow::response result(status, value.dump());
    result.set_header("Content-Type", "application/json; charset=utf-8");
    result.set_header("Cache-Control", "no-store");
    return result;
}

ps::Json body_json(const crow::request& request) {
    if (request.body.size() > 16384) throw std::invalid_argument("Request exceeds 16 KiB");
    auto value = ps::Json::parse(request.body);
    if (!value.is_object()) throw std::invalid_argument("JSON object required");
    return value;
}

std::string query_from(const ps::Json& body) {
    if (!body.contains("query") || !body["query"].is_string())
        throw std::invalid_argument("query must be a string");
    auto query = body["query"].get<std::string>();
    if (query.empty() || query.size() > 2048 || ps::query_terms(query).empty())
        throw std::invalid_argument("query must contain English words and be at most 2048 bytes");
    return query;
}

ps::Json results_json(const std::vector<ps::SearchResult>& results) {
    auto output = ps::Json::array();
    for (const auto& item : results)
        output.push_back({{"doc_id", item.doc_id}, {"score", item.score}, {"snippet", item.snippet}});
    return output;
}
} // namespace

int main() {
    try {
        const auto data = ps::fs::absolute(env("DATA_DIR", "data/sample"));
        const auto web = ps::fs::absolute(env("WEB_DIR", "web"));
        const auto model = env("OLLAMA_MODEL", "qwen2.5:0.5b");
        ps::SearchEngine engine;
        ps::Ollama ollama(env("OLLAMA_URL", "http://127.0.0.1:11434"), model);
        crow::SimpleApp app;
        app.loglevel(crow::LogLevel::Warning);
        app.tcp_nodelay(true).websocket_tcp_nodelay(true);

        CROW_ROUTE(app, "/api/health")([&] {
            return response(200, {{"status", "ok"}, {"ollama", ollama.healthy()}});
        });

        CROW_ROUTE(app, "/api/stats")([&] {
            auto state = engine.snapshot();
            return response(200, {{"documents", state ? state->documents.size() : 0},
                                  {"index_build_time_ms", state ? state->build_time_ms : 0},
                                  {"threads_used", state ? state->threads : 0},
                                  {"bytes", state ? state->bytes : 0},
                                  {"vocabulary", state ? state->index.vocabulary_size() : 0},
                                  {"model", model}});
        });

        CROW_ROUTE(app, "/api/index").methods(crow::HTTPMethod::Post)([&](const crow::request& request) {
            try {
                const auto body = body_json(request);
                if (!body.contains("threads") || !body["threads"].is_number_integer())
                    throw std::invalid_argument("threads must be an integer in 1..64");
                const auto threads = body["threads"].get<long long>();
                if (threads < 1 || threads > 64) throw std::invalid_argument("threads must be 1..64");
                const auto state = engine.build(data, static_cast<std::size_t>(threads));
                return response(200, {{"status", "ok"}, {"documents_indexed", state->documents.size()},
                                      {"time_ms", state->build_time_ms}});
            } catch (const ps::Json::exception& error) { return response(400, {{"error", error.what()}}); }
            catch (const std::invalid_argument& error) { return response(400, {{"error", error.what()}}); }
            catch (const std::logic_error& error) { return response(409, {{"error", error.what()}}); }
            catch (const std::exception& error) { return response(500, {{"error", error.what()}}); }
        });

        CROW_ROUTE(app, "/api/search").methods(crow::HTTPMethod::Post)([&](const crow::request& request) {
            try {
                const auto start = ps::Clock::now();
                const auto body = body_json(request);
                const auto query = query_from(body);
                if (!body.contains("mode") || body["mode"] != "keyword")
                    throw std::invalid_argument("mode must be keyword");
                const auto results = results_json(engine.search(query));
                return response(200, {{"results", results}, {"time_ms", ps::elapsed_ms(start)}});
            } catch (const ps::Json::exception& error) { return response(400, {{"error", error.what()}}); }
            catch (const std::invalid_argument& error) { return response(400, {{"error", error.what()}}); }
            catch (const std::logic_error& error) { return response(409, {{"error", error.what()}}); }
            catch (const std::exception& error) { return response(500, {{"error", error.what()}}); }
        });

        CROW_WEBSOCKET_ROUTE(app, "/ws/search").max_payload(16384)
            .onmessage([&](crow::websocket::connection& connection, const std::string& message, bool binary) {
                try {
                    if (binary) throw std::invalid_argument("Text JSON messages required");
                    auto body = ps::Json::parse(message);
                    if (!body.is_object()) throw std::invalid_argument("JSON object required");
                    const auto query = query_from(body);
                    if (!engine.snapshot()) throw std::logic_error("Build the index first");
                    const auto start = ps::Clock::now();
                    auto expansion = ollama.expand(query);
                    ps::Json detail = {{"original", query}, {"expanded_terms", expansion.terms},
                                       {"used_llm", expansion.used_llm}, {"time_ms", ps::elapsed_ms(start)}};
                    if (!expansion.warning.empty()) detail["warning"] = expansion.warning;
                    connection.send_text(ps::Json({{"stage", "query_expansion"}, {"data", detail}}).dump());
                    std::string expanded;
                    for (const auto& term : expansion.terms) expanded += term + ' ';
                    const auto search_start = ps::Clock::now();
                    auto results = results_json(engine.search(expanded));
                    connection.send_text(ps::Json({{"stage", "keyword_search"},
                        {"data", {{"results", results}, {"time_ms", ps::elapsed_ms(search_start)}}}}).dump());
                    connection.send_text(ps::Json({{"stage", "done"}}).dump());
                } catch (const std::exception& error) {
                    connection.send_text(ps::Json({{"stage", "error"}, {"data", {{"error", error.what()}}}}).dump());
                }
            });

        auto asset = [&](const char* name, const char* type) {
            std::ifstream file(web / name, std::ios::binary);
            if (!file) return crow::response(404, "Asset not found");
            std::ostringstream content;
            content << file.rdbuf();
            crow::response result(content.str());
            result.set_header("Content-Type", type);
            result.set_header("X-Content-Type-Options", "nosniff");
            return result;
        };
        CROW_ROUTE(app, "/")([&] { return asset("index.html", "text/html; charset=utf-8"); });
        CROW_ROUTE(app, "/app.js")([&] { return asset("app.js", "text/javascript; charset=utf-8"); });
        CROW_ROUTE(app, "/style.css")([&] { return asset("style.css", "text/css; charset=utf-8"); });

        if (env("AUTO_INDEX", "1") == "1") {
            const auto initial = engine.build(data, static_cast<std::size_t>(number("INDEX_THREADS", 4, 1, 64)));
            std::cout << "Indexed " << initial->documents.size() << " documents in " << initial->build_time_ms << " ms\n";
        }
        const auto port = number("PORT", 8080, 1, 65535);
        std::cout << "Parallel Search: http://127.0.0.1:" << port << " (data: " << data << ")" << std::endl;
        app.bindaddr(env("BIND_ADDRESS", "127.0.0.1")).port(static_cast<std::uint16_t>(port))
            .concurrency(static_cast<std::uint16_t>(number("HTTP_THREADS", 16, 2, 128))).run();
    } catch (const std::exception& error) {
        std::cerr << "Startup failed: " << error.what() << '\n';
        return 1;
    }
}
