# Sandbox overhead

Median of 20 runs per command on this computer (2026-12-02); the same command bare (the gated runner) and in the sandbox (bubblewrap, no network).

| Command | Bare (ms) | Sandboxed (ms) | Overhead (ms) |
|---|---|---|---|
| true (the bare cost of starting a sandbox) | 1 | 6 | +5 |
| python3 -c pass | 8 | 13 | +4 |
| a pytest run of 3 tests | 152 | 155 | +4 |
