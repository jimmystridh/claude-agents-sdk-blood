# claude_agents (Blood)

[![CI](https://github.com/jimmystridh/claude-agents-sdk-blood/actions/workflows/ci.yml/badge.svg)](https://github.com/jimmystridh/claude-agents-sdk-blood/actions/workflows/ci.yml)

An unofficial port of the [Claude Agent SDK for Python](https://github.com/anthropics/claude-agent-sdk-python) 0.2.205 to
[Blood](https://github.com/anomalyco/blood) 0.0.30. It runs Claude Code from a Blood program: single questions, long
conversations, tools and hooks in your own process, and stored sessions. This is not an official Anthropic package.

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood pkg fetch
blood test
blood check && blood lint
```

The tests start small shell scripts in place of Claude Code and work in temporary folders. They need no login and cost
nothing. Running a program does need [Claude Code](https://code.claude.com/docs) 2.0.0 or later and a login; the port
does not bring its own copy.

## Example

```blood
namespace app

pub fn main() -> u8 {
    provide { std.sys.Host, std.tasks.PoolTasks, std.Log.Null, claude_agents.Callbacks.Silent, claude_agents.Local } {
        try {
            claude_agents.query("What is 2 + 2?", claude_agents.Options { max_turns: .Some(1) }) { mut run =>
                while run.receive()? is .Some(message) {
                    if message is .Assistant(answer) { std.sys.Stdio.write_out("${answer.text()}\n") ?? () }
                }
            }?
            0
        } catch {
            error => {
                std.sys.Stdio.eprintln(error.text())
                1
            }
        }
    }
}
```

`examples/` has this program (`ask`), a conversation with a tool, a permission check and a hook (`callbacks`), and a list
of recent sessions (`recent_sessions`). Run one with `blood run examples.ask.main`.

## Install

Use Blood 0.0.30 and Clang 18 or newer (Apple Clang 17 on a Mac). From the directory containing your app's `package.blood`, run

```sh
blood pkg add https://github.com/jimmystridh/claude-agents-sdk-blood.git \
  --branch main --name claude_agents --caps Clock,Env,Fs,Process,Random,Scheduler
```

Blood records the chosen commit in `package.lock`. Commit that file with your app, and use `blood pkg update claude_agents` to pick
up changes. The SDK finds and starts Claude Code, and reads and writes its session files.

## What it does

| To | Use |
|---|---|
| ask once | `query`, or `query_messages` for prompts with images |
| have a conversation | `with_client`, then `Client.query` and `Client.receive_response` |
| steer a running session | `Client.interrupt`, `set_model`, `set_permission_mode`, `rewind_files`, `stop_task` |
| read Claude Code's saved sessions | `list_sessions`, `session_info`, `session_messages`, `list_subagents`, `subagent_messages` |
| change them | `rename_session`, `tag_session`, `delete_session`, `fork_session` |
| keep sessions in your own store | a `SessionStore` layer with `Options.session_store`, `import_session`, `list_stored_sessions` and the other `stored` functions |

## Permission checks, hooks and tools

In Python these are functions that you put in the options. A Blood closure can't be stored in a field, so here they are
one service, `Callbacks`. You write a layer with the operations you need:

```blood
layer Careful: claude_agents.Callbacks {
    fn can_use_tool(tool: str, _input: std.json.Value, _context: claude_agents.ToolPermissionContext) -> claude_agents.PermissionResult fails { claude_agents.CallbackError } {
        if tool == "WebFetch" { claude_agents.PermissionResult.deny("This program works offline.") } else { claude_agents.PermissionResult.allow() }
    }
}
```

`Options` says what the CLI may ask for, as data: `can_use_tool: true` for permission checks, `hooks` with the names that
`Callbacks.hook` receives, and `mcp_servers` with the tools that `Callbacks.call_tool` runs. Provide the layer in the same
list as `claude_agents.Local`, in place of `Callbacks.Silent`.

The CLI can ask several things at once, and each call runs in a task of its own. Keep shared state in
`std.sync.Shared<std.sync.Mutex<T>>`. Calls are only answered while your code is inside a client call such as
`Client.receive`, so don't leave a session waiting while you do something else.

## A store of your own

`claude_agents.Local` keeps stored transcripts in memory. To keep them elsewhere, write a `SessionStore` layer and name the
layers yourself: `Transport.Subprocess`, `YourStore`, `SavedLogin.System` and `Worktrees.Git`. Only `append` and `load` are
required. `StoreContract` checks the rest of what a store must do:

```blood
test "my store keeps the contract" {
    for contract in claude_agents.StoreContract.all() {
        provide { std.sys.Host, std.tasks.PoolTasks, MyStore } { contract.check()? }
    }
}
```

## Differences from the Python SDK

Sessions

- `with_client` opens a session, runs your code and closes the session. There is no `connect` or `disconnect`, and it takes
  no first prompt. One task uses a client at a time.
- `query_messages` takes a list of prompts, not a stream. Prompts that depend on answers need `with_client`.
- A request such as `interrupt` fails at once when the CLI ends. Python waits for the timeout if the CLI ended without an
  error.
- Closing a session waits for your tools and your store. One that never returns keeps it open.
- When a task is cancelled, its client calls fail with `Error.Failed`. The session still closes, and waiting transcript
  entries are still saved.

Options and messages

- `Options` has no `user`: Blood can't start a process as another user.
- `trace` is a span that you pass. Python reads the current one from OpenTelemetry.
- `sandbox` is JSON. `SandboxSettings.to_json` makes it from typed fields.
- `max_buffer_size` counts bytes, not characters.
- A known message with a field of the wrong type is refused. Python passes most of them on.
- All failures are one enum, `Error`. `Error.text`, `is_process` and `is_connection` cover the common questions.
- The warning about `allowed_tools` that hide `can_use_tool` goes to `std.Log`, each time.

Stored sessions

- An operation that a store leaves out fails with `SessionStore.Error.NotSupported`. The port finds out by calling it.
- `fork_session` returns the new id itself, and times in a fork have milliseconds.
- Closing a session also saves transcript entries that the CLI has sent and nobody has read.
- Text is compared with the port's own Unicode 15.1 tables, because Blood's standard library has none.
- A fork of a transcript whose progress entries point at each other ends. Python never returns.
- On macOS, resuming from a store can read the Claude Code login from the Keychain, as Python does. Provide
  `SavedLogin.Off` in place of `SavedLogin.System` to prevent that.

[UPSTREAM.md](UPSTREAM.md) says what is not ported and how to follow a new Python version.

## License

MIT, as the Python SDK: see [LICENSE](LICENSE). `unicode_tables.blood` and `fixtures/unicode_normalization.txt` come from
the Unicode Character Database, under the [Unicode License v3](LICENSE-UNICODE).
