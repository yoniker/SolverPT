mod poker;
mod sizing;
mod spot;

use std::io::{self, BufRead, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;

use clap::{Parser, Subcommand};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

use crate::poker::Session;
use crate::spot::{Lock, Spot};

#[derive(Parser)]
#[command(version, about)]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Solve a spot and print the audit and strategy at one game-tree node.
    Solve {
        /// TOML spot file.
        spot: PathBuf,
        /// Comma-separated actions and dealt cards from the root.
        #[arg(long, default_value = "")]
        line: String,
        /// Show only this exact combination, for example AhKh.
        #[arg(long)]
        combo: Option<String>,
        /// Exit with status 1 if the measured exploitability target was missed.
        #[arg(long)]
        require_target: bool,
    },
    /// Solve once, then accept inspection and lock edits as JSON lines.
    Session {
        /// TOML spot file.
        spot: PathBuf,
    },
}

#[derive(Deserialize)]
#[serde(tag = "command", rename_all = "snake_case", deny_unknown_fields)]
enum Request {
    Node {
        #[serde(default)]
        line: String,
        combo: Option<String>,
    },
    SetLock {
        lock: Lock,
    },
    RemoveLock {
        #[serde(default)]
        line: String,
    },
    ReplaceLocks {
        locks: Vec<Lock>,
    },
    Status,
    Quit,
}

fn start(path: &Path) -> Result<Session, String> {
    let spot = Spot::open(path)?;
    if let Some(threads) = spot.solve.threads {
        if threads == 0 {
            return Err("solve.threads must be positive".into());
        }
        rayon::ThreadPoolBuilder::new()
            .num_threads(threads)
            .build_global()
            .map_err(|error| format!("cannot configure the worker threads: {error}"))?;
    }
    Session::solve(spot)
}

fn status(session: &Session) -> Value {
    json!({
        "ok": true,
        "solve": session.report,
        "automatic_sizing": session.sizing,
        "locks": session.locks(),
    })
}

fn request(session: &mut Session, input: Request) -> Result<Value, String> {
    match input {
        Request::Node { line, combo } => {
            let node = session.inspect(&line, combo.as_deref())?;
            return Ok(json!({ "ok": true, "node": node }));
        }
        Request::SetLock { lock } => session.set_lock(lock)?,
        Request::RemoveLock { line } => session.remove_lock(&line)?,
        Request::ReplaceLocks { locks } => session.replace_locks(locks)?,
        Request::Status => {}
        Request::Quit => return Ok(json!({ "ok": true, "closed": true })),
    }
    Ok(status(session))
}

fn write_json(out: &mut impl Write, value: &impl Serialize, pretty: bool) -> Result<(), String> {
    if pretty {
        serde_json::to_writer_pretty(&mut *out, value)
    } else {
        serde_json::to_writer(&mut *out, value)
    }
    .map_err(|error| error.to_string())?;
    out.write_all(b"\n")
        .and_then(|()| out.flush())
        .map_err(|error| error.to_string())
}

fn interactive(mut session: Session) -> Result<(), String> {
    let mut stdout = io::stdout().lock();
    write_json(&mut stdout, &status(&session), false)?;
    for line in io::stdin().lock().lines() {
        let line = line.map_err(|error| error.to_string())?;
        if line.trim().is_empty() {
            continue;
        }
        let response = serde_json::from_str::<Request>(&line)
            .map_err(|error| error.to_string())
            .and_then(|input| request(&mut session, input))
            .unwrap_or_else(|error| json!({ "ok": false, "error": error }));
        write_json(&mut stdout, &response, false)?;
        if response["closed"] == true {
            break;
        }
    }
    Ok(())
}

fn run(cli: Cli) -> Result<ExitCode, String> {
    match cli.command {
        Command::Solve {
            spot,
            line,
            combo,
            require_target,
        } => {
            let session = start(&spot)?;
            let node = session.inspect(&line, combo.as_deref())?;
            let mut result = status(&session);
            result["node"] = json!(node);
            write_json(&mut io::stdout().lock(), &result, true)?;
            Ok(
                if require_target
                    && !session
                        .report
                        .as_ref()
                        .is_some_and(|report| report.reached_target)
                {
                    ExitCode::FAILURE
                } else {
                    ExitCode::SUCCESS
                },
            )
        }
        Command::Session { spot } => {
            interactive(start(&spot)?)?;
            Ok(ExitCode::SUCCESS)
        }
    }
}

fn main() -> ExitCode {
    match run(Cli::parse()) {
        Ok(code) => code,
        Err(error) => {
            eprintln!("solverpt: {error}");
            ExitCode::from(2)
        }
    }
}
