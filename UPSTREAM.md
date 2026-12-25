# Upstream

| | |
|---|---|
| Repository | https://github.com/anthropics/claude-agent-sdk-python |
| Version | 0.2.205 (tag `v0.2.205`) |
| Commit | `6194733` (`upstream/snapshot.json` has the full hash) |
| Ported | 2026-12-24 |

`upstream/snapshot.json` records that version: every test, every exported name and the SHA-256 of every Python file in `src`
and `tests`. For each test it names the Blood test or says why there is none. A ported test has the title
`FILE: test_name`, without the `test_` of the file name, and with the class name where a file uses a test name twice.

## Follow a new version

1. Compare. Exit status 1 means that something differs or is not accounted for.

   ```sh
   uv run --no-project upstream/sync_upstream.py --check                  # the pinned commit
   uv run --no-project upstream/sync_upstream.py --check --ref v0.2.206   # a tag, branch or commit
   uv run --no-project upstream/sync_upstream.py --check --source FOLDER  # a checkout you have, as it is
   ```

2. Port what the difference lists, tests included. `files` shows which Python files changed.
3. Write down by hand what has no counterpart: `upstream/not_ported.json` for tests and names, with the reason,
   `upstream/adapted.json` for tests that check something else than the original, and `upstream/api_names.json` for names
   that are spelled differently here.
4. Change `UPSTREAM_VERSION` in `cli.blood`, the version in `README.md` and the table above.
5. Run `blood check`, `blood lint` and `blood test`, then the script with `--write` and `--ref`, and again with `--check`.

## Covered

Everything the Python package exports except `HookContext`, which holds only a field that is always `None`:

- messages, options, errors and the command line
- the process: finding the CLI, its version, both pipes and standard error, limits, shutdown
- the control protocol: `initialize`, permission checks, hooks, interrupts and the other requests, cancellation, timeouts
- `query` and the client, including runs with background subagents
- tools in your own process
- sessions on disk and in a store: list, read, rename, tag, delete, fork, import, resume, mirror, summaries
- the checks that a store of your own must pass

## Tests

| | |
|---|---|
| In the Python SDK | 1403 |
| Ported | 1077 |
| Adapted (`upstream/adapted.json`) | 4 |
| Not ported (`upstream/not_ported.json`) | 322 |

The port has 23 tests of its own.

| Not ported because | Tests |
|---|---|
| packaging and release scripts of the Python repository | 108 |
| asyncio, trio and other parts of Python itself | 57 |
| the example stores for Redis, Postgres and S3, which are not part of the library | 48 |
| only the CLI that comes with the Python wheel is affected, and the port brings none | 31 |
| `with_client` and `query_messages` leave no such situation: there is no session that is closed, unopened or shared by tasks | 31 |
| the types of the port rule the case out | 26 |
| the Python `mcp` package and Python type hints | 20 |
| Blood can't start a process as another user | 1 |

## Not ported

- The example stores for Redis, Postgres and S3. Use `StoreContract` to check a store that you write.
- `ClaudeAgentOptions.user`. Blood's standard library can't start a process as another user.
- The CLI that comes with the Python wheel, and what depends on it: the client label made from package metadata, and
  `--await-initialize` without being asked for.
- A stop at exit for CLI processes that were left behind. A session can't outlive `with_client`.
- The grace period for a tool that never returns. `with_client` waits for it.
- Lifespans, and messages that a server sends by itself, for tools in your own process. A server that needs them can be
  written with `McpServerConfig.Custom` and `Callbacks.mcp_message`.

## Problems found in the Python SDK

- `_internal/session_mutations.py:437`: `fork_session` never returns if two `progress` entries name each other as parent.
  Run with the function itself: still in the loop after five seconds.
- `_internal/query.py:835-849`: if the CLI ends without an error while a request waits for its answer, nobody wakes the
  request, and it waits for its timeout of 60 seconds. Only a CLI that ends with an error wakes it. Read, not run.

## Problems found in Blood 0.0.19

The port was written with 0.0.19 and now uses 0.0.23. Unless it says so, a point was not checked again.

Worked around in the port:

- A function with a closure parameter that needs `std.tasks.Tasks` can only pass on the closure's failures if it is
  `@inline`, and an inline closure can't be handed on through a second closure. `with_client` and `query` are `@inline`
  for that reason.
- Inside such a call, a layer that was provided with a computed argument is refused: "a layer state argument that is not a
  place cannot be expanded yet". Assign the argument to a variable first.
- A layer with a dotted name that is private to another file is reported as `unsupported construct: provide`.
- `value.method()` doesn't find a `pub` method of a `priv` type in another file. `Type.method(value)` does.
- `assert` is refused in a helper function that has a linear value in a `defer`.
- The standard library has no Unicode normalization, and can't open a file for appending without creating it.
