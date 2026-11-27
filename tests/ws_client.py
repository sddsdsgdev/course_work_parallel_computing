"""Small RFC 6455 test client (stdlib only); validates the upgrade response."""
import base64
import hashlib
import json
import os
import socket
import struct
from urllib.parse import urlparse

def exchange(base_url, payload, binary=False):
    url = urlparse(base_url)
    with socket.create_connection((url.hostname, url.port or 80), timeout=10) as sock:
        sock.settimeout(135)
        key = base64.b64encode(os.urandom(16)).decode()
        request = (f'GET /ws/search HTTP/1.1\r\nHost: {url.netloc}\r\nUpgrade: websocket\r\n'
                   f'Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n')
        sock.sendall(request.encode())
        header = b''
        while not header.endswith(b'\r\n\r\n'):
            byte = sock.recv(1)
            if not byte or len(header) > 16384:
                raise RuntimeError('WebSocket upgrade failed')
            header += byte
        lines = header.decode().split('\r\n')
        if ' 101 ' not in lines[0]:
            raise RuntimeError(lines[0])
        fields = dict(line.lower().split(': ', 1) for line in lines[1:] if ': ' in line)
        expected = base64.b64encode(hashlib.sha1((key + '258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest()).decode()
        if fields.get('sec-websocket-accept') != expected.lower():
            raise RuntimeError('Invalid WebSocket accept hash')
        content = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        mask = os.urandom(4)
        prefix = bytes([0x82 if binary else 0x81])
        if len(content) < 126:
            prefix += bytes([len(content) | 0x80])
        elif len(content) < 65536:
            prefix += bytes([126 | 0x80]) + struct.pack('!H', len(content))
        else:
            prefix += bytes([127 | 0x80]) + struct.pack('!Q', len(content))
        sock.sendall(prefix + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(content)))

        def exact(count):
            result = b''
            while len(result) < count:
                part = sock.recv(count - len(result))
                if not part:
                    raise RuntimeError('WebSocket closed unexpectedly')
                result += part
            return result

        messages = []
        assembled = b''
        while True:
            first, second = exact(2)
            size = second & 127
            if size == 126: size = struct.unpack('!H', exact(2))[0]
            if size == 127: size = struct.unpack('!Q', exact(8))[0]
            if size > 2 * 1024 * 1024: raise RuntimeError('Unexpectedly large frame')
            if second & 0x80: raise RuntimeError('Server frame must not be masked')
            data = exact(size)
            opcode = first & 15
            if opcode == 8: raise RuntimeError('Server closed before done')
            if opcode in (9, 10): continue
            if opcode not in (0, 1): raise RuntimeError('Expected text frame')
            assembled += data
            if not (first & 0x80): continue
            message = json.loads(assembled)
            assembled = b''
            messages.append(message)
            if message.get('stage') in ('done', 'error'):
                # Masked close frame, code 1000.
                sock.sendall(b'\x88\x82' + b'\0\0\0\0' + b'\x03\xe8')
                return messages
