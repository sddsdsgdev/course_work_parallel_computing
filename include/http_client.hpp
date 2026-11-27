#pragma once

#include "asio_platform.hpp"
#include <chrono>
#include <cctype>
#include <sstream>
#include <stdexcept>
#include <string>
#include <nlohmann/json.hpp>

namespace ps {
using Json = nlohmann::json;

struct HttpReply { unsigned status; std::string body; };
struct Address { std::string host, port; };

inline Address parse_address(std::string url) {
    const std::string prefix = "http://";
    if (url.compare(0, prefix.size(), prefix) != 0)
        throw std::invalid_argument("Only local/plain HTTP URLs are supported");
    url.erase(0, prefix.size());
    if (!url.empty() && url.back() == '/') url.pop_back();
    if (url.empty() || url.find_first_of("/\r\n \t@") != std::string::npos)
        throw std::invalid_argument("Expected http://host:port without a path");
    auto colon = url.find(':');
    Address address{url.substr(0, colon), colon == std::string::npos ? "80" : url.substr(colon + 1)};
    if (address.host.empty() || address.port.empty() ||
        address.port.find_first_not_of("0123456789") != std::string::npos)
        throw std::invalid_argument("Invalid HTTP address");
    const auto port = std::stoul(address.port);
    if (port == 0 || port > 65535) throw std::invalid_argument("Port must be 1..65535");
    return address;
}

inline std::string decode_chunks(const std::string& raw) {
    std::string result;
    std::size_t offset = 0;
    while (offset < raw.size()) {
        const auto end = raw.find("\r\n", offset);
        if (end == std::string::npos) throw std::runtime_error("Invalid chunk header");
        std::size_t parsed = 0;
        const auto header = raw.substr(offset, end - offset);
        const auto count = std::stoull(header, &parsed, 16);
        if (parsed != header.size() && header[parsed] != ';')
            throw std::runtime_error("Invalid chunk size");
        offset = end + 2;
        if (count == 0) return result;
        if (count > raw.size() - offset || raw.size() - offset - count < 2)
            throw std::runtime_error("Truncated chunked HTTP response");
        result.append(raw, offset, static_cast<std::size_t>(count));
        offset += static_cast<std::size_t>(count);
        if (raw.compare(offset, 2, "\r\n") != 0) throw std::runtime_error("Invalid chunk boundary");
        offset += 2;
    }
    throw std::runtime_error("Missing final HTTP chunk");
}

inline HttpReply http_request(const Address& address, const std::string& method,
                              const std::string& target, const std::string& body = "",
                              int timeout_seconds = 120) {
    asio::ip::tcp::iostream stream;
    stream.expires_after(std::chrono::seconds(timeout_seconds));
    stream.connect(address.host, address.port);
    if (!stream) throw std::runtime_error("Cannot connect to " + address.host + ":" + address.port);
    // HTTP/1.0 + close avoids dependence on persistent connection framing.
    stream << method << ' ' << target << " HTTP/1.0\r\nHost: " << address.host << ':' << address.port
           << "\r\nConnection: close\r\nContent-Type: application/json\r\nContent-Length: "
           << body.size() << "\r\n\r\n" << body << std::flush;
    std::string version, status_line;
    unsigned status = 0;
    stream >> version >> status;
    std::getline(stream, status_line);
    if (version.compare(0, 5, "HTTP/") != 0 || status == 0)
        throw std::runtime_error("Invalid HTTP response or timeout");
    bool chunked = false;
    std::size_t expected = 0;
    bool has_length = false;
    std::string header;
    std::size_t header_bytes = 0;
    while (std::getline(stream, header) && header != "\r") {
        header_bytes += header.size();
        if (header_bytes > 65536) throw std::runtime_error("HTTP headers too large");
        for (char& c : header) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
        if (header.find("transfer-encoding:") == 0 && header.find("chunked") != std::string::npos) chunked = true;
        if (header.find("content-length:") == 0) {
            expected = std::stoull(header.substr(15));
            has_length = true;
        }
    }
    if (!stream) throw std::runtime_error("Incomplete HTTP headers");
    constexpr std::size_t max_body = 16 * 1024 * 1024;
    if (has_length && expected > max_body) throw std::runtime_error("HTTP response too large");
    std::string response;
    char block[4096];
    while (stream.read(block, sizeof(block)) || stream.gcount() != 0) {
        response.append(block, static_cast<std::size_t>(stream.gcount()));
        if (response.size() > max_body) throw std::runtime_error("HTTP response too large");
    }
    if (stream.error() && stream.error() != asio::error::eof)
        throw std::runtime_error("HTTP read failed: " + stream.error().message());
    if (chunked) response = decode_chunks(response);
    else if (has_length && response.size() != expected) throw std::runtime_error("Truncated HTTP response");
    return {status, std::move(response)};
}

inline Json request_json(const Address& address, const std::string& method,
                         const std::string& target, const Json& body = nullptr, int timeout = 120) {
    auto reply = http_request(address, method, target, body.is_null() ? "" : body.dump(), timeout);
    if (reply.status < 200 || reply.status >= 300)
        throw std::runtime_error("HTTP " + std::to_string(reply.status) + ": " + reply.body.substr(0, 300));
    return Json::parse(reply.body);
}
} // namespace ps
