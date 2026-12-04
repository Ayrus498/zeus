"""Runs INSIDE the sandbox (standard library only, started by the sandbox's own shell). The sandbox has no network at all; these two small relays are its only doors:

  proxy        listen on 127.0.0.1:3128 and pass every connection to the host's registry proxy through the unix socket /run/zeus/proxy.sock (the host decides which hosts are allowed)
  publish PORT listen on the unix socket /run/zeus/pub/pub.sock and, for each connection, connect to 127.0.0.1:PORT inside the sandbox, send b"+" and relay: this is how the owner's browser reaches a
               server that runs in the sandbox (the host listens on the real port and relays to this socket)
"""
import os
import socket
import sys
import threading


def pipe(a, b):
    try:
        while True:
            data = a.recv(65536)
            if not data:
                break
            b.sendall(data)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def relay(a, b):
    t = threading.Thread(target=pipe, args=(a, b), daemon=True)
    t.start()
    pipe(b, a)
    t.join(2)
    a.close()
    b.close()


def proxy():
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 3128))
    srv.listen(64)
    while True:
        c, _ = srv.accept()
        try:
            u = socket.socket(socket.AF_UNIX)
            u.connect("/run/zeus/proxy.sock")
        except OSError:
            c.close()
            continue
        threading.Thread(target=relay, args=(c, u), daemon=True).start()


def publish(port):
    path = "/run/zeus/pub/pub.sock"
    if os.path.exists(path):
        os.unlink(path)
    srv = socket.socket(socket.AF_UNIX)
    srv.bind(path)
    os.chmod(path, 0o666)
    srv.listen(64)
    while True:
        u, _ = srv.accept()
        try:
            t = socket.create_connection(("127.0.0.1", port), timeout=2)
            t.settimeout(None)
            u.sendall(b"+")
        except OSError:
            u.close()
            continue
        threading.Thread(target=relay, args=(u, t), daemon=True).start()


if __name__ == "__main__":
    if sys.argv[1:2] == ["proxy"]:
        proxy()
    elif sys.argv[1:2] == ["publish"] and len(sys.argv) == 3:
        publish(int(sys.argv[2]))
