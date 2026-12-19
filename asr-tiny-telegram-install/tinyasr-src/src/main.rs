//! Bridge between the Shield ASR HTTP API (Python/FastAPI) and tinyasr.
//!
//! The host writes one tab-separated command per line to stdin and reads one JSON
//! line per command from stdout. No external crates: JSON is written by hand.
//!
//! Commands:
//!   hello
//!   load       <id> <model.tzf> <threads>
//!   transcribe <id> <raw_f32le_16k_mono> <langs_csv> <beam>
//!   quit
//!
//! Replies:
//!   {"ok":true,...}  or  {"ok":false,"error":"..."}
//!
//! `transcribe` returns words with `join` flags; the HTTP layer assembles the
//! text, segments and response envelope.

use std::collections::HashMap;
use std::io::{self, BufRead, Write};
use std::process::exit;

use tinyasr::{Files, Models, Transcription};

/// Silero VAD and the tinypar paragraph model, both built into the binary.
const VAD: &[u8] = include_bytes!("../assets/silero_vad.onnx");
const PARA: &[u8] = include_bytes!("../assets/tinypar.tpar");

fn num(v: f32) -> String {
    if !v.is_finite() {
        return "0".to_string();
    }
    let mut s = format!("{v:.4}");
    if s.contains('.') {
        while s.ends_with('0') {
            s.pop();
        }
        if s.ends_with('.') {
            s.pop();
        }
    }
    if s.is_empty() || s == "-" {
        s = "0".to_string();
    }
    s
}

fn esc(s: &str) -> String {
    let mut o = String::with_capacity(s.len() + 2);
    for c in s.chars() {
        match c {
            '"' => o.push_str("\\\""),
            '\\' => o.push_str("\\\\"),
            '\n' => o.push_str("\\n"),
            '\r' => o.push_str("\\r"),
            '\t' => o.push_str("\\t"),
            c if (c as u32) < 0x20 => o.push_str(&format!("\\u{:04x}", c as u32)),
            c => o.push(c),
        }
    }
    o
}

fn send(line: &str) {
    let mut out = io::stdout().lock();
    if writeln!(out, "{line}").and_then(|_| out.flush()).is_err() {
        // The host is gone: nothing left to serve.
        exit(0);
    }
}

fn ok(body: &str) {
    send(&format!("{{\"ok\":true{body}}}"));
}

fn fail(msg: impl std::fmt::Display) {
    send(&format!("{{\"ok\":false,\"error\":\"{}\"}}", esc(&msg.to_string())));
}

fn read_pcm(path: &str) -> Result<Vec<f32>, String> {
    let b = std::fs::read(path).map_err(|e| format!("{path}: {e}"))?;
    if b.len() % 4 != 0 {
        return Err(format!("{path}: size {} is not a multiple of 4 (raw float32le expected)", b.len()));
    }
    Ok(b.chunks_exact(4).map(|c| f32::from_le_bytes([c[0], c[1], c[2], c[3]])).collect())
}

fn main() {
    let stdin = io::stdin();
    let mut models: HashMap<String, Models> = HashMap::new();

    for line in stdin.lock().lines() {
        let line = match line {
            Ok(l) => l,
            Err(_) => break,
        };
        let line = line.trim();
        if line.is_empty() {
            continue;
        }
        let f: Vec<&str> = line.split('\t').collect();
        match f[0] {
            "hello" => ok(",\"protocol\":1,\"engine\":\"tinyasr\",\"sample_rate\":16000"),
            "quit" => {
                ok("");
                break;
            }
            "load" => {
                if f.len() < 4 {
                    fail("load: expected <id> <model.tzf> <threads>");
                    continue;
                }
                let id = f[1];
                let path = f[2];
                let threads: usize = f[3].parse().unwrap_or(4);
                let bytes = match std::fs::read(path) {
                    Ok(b) => b,
                    Err(e) => {
                        fail(format!("{path}: {e}"));
                        continue;
                    }
                };
                let mut m = match Models::load(Files { asr: &bytes, vad: VAD }) {
                    Ok(m) => m,
                    Err(e) => {
                        fail(format!("{path}: {e}"));
                        continue;
                    }
                };
                if let Err(e) = m.set_para(Some(PARA)) {
                    fail(format!("tinypar: {e}"));
                    continue;
                }
                m.set_threads(threads.max(1));
                let langs: Vec<String> = m.langs().iter().map(|s| format!("\"{}\"", esc(s))).collect();
                let version = tinyasr::version();
                models.insert(id.to_string(), m);
                ok(&format!(",\"langs\":[{}],\"format_version\":{version}", langs.join(",")));
            }
            "transcribe" => {
                if f.len() < 5 {
                    fail("transcribe: expected <id> <pcm.f32> <langs_csv> <beam>");
                    continue;
                }
                let id = f[1];
                let path = f[2];
                let langs_csv = f[3];
                let beam: usize = f[4].parse().unwrap_or(4);
                let Some(m) = models.get(id) else {
                    fail(format!("model '{id}' is not loaded"));
                    continue;
                };
                let audio = match read_pcm(path) {
                    Ok(a) => a,
                    Err(e) => {
                        fail(e);
                        continue;
                    }
                };
                let samples = audio.len();
                if samples == 0 {
                    fail("empty audio");
                    continue;
                }
                let langs: Vec<&str> = langs_csv.split(',').map(str::trim).filter(|s| !s.is_empty()).collect();
                let mut t = Transcription::new(m, &audio, &langs, beam.max(1));
                let duration = t.duration();
                let mut words: Vec<String> = Vec::new();
                while let Some(piece) = t.next() {
                    for w in piece {
                        words.push(format!(
                            "{{\"text\":\"{}\",\"start\":{},\"end\":{},\"join\":{}}}",
                            esc(&w.text),
                            num(w.start),
                            num(w.end),
                            if w.join { "true" } else { "false" }
                        ));
                    }
                }
                ok(&format!(
                    ",\"lang\":\"{}\",\"duration\":{},\"samples\":{},\"words\":[{}]",
                    esc(t.lang()),
                    num(duration),
                    samples,
                    words.join(",")
                ));
            }
            other => fail(format!("unknown command '{other}'")),
        }
    }
}
